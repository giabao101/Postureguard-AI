# Logic hoạt động — PostureGuard AI

Tài liệu mô tả đúng hành vi của code hiện tại (`esphome/postureguard.yaml`, `arduino_posture_buzzer_d9.ino`,
`camera_fsm.py`, `posture_algorithms.py`, `posture_messages.py`, `browser_engine.py`, `groq_chatbot.py`, `learning.py`).

```
 Cảm biến (ESP32 / Arduino) ──► chấm nhanh, bíp 1 lần ──► gửi điểm lên server (1 s / Serial)
            │                                                    │
            │ điểm < 50 giữ 3 s                                  ▼
            └──────────────► BẬT CAMERA ──► AI 17 điểm khớp ──► chấm điểm 0–100
                                                                 │
                     sai < 5 s       ──► tiếp tục theo dõi
                     sai 5–15 s      ──► CẦN CHÚ Ý (chỉ hiện trên màn hình)
                     sai > 15 s      ──► CẢNH BÁO (giọng nói + bíp + khớp đỏ + lịch sử)
                     tốt lại 3 s     ──► ĐỘNG VIÊN ──► tắt camera (chế độ Tự động)
                                                                 │
             Thời gian ngồi + điểm + việc học ──► BÁO CÁO TUẦN (quan sát viên, biểu đồ, xuất Excel)
```

---

## 1. Tầng mạch cảm biến (chạy độc lập, kể cả khi mất mạng)

**Phần cứng:** HC-SR04 (khoảng cách ngực/mặt – bàn), 2 cảm biến IR (trái / phải), buzzer, LED.
ESP32 dùng TRIG GPIO5, ECHO GPIO18 (qua cầu chia áp 1kΩ/2kΩ), IR GPIO34/35, buzzer GPIO19.
Arduino Uno dùng TRIG A0, ECHO A1, IR A4/A5, buzzer D9, LED D13.

**Chu kỳ:** ESP32 chấm 5 lần/giây; Arduino khoảng 5 lần/giây. Khoảng cách lấy trung vị / trung bình 3 lần đo;
IR lọc nhiễu (ESP32: giữ trạng thái 15 ms, Arduino: đúng 2/3 lần đọc).

**Chấm tư thế — xét theo thứ tự, gặp điều kiện nào trước thì dừng:**

| # | Điều kiện | Trạng thái | Điểm | Sai? |
|---|---|---|---|---|
| 1 | khoảng cách ≥ 80 cm (hoặc không đo được) | `KHONG_NGUOI` | 100 | không |
| 2 | cả 2 IR thấy vật | `VAT_CAN` | 20 | sai |
| 3 | chỉ IR trái thấy vật | `NGHIENG_TRAI` | 40 | sai |
| 4 | chỉ IR phải thấy vật | `NGHIENG_PHAI` | 40 | sai |
| 5 | khoảng cách < 10 cm | `CUI_GAP` | 30 | sai |
| 6 | khoảng cách ≥ 40 cm | `NGOI_XA` | 45 | sai |
| 7 | 18 – 25 cm | `CHUAN` (Arduino: `GOOD_POSTURE`) | 100 | không |
| 8 | còn lại (10–18 cm, 25–40 cm) | `BINH_THUONG` | 80 | không |

**Buzzer — mỗi đợt sai chỉ bíp MỘT lần:**
- Sai liên tục **≥ 1,2 giây** → bíp 1800 Hz trong 250 ms (Arduino: LED D13 nháy theo).
- Còn sai thì **không bíp thêm**. Ngồi đúng lại → xoá cờ, lần sai sau mới bíp tiếp.
- Khởi động: bíp ngắn 2000 Hz / 100 ms.

**Gửi dữ liệu:**
- ESP32 (MQTT, `esp32_mqtt/esp32_mqtt.ino`) → broker MQTT mỗi 1 giây, chủ đề `postureguard/<mã máy>/sensor`,
  JSON giống `/api/sensor` + `token` (= `DEVICE_TOKEN`). Server (`mqtt_bridge.py`) nghe broker, đưa vào
  cùng đường với `/api/sensor`, rồi gửi lại `postureguard/<mã máy>/mode` (`auto`/`manual`, retain, chỉ khi
  đổi) và `postureguard/<mã máy>/cmd` (`{"buzz":true}` / `{"reset":true}`, chỉ khi có lệnh).
  ESP32 báo `postureguard/<mã máy>/online` = `1`, Last Will `0`. Token sai → bỏ qua tin.
  Mất WiFi/broker: vẫn chấm + bíp, tự nối lại (WiFi 10 s, MQTT 5 s/lần).
