# Logic hoạt động — PostureGuard AI

Tài liệu mô tả đúng hành vi của code hiện tại (`esphome/postureguard.yaml`, `arduino_posture_buzzer_d9.ino`,
`camera_fsm.py`, `posture_algorithms.py`, `posture_messages.py`, `browser_engine.py`, `groq_chatbot.py`, `learning.py`).

## 0. Hai chế độ

Người dùng chọn chế độ ở đầu trang web (`POST /api/mode`, hoặc nói "chế độ phần cứng" / "chế độ phần mềm").
Hai chế độ **tách rời**: mỗi lúc chỉ một bên canh tư thế.

| | Chế độ 1 · Phần cứng (`hardware`) | Chế độ 2 · Phần mềm (`software`) |
|---|---|---|
| Ai canh | ESP32 + HC-SR04 + 2 IR | Camera trình duyệt + AI |
| Camera | **tắt**, cảm biến không bao giờ mở camera | bật/tắt bằng nút trên web |
| Nguồn | pin dự phòng 5V, chế độ tiết kiệm điện | máy tính / điện thoại đang mở web |
| Không có mạng | vẫn chạy, ESP32 tự bíp | không chạy |
| Nhắc | ESP32 bíp; web (nếu mở) đọc câu nhắc | giọng nói trên web |
| ESP32 nhận `mode` | `auto` (hoạt động) | `manual` (im lặng) |
| Code | `hardware_mode.py`, `esp32_mqtt/` | `browser_engine.py`, `camera_fsm.py`, `posture_messages.py` |

```
 Chế độ 1:  ESP32 + cảm biến ──► chấm + bíp tại chỗ ──► (có mạng) số liệu lên web
 Chế độ 2:  Camera ──► AI 17 điểm khớp ──► chấm điểm 0–100 ──► giọng nói

 Cả hai:    sai < 5 s       ──► tiếp tục theo dõi
            sai 5–15 s      ──► CẦN CHÚ Ý
            sai ≥ 15 s      ──► CẢNH BÁO, vẫn sai thì nhắc lại sau 30 s
            ngồi đúng lại   ──► đếm lại từ 0
```

- Bấm "Bật camera" khi đang ở chế độ 1 → tự sang chế độ 2. Sang chế độ 1 → camera tắt ngay.
- Server giữ chế độ trong RAM. Render khởi động lại thì trình duyệt gửi lại chế độ đã nhớ (`localStorage.pg_mode`).
- Chưa chọn chế độ (`system_mode: null` trong `/api/stats`): ESP32 vẫn canh, web hiện bảng hỏi chọn.
- `/api/stats` thêm `system_mode`, `hardware` (`stage`, `bad_hold_sec`, `text`, `alerts`), `session`, `break_check`.

---

## 1. Tầng mạch cảm biến (chạy độc lập, kể cả khi mất mạng)

**Phần cứng:** HC-SR04 (khoảng cách ngực/mặt – bàn), 2 cảm biến IR (trái / phải), buzzer, LED.
ESP32-S3 dùng TRIG GPIO5, ECHO GPIO18, IR GPIO6/7 (trở kéo lên bên trong), buzzer GPIO16 (ESP32 thường: IR 32/33, buzzer 19); tất cả lấy nguồn 3,3V.
Arduino Uno dùng TRIG A0, ECHO A1, IR A4/A5, buzzer D9, LED D13.

**Chu kỳ:** ESP32 chấm 5 lần/giây; Arduino khoảng 5 lần/giây. Khoảng cách lấy trung vị / trung bình 3 lần đo;
IR lọc nhiễu (ESP32: giữ trạng thái 15 ms, Arduino: đúng 2/3 lần đọc).

**Chấm tư thế — xét theo thứ tự, gặp điều kiện nào trước thì dừng.** IR xét trước khoảng cách: nghiêng hẳn
sang một bên thì người ra khỏi tia HC-SR04 (đo thành ≥ 80 cm) nhưng IR bên đó vẫn thấy → vẫn tính là nghiêng.
(ESP32 `esp32_mqtt.ino`; Arduino Uno / ESPHome cũ vẫn xét "không có người" trước.)

| # | Điều kiện | Trạng thái | Điểm | Sai? |
|---|---|---|---|---|
| 1 | cả 2 IR thấy vật | `VAT_CAN` | 20 | sai |
| 2 | chỉ IR trái thấy vật | `NGHIENG_TRAI` | 40 | sai |
| 3 | chỉ IR phải thấy vật | `NGHIENG_PHAI` | 40 | sai |
| 4 | khoảng cách ≥ 80 cm (hoặc không đo được) | `KHONG_NGUOI` | 100 | không |
| 5 | khoảng cách < 10 cm | `CUI_GAP` | 30 | sai |
| 6 | khoảng cách ≥ 40 cm | `NGOI_XA` | 45 | sai |
| 7 | 18 – 25 cm | `CHUAN` (Arduino: `GOOD_POSTURE`) | 100 | không |
| 8 | còn lại (10–18 cm, 25–40 cm) | `BINH_THUONG` | 80 | không |