- ESP32 (ESPHome, cách cũ) → `POST /api/sensor` mỗi 1 giây: `status, score, distance_cm, ir_left, ir_right, buzzer`.
  Mất mạng thì giãn dần tới 10 giây/lần. Server trả lại `mode` (auto/manual), `buzz` (AI vừa cảnh báo → bíp
  2000 Hz / 180 ms), `reset` (xoá cờ đã bíp).
- Arduino → PC Mini qua Serial 9600, mỗi ~150 ms: `📌 STATUS | Điểm: XX% | YY.Ycm | IR: L_ | BZ: 0/1`.
  Nhận lệnh: `MODE_MANUAL`, `MODE_AUTO`, `BUZZ_ONCE`, `RESET`.

**Chế độ Thủ công:** mạch tắt buzzer hoàn toàn (ESP32: ngừng chấm; Arduino: ngừng đọc cảm biến).

---

## 2. Máy trạng thái camera (`camera_fsm.py`)

| Trạng thái | Camera | Chuyển sang |
|---|---|---|
| `IDLE` | tắt | `ARDUINO_TRIGGER` khi điểm cảm biến **< 50 giữ ≥ 3 giây** (chỉ ở chế độ Tự động) |
| `ARDUINO_TRIGGER` | đang mở | `AI_CONFIRM` ngay khi có khung hình đầu tiên |
| `AI_CONFIRM` | bật | AI thấy sai (hysteresis) liên tục **≥ 15 s** (`required_duration`) và cách lần nhắc trước **≥ 10 s** → `ALERT`; tốt liên tục **≥ 3 s** → `IDLE` (tắt cam, chỉ ở Tự động) |
| `ALERT` | bật | phát cảnh báo → `COOLDOWN` ngay |
| `COOLDOWN` | bật | hết sai → `GOOD_CONFIRM` |
| `GOOD_CONFIRM` | bật | sai lại → `AI_CONFIRM`; tốt ổn định **3 s** → `IDLE` (Tự động) hoặc `AI_CONFIRM` (Thủ công) |
| `TIMER_CHECK` | bật | hết giờ làm việc: bật cam 3 s xem còn người → nhắc nghỉ |

- Bấm **"Bật Camera"** trên web = chuyển sang **Thủ công** (camera không tự tắt, ESP32 tắt buzzer).
- Điểm đã dưới 80 (dù chưa "xấu") thì **chưa** tự tắt camera, để kịp nhắc.
- Mở camera lỗi → chờ 10 giây mới thử lại.

---

## 3. AI thị giác — chấm điểm tư thế 0–100 (`posture_algorithms.py`)

1. **Nhận dạng ngay trên máy:** trình duyệt chạy MediaPipe, gửi **17 điểm khớp** lên server ~5 lần/giây
   (video không rời máy). PC Mini dùng YOLO pose (`exp.pt`).
2. **Làm mượt** One-Euro; mất người > 1 giây thì reset bộ lọc.
3. **Hiệu chuẩn 3 giây** lúc đầu (người ngồi thẳng): học tỉ lệ vai, độ cao đầu, góc camera, độ lệch tự nhiên của
   đầu / vai / đường vai / tâm vai. Độ lệch học được có giới hạn (đầu ≤ 8°, vai ≤ 6°, đường vai ≤ 10°) để không
   "tắt" hẳn một phía. **Hiệu chuẩn lại** khi bật camera hoặc vắng người ≥ 8 giây.
4. **Hông chỉ được dùng khi chắc chắn** (độ tin cậy ≥ 0,6 và nằm trong khung). Không thấy hông → nghiêng người tính
   bằng *đường vai xoay* + *tâm vai dịch ngang* so với lúc hiệu chuẩn → trái / phải nhạy như nhau.

**Ngưỡng lỗi (mặc định, chỉnh được trong "Cài đặt ngưỡng"):**

| Lỗi | Ngưỡng | Trọng số trừ điểm |
|---|---|---|
| Gục bàn (`LYING_ON_DESK`) | tai gần ngang vai (< 0,12 bề rộng vai) | 80 |
| Gù lưng (`HUNCHED_BACK`) | đầu tụt > 25% so với lúc hiệu chuẩn hoặc cổ lệch > 25° | 50 |
| Nghiêng đầu (`HEAD_TILT`) | > 10° | 40 |
| Nghiêng người (`TRUNK_LEAN`) | > 10° | 40 |
| Lệch vai (`SHOULDER_TILT`) | > 8° | 30 |
| Quá gần màn hình (`TOO_CLOSE`) | vai rộng > 1,3 lần lúc hiệu chuẩn | 30 |
| Lệch hông (`HIP_TILT`) | > 10° | 20 |
| Tay duỗi / gập quá (`ARM_*`) | khuỷu > 145° / < 60° | 15 |