**Buzzer (ESP32, `esp32_mqtt.ino`):** sai liên tục **5 giây** → còi kêu (250 ms); **15 giây** → còi dài (600 ms)
và web báo cảnh báo; vẫn sai → kêu lại mỗi **30 giây**. Ngồi đúng lại → đếm từ 0. Nút **BOOT**: đổi im lặng / hoạt động ngay trên mạch.
(Arduino Uno và bản ESPHome cũ: bíp một lần sau 1,2 giây.)

**Pin dự phòng (`POWER_SAVE 1`):** CPU 80 MHz, WiFi ngủ giữa các gói; đo mỗi 500 ms (không có người: 1 giây);
chỉ gửi khi trạng thái đổi, không đổi thì 4 giây một tin; mất WiFi thì tắt sóng giữa các lần thử (15 giây → 2 phút).

**Gửi dữ liệu** (`esp32_mqtt/esp32_mqtt.ino`, chọn bằng `NET_MODE`):
- `NET_HTTPS` (mặc định, không cần broker) → `POST <SERVER_URL>/api/sensor`, header `X-Device-Token`
  (= `DEVICE_TOKEN`) + `X-Device-Id`, thân `status, score, distance_cm, ir_left, ir_right, buzzer`.
  Server trả `{"ok","mode","buzz","reset"}`: `mode` chỉ được áp khi server đổi chế độ (không đè nút BOOT),
  `buzz` → bíp 2000 Hz/180 ms, `reset` → xoá cờ đã bíp. Gửi chạy ở tác vụ FreeRTOS riêng, giữ kết nối TLS,
  nên vòng đo + bíp không bị chặn. Lỗi (mạng, Render đang ngủ dậy, 401 sai token, 503 web thiếu
  `DEVICE_TOKEN`) → giãn lần gửi 5 → 10 → … 60 giây, gửi được là về nhịp thường.
- `NET_OFF` → không bật WiFi: ESP32 chỉ tự chấm + bíp, web không có số liệu chế độ 1.
- `NET_MQTT` → broker MQTT, chủ đề `postureguard/<mã máy>/sensor`,
  JSON giống `/api/sensor` + `token` (= `DEVICE_TOKEN`). Server (`mqtt_bridge.py`) nghe broker, đưa vào
  cùng đường với `/api/sensor`, rồi gửi lại `postureguard/<mã máy>/mode` (`auto`/`manual`, retain, chỉ khi
  đổi) và `postureguard/<mã máy>/cmd` (`{"buzz":true}` / `{"reset":true}`, chỉ khi có lệnh).
  ESP32 báo `postureguard/<mã máy>/online` = `1`, Last Will `0`. Token sai → bỏ qua tin.
  Mất WiFi/broker: vẫn chấm + bíp, tự nối lại.
- ESP32 (ESPHome, cách cũ) → `POST /api/sensor` mỗi 1 giây: `status, score, distance_cm, ir_left, ir_right, buzzer`.
  Mất mạng thì giãn dần tới 10 giây/lần. Server trả lại `mode` (auto/manual), `buzz` (AI vừa cảnh báo → bíp
  2000 Hz / 180 ms), `reset` (xoá cờ đã bíp).
- Arduino → PC Mini qua Serial 9600, mỗi ~150 ms: `📌 STATUS | Điểm: XX% | YY.Ycm | IR: L_ | BZ: 0/1`.
  Nhận lệnh: `MODE_MANUAL`, `MODE_AUTO`, `BUZZ_ONCE`, `RESET`.

**Web đang ở chế độ 2 (`manual`):** mạch tắt buzzer hoàn toàn (ESP32: ngừng chấm; Arduino: ngừng đọc cảm biến).

---

## 2. Máy trạng thái camera — chế độ 2 (`camera_fsm.py`)

Trên web, camera **không** do cảm biến bật (`engine.fsm.manual = True`); hàng `ARDUINO_TRIGGER` và các bước tự tắt
camera chỉ còn ở bản PC Mini offline.