**Điểm** = 100 − Σ (trọng số × min(1; 0,6 + 0,8 × mức vượt)). Vừa chạm ngưỡng trừ 60% trọng số, vượt 50% trở lên
trừ đủ. **Trạng thái "Sai tư thế"** bật khi điểm **< 80**, chỉ tắt khi **> 85** (chống nhấp nháy).

---

## 4. Cảnh báo theo điểm (`posture_messages.py`)

- **Ngồi sai** = điểm trung bình 1 giây **< 80**, *hoặc* lỗi tư thế chính (không tính lỗi tay) xuất hiện ở ≥ 50%
  số khung trong 1 giây.
- **Thời gian duy trì** (thuật toán tính góc / điểm giữ nguyên, chỉ thêm bộ đếm giây sai liên tục):

  | Sai liên tục | Hệ thống xử lý |
  |---|---|
  | dưới **5 giây** (`ATTENTION_SEC`) | tiếp tục theo dõi, không làm gì |
  | **5–15 giây** | trạng thái **"cần chú ý"**: thẻ cảnh báo màu cam 👀 + số giây; **không** đọc, **không** bíp |
  | trên **15 giây** (`ALERT_HOLD_SEC`) | **phát cảnh báo** |

  Ngồi đúng lại (hết sai theo hysteresis) → **bộ đếm về 0**; lần sai sau đếm lại từ đầu. Sai chập chờn (dưới 15 s
  rồi ngồi đúng) thì không bao giờ bị nhắc. `/api/stats` có thêm `posture_stage` (`ok` / `attention` / `alert`) và
  `bad_hold_sec`; hai mốc chỉnh bằng thanh trượt "Cần chú ý sau" / "Cảnh báo sau" trong Cài đặt.
- Sai liên tục **> 15 giây** → **cảnh báo MỘT lần** cho cả đợt, câu có hướng:
  *"Bạn đang nghiêng người sang trái và lệch vai sang trái, ngồi thẳng lưng nhé."* (lỗi chính + 1 lỗi phụ).
- **Đổi kiểu sai** giữa đợt đã cảnh báo (vd nghiêng phải → nghiêng trái) và giữ kiểu mới ≥ 5 giây, cách câu trước ≥ 4 giây
  → nhắc câu mới.
- Vẫn sai sau **30 giây** → nhắc lại.
- Ngồi tốt lại **3 giây** sau khi đã bị nhắc → **câu động viên**, kết thúc đợt.
- **Không nhắc** trong 3 giây đầu khi người mới xuất hiện (hiệu chuẩn), 2 giây đầu sau khi bật camera, khi vắng người.
- Chế độ Thủ công **vẫn nhắc** (mặc định; tắt bằng ô "Nhắc cả khi ở chế độ thủ công").
- Mỗi cảnh báo: **giọng nói** (hàng đợi dùng chung với câu trả lời chat — hai bên không cắt lời nhau; lời nhắc mới không
  cắt câu đang đọc, chờ tối đa 3 câu và đứng trước câu trả lời chat đang chờ; trình duyệt chặn
  giọng đọc tới lần chạm đầu tiên → dải "Chạm vào trang một lần để bật giọng nhắc tư thế"), **ESP32 bíp**,
  **khớp lỗi hiện đỏ** trên camera và mô hình 3D, ghi **lịch sử** và bộ nhớ dài hạn.
  Cảnh báo kiểu cũ của máy trạng thái (cũng 15 giây) nếu trùng đợt đã nhắc thì **im lặng** → mỗi đợt chỉ nhắc một lần.

---

## 5. Trợ lý chat, gia sư và quan sát viên

**Khung chat** giữ nguyên: gõ chữ, nút 🎤 trong chat (Whisper tiếng Việt + bộ lọc 3 lớp chặn câu ảo giác), đọc câu
trả lời (song ngữ / một giọng), gửi ảnh, gia sư, ôn tập.
**Đã bỏ trò chuyện 1-1 bằng giọng nói** (gọi "Xin chào" → phiên rảnh tay, HUD lời thoại, nút "Giữ để nói", chọn
micro): dashboard không nạp `static/js/wake.js` nữa. Giọng đọc **cảnh báo tư thế** vẫn giữ (mục 4).

**Đọc câu trả lời song ngữ liền mạch** (chế độ "Song ngữ"; "Một giọng" vẫn đọc nguyên văn bằng giọng Việt):
- Từ / cụm tiếng Anh **ngắn** (dưới 3 từ: file, JSON, GitHub, API…) nằm giữa câu Việt → giọng Việt đọc luôn theo cách
  người Việt hay nói ("phai", "dây sơn", "gít háp", "ây pi ai"), **không đổi giọng, không tách câu** → hết chỗ khựng.
- Chỉ cụm tiếng Anh **từ 3 từ trở lên** hoặc câu không có chữ nào mang dấu tiếng Việt mới đọc bằng giọng Anh.
  Từ ngắn dễ nhầm (a, is, you, the…) xét theo từ đứng cạnh trong cùng câu.
- Máy có giọng **Multilingual** (Edge: Ava / Andrew / Emma / Brian Multilingual) → đoạn có tiếng Anh dài đọc bằng
  một giọng, một lượt.
- Các đoạn Việt / Anh được xếp vào trình duyệt **cùng lúc**, cùng tốc độ 1.0 → chỗ nối khoảng 50 ms, không chờ thêm.
- Câu trả lời mới thay câu đang đọc; tắt giọng chat (🔇) không tắt lời nhắc tư thế; bấm 🎤 thì dừng mọi giọng đọc.

**Định tuyến câu hỏi:**
- Câu hỏi về **tư thế / cảnh báo / camera / sức khoẻ** → trợ lý thường (Groq) kèm số liệu tư thế realtime.
- Câu hỏi **học tập** (hoặc bật chip "🎓 Gia sư") → **gia sư**: dạy từng bước theo lớp đã chọn, gợi ý trước khi cho
  đáp án, chấm lời giải; giữ vai gia sư 10 phút trong phiên học. Có `DEEPTUTOR_URL` thì câu học tập trong chat hỏi
  DeepTutor, lỗi thì quay về Groq.
- Mỗi lời giảng tự ghi **môn + chủ đề + đúng/sai** vào nhật ký học (không lưu nguyên văn).
- **📝 Ôn tập:** 5 câu trắc nghiệm theo lớp, chấm ngay, lưu kết quả.
- **👍 / 👎** gắn vào chính câu trả lời; 👎 lời giảng → lần sau gia sư giảng chậm, kỹ hơn ở chủ đề đó.

**Quan sát viên — báo cáo tuần (thứ Hai → Chủ nhật, giờ Việt Nam):**
- Ghi mỗi phút: thời gian ngồi trước camera, điểm trung bình, thời gian ngồi sai theo ngày.
- Báo cáo 5 phần: tổng quan · tư thế · học tập (chủ đề yếu/vững, kết quả ôn tập) · liên hệ giữa ngồi học lâu và
  tư thế · kế hoạch tuần tới. AI lỗi thì dùng báo cáo dự phòng từ số liệu.
- Tuần trước chưa có báo cáo mà có số liệu → tự viết khi mở dashboard.
- Lưu lâu dài trên **Neon Postgres** khi có `DATABASE_URL`; không có thì SQLite (Render xoá khi deploy lại).
- **Biểu đồ** trên thẻ báo cáo (số liệu tính trực tiếp qua `GET /api/reports/weekly/stats?week=…`, kể cả tuần đang
  diễn ra): cột chồng phút **ngồi đúng / ngồi sai** theo ngày và đường **điểm tư thế TB** (0–100) — hai biểu đồ
  riêng, không dùng hai trục; rê chuột / chạm để xem số; có "Xem bảng số liệu".
  Thêm biểu đồ **phân tích lỗi tư thế** (thanh ngang: số lần bị nhắc theo từng lỗi, nhiều nhất ở trên).
  Tuần chưa có số liệu vẫn hiện khung biểu đồ (trục 0) kèm ghi chú, không ẩn đi.
- **📊 Xuất Excel** (`GET /api/reports/weekly/export?week=…`, `report_excel.py`, openpyxl): trang "Theo ngày"
  (bảng 7 ngày + dòng cả tuần + 2 biểu đồ Excel), "Lỗi tư thế" (số lần bị nhắc theo lỗi + biểu đồ), "Báo cáo"
  (văn bản quan sát viên nếu đã viết).

---

## 6. Hai cách chạy

| | Bản web (Render, 24/7) | Bản PC Mini (offline) |
|---|---|---|
| Cảm biến | ESP32 qua WiFi | Arduino Uno qua USB |
| AI tư thế | MediaPipe trong trình duyệt | YOLO pose trên PC Mini |
| Điều khiển | `cloud_server.py` + `browser_engine.py` | `app_hybrid.py` / `edge_client.py` |
| Logic chấm, máy trạng thái, cảnh báo | **giống nhau** (dùng chung `posture_algorithms`, `camera_fsm`, `posture_messages`) | |