| Trạng thái | Camera | Chuyển sang |
|---|---|---|
| `IDLE` | tắt | `ARDUINO_TRIGGER` khi điểm cảm biến **< 50 giữ ≥ 3 giây** (chỉ ở chế độ Tự động) |
| `ARDUINO_TRIGGER` | đang mở | `AI_CONFIRM` ngay khi có khung hình đầu tiên |
| `AI_CONFIRM` | bật | AI thấy sai (hysteresis) liên tục **≥ 15 s** (`required_duration`) và cách lần nhắc trước **≥ 10 s** → `ALERT`; tốt liên tục **≥ 3 s** → `IDLE` (tắt cam, chỉ ở Tự động) |
| `ALERT` | bật | phát cảnh báo → `COOLDOWN` ngay |
| `COOLDOWN` | bật | hết sai → `GOOD_CONFIRM` |
| `GOOD_CONFIRM` | bật | sai lại → `AI_CONFIRM`; tốt ổn định **3 s** → `IDLE` (Tự động) hoặc `AI_CONFIRM` (Thủ công) |
| `TIMER_CHECK` | bật | hết giờ làm việc: bật cam 3 s xem còn người → nhắc nghỉ |

- Bấm **"Bật camera"** trên web = sang **chế độ 2** (camera không tự tắt, ESP32 im lặng).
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
   bằng *đường vai xoay* so với lúc hiệu chuẩn → trái / phải nhạy như nhau. **Không** dùng độ dịch ngang của vai:
   ngồi thẳng nhưng dịch ghế sang bên không phải là nghiêng (trước đây bị báo nghiêng người + lệch vai + lệch đầu).
   Không thấy hông thì không tách được lệch vai với nghiêng thân → gộp vào nghiêng người.

**Ngưỡng lỗi (mặc định, chỉnh được trong "Cài đặt ngưỡng"):**

| Lỗi | Ngưỡng | Trọng số trừ điểm |
|---|---|---|
| Gục bàn (`LYING_ON_DESK`) | tai gần ngang vai (< 0,12 bề rộng vai) | 80 |
| Gù lưng (`HUNCHED_BACK`) | đầu tụt > 25% so với lúc hiệu chuẩn | 50 |
| Nghiêng đầu (`HEAD_TILT`) | tai–tai lệch đường vai > 10°, **hoặc** đầu dồn ngang khỏi trục thân > 25° (tính theo độ cao đầu lúc ngồi chuẩn, nên cúi đầu không làm góc phình to) | 40 |
| Nghiêng người (`TRUNK_LEAN`) | > 10° | 40 |
| Lệch vai (`SHOULDER_TILT`) | > 8° | 30 |
| Quá gần màn hình (`TOO_CLOSE`) | vai rộng > 1,3 lần lúc hiệu chuẩn **và** > 0,70 chiều cao khung (lỡ hiệu chuẩn lúc ngồi xa không làm ngồi bình thường bị báo quá gần) | 30 |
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
- Tắt nhắc bằng ô "Nhắc bằng giọng nói khi ngồi sai" trong Cài đặt.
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
- Web chỉ hiện biểu đồ tuần này + nút xuất Excel; phần chọn lớp / môn / tuần và viết báo cáo chữ đã bỏ khỏi giao diện
  (API `/api/reports/weekly/*` giữ nguyên).
- Lưu lâu dài trên **Neon Postgres** khi có `DATABASE_URL`; không có thì SQLite (Render xoá khi deploy lại).
- **Biểu đồ** trên thẻ báo cáo (số liệu tính trực tiếp qua `GET /api/reports/weekly/stats?week=…`, kể cả tuần đang
  diễn ra): cột chồng phút **ngồi đúng / ngồi sai** theo ngày và đường **điểm tư thế TB** (0–100) — hai biểu đồ
  riêng, không dùng hai trục; rê chuột / chạm để xem số; có "Xem bảng số liệu".
  Thêm biểu đồ **phân tích lỗi tư thế** (thanh ngang: số lần bị nhắc theo từng lỗi, nhiều nhất ở trên).
  Tuần chưa có số liệu vẫn hiện khung biểu đồ (trục 0) kèm ghi chú, không ẩn đi.
- **📊 Xuất Excel** (`GET /api/reports/weekly/export?week=…`, `report_excel.py`, openpyxl): trang "Theo ngày"
  (bảng 7 ngày + dòng cả tuần + 2 biểu đồ), "Lỗi tư thế" (số lần bị nhắc theo lỗi + biểu đồ), "Phiên học" (kết quả
  từng phiên + 3 biểu đồ), "Cảnh báo sai" (tình huống người dùng ghi lại), "Báo cáo" (nếu đã viết báo cáo chữ).
  Biểu đồ in sẵn chỉ số, đặt dưới bảng, không đóng băng dòng (đóng băng làm biểu đồ bị cắt khi cuộn).

### Phiên học và nhắc nghỉ (`sessions.py`, tab Hẹn giờ)

- Bấm **Bắt đầu** hẹn giờ = bắt đầu một phiên; hết giờ hoặc bấm **Dừng** = chốt phiên (ngắn hơn 30 giây thì bỏ).
- Kết quả: **thời gian học · số lần cảnh báo · tư thế cần cải thiện nhiều nhất** (lỗi kéo dài lâu nhất) **· thời gian tư
  thế cần chú ý** (tổng thời gian đã sai quá mốc 5 giây). So với phiên trước theo **tỉ lệ** thời gian cần chú ý /
  thời gian ngồi, lệch từ 3 điểm % mới tính là tốt hơn / kém hơn.
- "Tải ảnh đồ thị": ảnh PNG nền trắng 2040 × 1160 gồm 4 chỉ số + 2 biểu đồ, để chèn vào bài báo cáo.
- **Hết giờ** → đọc "Hết giờ làm việc rồi" → xem còn người ngồi không (chế độ 1: cảm biến; chế độ 2: camera, đang tắt
  thì mở tạm). Còn ngồi → nhắc nghỉ giải lao, mỗi phút một lần, tối đa 5 lần. Vắng người 8 giây → thôi nhắc.
  25 giây không có số liệu → nhắc một câu chung rồi thôi.
- **Ghi lại cảnh báo sai**: mỗi cảnh báo có nút "Nhận diện sai" / "Không hợp lý", thêm ô ghi tình huống khác
  (`POST /api/false-report`); xem lại trong Excel.

---

## 6. Hai cách chạy

| | Bản web (Render, 24/7) | Bản PC Mini (offline) |
|---|---|---|
| Cảm biến | ESP32 qua WiFi | Arduino Uno qua USB |
| AI tư thế | MediaPipe trong trình duyệt | YOLO pose trên PC Mini |
| Điều khiển | `cloud_server.py` + `browser_engine.py` | `app_hybrid.py` / `edge_client.py` |
| Logic chấm, máy trạng thái, cảnh báo | **giống nhau** (dùng chung `posture_algorithms`, `camera_fsm`, `posture_messages`) | |

**Nguồn camera của một máy trên web** (`Device.uses_browser`, `cloud_server.py`):

1. PC Mini chạy `edge_client.py` báo `device.camera_host = true` (mặc định) trong 6 giờ gần nhất → **webcam PC Mini**.
   Mọi trình duyệt chỉ xem: `/api/camera/claim`, `/api/browser/pose`, `/api/browser/frame` trả 409 `source: "pc-mini"`;
   "Bật camera" gửi lệnh `camera_on` xuống PC Mini. PC Mini mất kết nối > 8 giây → `camera_active = false`,
   lý do "PC Mini đang tắt" (không hiện số cũ, không chuyển sang camera điện thoại).
2. Không thế: có trình duyệt giữ camera (đăng nhập / bấm "Dùng camera máy này"), hoặc không có PC Mini → camera trình duyệt.
   Máy giữ camera đang gửi tư thế (6 giây gần nhất, vd. web mở trên PC Mini) thì máy khác đăng nhập hoặc bấm
   "Bật camera" **không giành** camera, chỉ xem (`Device.take_camera_if_free`). Chỉ nút "Dùng camera máy này" mới chuyển,
   và nút đó chỉ hiện khi máy giữ camera đã ngừng gửi.
3. Còn lại (edge_client đời cũ, chưa ai giữ camera) → PC Mini.

**Giọng nói cảnh báo khi dùng webcam PC Mini:** mỗi lần PC Mini nhắc (warning / alert sau 15 s, hết giờ, động viên —
trừ đợt đã nhắc `quiet`) được gửi lên trong `alerts` của `/api/edge/state` kèm `kind`, `code`, `text`, `speech`.
Máy chủ tăng `alert_seq` và đặt `last_alert` (`_announce_edge_alert`) → mọi trình duyệt đang mở đọc câu đó, giống
camera trình duyệt. Chỉ warning / alert được ghi vào lịch sử lỗi; edge_client cũ (không có `kind`) coi là alert.

Người xem video = trình duyệt lấy ảnh trong 4 giây gần nhất; ở chế độ camera trình duyệt, máy giữ camera không tính.
Không ai xem → PC Mini không mã hoá / gửi ảnh. Ảnh gửi đi thu nhỏ `STREAM_WIDTH` (480 px); luồng MJPEG kiểm tra
khung mới mỗi 30 ms (tối đa `STREAM_FPS` khung/giây mỗi người xem).
