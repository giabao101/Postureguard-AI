# 🚀 HƯỚNG DẪN TRIỂN KHAI POSTUREGUARD AI v15

> Hai cách chạy:
> - **Local** (`app_hybrid.py`): một PC Mini lo tất cả, vào web qua `http://<IP>:8080` trong mạng nhà.
> - **Cloud 24/7** (`cloud_server.py` trên Render + `edge_client.py` trên PC Mini + ESP32): link cố định,
>   vào được từ mọi nơi, kể cả khi PC Mini đã tắt.

---

## 0. VIỆC PHẢI LÀM NGAY: THU HỒI API KEY CŨ

Bản cũ có **hai** API key Groq ghi thẳng trong code (`config.py`, `groq_chatbot.py`, `test_groq_simple.py`).
Code v15 đã bỏ hết, chỉ đọc key từ `.env` / biến môi trường, nhưng các key cũ vẫn coi như đã lộ:

1. Vào https://console.groq.com/keys → **Revoke** mọi key cũ.
2. Tạo key mới, chỉ dán vào `.env` (máy local) và **Environment** trên Render.
3. Thư mục `backup/` vẫn chứa bản code cũ có key — đã nằm trong `.gitignore`, đừng đẩy lên GitHub.

---

## 1. KIẾN TRÚC

```
   Điện thoại / Laptop ──HTTPS──▶ ☁️ cloud_server.py (Render, 24/7)
                                   • Giao diện web + SSE realtime
                                   • Chatbot Groq, giọng nói (Whisper), đọc công thức
                                   • Hẹn giờ, bộ nhớ, ghép trạng thái
                     POST trạng thái ▲        ▲ POST cảm biến (mỗi giây)
                     + ảnh khi có    │        │
                     người xem       │        │
                          🖥️ edge_client.py   📡 ESP32 (esp32_postureguard.ino)
                          webcam + YOLO        HC-SR04 + 2 IR + buzzer
                          (+ Uno qua USB nếu có)
```

PC Mini và ESP32 chỉ **gửi ra** → không cần ngrok, không mở cổng router.
Tắt PC Mini: web, chat, cảm biến vẫn chạy; ô video hiện **CAMERA STANDBY** (pill xám "PC Mini đang tắt").

| File | Vai trò |
|---|---|
| `cloud_server.py` | Server Render (không có cv2/torch/pyserial) |
| `edge_client.py`, `run_edge.bat` | Chạy trên PC Mini, đẩy dữ liệu lên cloud |
| `app_hybrid.py`, `run.bat` | Bản chạy local tất-cả-trong-một |
| `api_common.py` | Endpoint chat/giọng nói/SSE dùng chung |
| `dashboard_html.py`, `static/` | Giao diện, `wake.js`, ảnh standby |
| `posture_algorithms.py`, `pose_detector.py` | Thuật toán tư thế (thuần numpy) + lớp YOLO |
| `camera_fsm.py` | State machine camera & cảnh báo |
| `groq_chatbot.py`, `math_speech.py` | Chatbot + đọc công thức Toán/Lý/Hoá |
| `wake_engine.py`, `voice_command.py` | Wake word & hội thoại rảnh tay |
| `hardware.py` | Camera & Serial dùng chung |
| `esp32_postureguard/` | Firmware ESP32 (WiFi) |
| `arduino_posture_buzzer_d9/` | Firmware Uno (cắm USB vào PC Mini) — giữ nguyên |
| `tests/` | 90 test offline + bộ chấm chất lượng hội thoại |

---

## 2. CHẠY LOCAL & CHẠY TEST

```bash
python -m pip install -r requirements_edge.txt
copy .env.example .env        # rồi điền GROQ_API_KEY
python app_hybrid.py          # mở http://localhost:8080
```

Kiểm thử (không cần webcam, không cần exp.pt, không cần mạng):

```bash
python -m unittest discover -s tests -v
python tests/chat_quality_check.py --live     # gọi Groq thật cho 20 câu mẫu (cần key)
```

Biến `.env` hay dùng: `STT_LANGUAGE=auto|vi`, `CAMERA_INDEX`, `ARDUINO_PORT`, `CAPTURE_FPS`, `STREAM_FPS`, `JPEG_QUALITY`.

---

## 3. ĐẨY CODE LÊN GITHUB

```bash
git init
git add .
git commit -m "PostureGuard AI v15"
git branch -M main
git remote add origin https://github.com/TEN_GITHUB_CUA_BAN/postureguard-cloud.git
git push -u origin main
```

Kiểm tra trên GitHub: **không** được thấy `.env`, `*.db`, `backup/`. `exp.pt` (~7,5 MB) đẩy lên bình thường.

---

## 4. DEPLOY LÊN RENDER

1. render.com → đăng nhập bằng GitHub → **New + → Blueprint** → chọn repo (Render đọc `render.yaml`).
   Hoặc **New + → Web Service** và điền tay:
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn cloud_server:app --host 0.0.0.0 --port $PORT --proxy-headers`
   - Region **Singapore**, Instance **Free**, Health check path `/api/health`
2. **Environment** (bắt buộc):

| Key | Giá trị |
|---|---|
| `GROQ_API_KEY` | key MỚI |
| `DEVICE_TOKEN` | chuỗi bí mật tự đặt (≥ 20 ký tự), ví dụ `pg_2026_x7Kq9...` |
| `PYTHON_VERSION` | `3.11.9` |
| `GROQ_MODEL` | `groq/compound-mini` |
| `GROQ_VISION_MODEL` | `meta-llama/llama-4-scout-17b-16e-instruct` (đổi nếu Groq ngừng model) |
| `STT_LANGUAGE` | `auto` |

3. Log hiện `☁️ PostureGuard CLOUD SERVER đã khởi động` là xong. Link dạng `https://postureguard-xxxx.onrender.com`.
4. Không đặt `DEVICE_TOKEN` → server từ chối mọi thiết bị (mặc định an toàn).

---

## 5. ESP32

### 5.1 Đấu nối

| Linh kiện | Chân ESP32 | Ghi chú |
|---|---|---|
| HC-SR04 VCC / GND | VIN (5V) / GND | |
| HC-SR04 TRIG | GPIO 5 | nối thẳng |
| HC-SR04 ECHO | GPIO 18 | ⚠️ **qua cầu chia áp**: ECHO →1kΩ→ GPIO18 →2kΩ→ GND |
| IR trái / phải OUT | GPIO 34 / 35 | chân chỉ đọc, **trở kéo lên 10kΩ → 3,3V** |
| Buzzer + / − | GPIO 19 / GND | |

Module IR ra tín hiệu số (LOW = có vật) → để `#define IR_ANALOG 0` (mặc định).
Module ra tín hiệu tương tự → đặt `1` và chỉnh `IR_THRESHOLD_LEFT/RIGHT` (thang 0–4095).

### 5.2 Nạp code
1. Arduino IDE → Boards Manager → cài **esp32 by Espressif (≥ 3.0)**; Library Manager → **ArduinoJson (≥ 7)**.
2. Mở `esp32_postureguard/esp32_postureguard.ino`, sửa 4 dòng: `WIFI_SSID`, `WIFI_PASSWORD`, `CLOUD_URL` (không có `/` cuối), `DEVICE_TOKEN` (giống hệt Render).
3. Board **ESP32 Dev Module** → Upload (báo lỗi kết nối thì giữ nút BOOT khi thấy `Connecting...`).
4. Serial Monitor 115200 phải thấy `[WiFi] ✅ Da ket noi!` và `[Cloud] OK | CHUAN | 22.0cm | 100%`.
   `SAI DEVICE_TOKEN` → token chưa khớp. ESP32 chỉ bắt WiFi **2,4 GHz**.

ESP32 tự bíp một lần mỗi đợt ngồi sai (kể cả mất mạng) và bíp thêm khi AI trên PC Mini vừa cảnh báo.

---

## 5b. ESP32 QUA ARDUINO CLOUD (thay cho mục 5 nếu muốn quản lý ESP32 trên Arduino Cloud)

```
ESP32 ──MQTT──▶ Arduino Cloud (Thing, 5 biến) ──webhook / REST API──▶ Render ──▶ dashboard
ESP32 ◀── biến cloud_cmd ◀── Render ghi qua REST API (chế độ thủ công, bíp khi AI cảnh báo, reset)
```

**1. Tạo Thing** trên https://app.arduino.cc → *Things* → *Create Thing*, thêm đúng 5 biến (gói Free cho tối đa 5):

| Tên biến | Kiểu | Quyền | Cập nhật |
|---|---|---|---|
| `score` | Integer | Read Only | On change |
| `distance_cm` | Floating Point | Read Only | On change |
| `posture_status` | Character String | Read Only | On change |
| `ir_flags` | Integer | Read Only | On change |
| `cloud_cmd` | Integer | Read & Write | On change |

**2. Thêm thiết bị**: *Associated Device* → *Set up new device* → *Third party device* → *ESP32* → *ESP32 Dev Module*.
Ghi lại **Device ID** và **Secret Key** (Secret Key chỉ hiện một lần).

**3. Nạp code**: mở `esp32_arduino_cloud/esp32_arduino_cloud.ino`, copy `arduino_secrets.h.example` → `arduino_secrets.h`,
điền WiFi 2,4 GHz + Device ID + Secret Key. Cài thư viện **ArduinoIoTCloud** và **Arduino_ConnectionHandler** → Upload.
(Dùng Cloud Editor trên web cũng được: dán nội dung `.ino`, điền tab *Secret*.)

**4. Nối Arduino Cloud với Render**:
- Lấy **Thing ID** (trang Thing → *Metadata*). Trên Render thêm `ARDUINO_THINGS` = `<thing_id>:<mã máy>`
  (mã máy giống PC Mini, ví dụ `phong-khach`).
- **Đường đẩy (webhook)**: trang Thing → *Set webhook* →
  `https://postureguard-fnyi.onrender.com/api/arduino/webhook?token=<DEVICE_TOKEN>`
- **Đường kéo + gửi lệnh (REST API)**: *Space settings → API keys → Create API key*, đặt
  `ARDUINO_CLIENT_ID` và `ARDUINO_CLIENT_SECRET` trên Render. Render sẽ đọc biến mỗi 2 giây và ghi `cloud_cmd`
  (bíp khi AI cảnh báo, tắt buzzer ở chế độ thủ công).
- Có thể dùng một hoặc cả hai đường. Nếu gói Arduino của bạn không có webhook, chỉ cần API key là đủ.

**5. Kiểm tra**: `https://…onrender.com/api/health` có `"arduino_cloud":{"enabled":true,"api":true,...,"last_error":""}`;
đăng nhập web, ô cảm biến hiện nguồn **Arduino Cloud**.

---

## 6. PC MINI

```bash
git clone https://github.com/TEN_GITHUB_CUA_BAN/postureguard-cloud.git
cd postureguard-cloud
python -m pip install -r requirements_edge.txt
copy .env.example .env        # điền CLOUD_URL, DEVICE_TOKEN
python edge_client.py         # hoặc nhấp đúp run_edge.bat (tự chạy lại khi lỗi)
```

Có Arduino Uno cắm USB → edge tự đọc Serial; không có → dùng dữ liệu ESP32 qua cloud.
Mạng yếu: `EDGE_FPS=5`, `JPEG_QUALITY=55`. Ảnh chỉ được gửi khi có người đang mở web.
Tự chạy khi bật máy: `Win + R` → `shell:startup` → dán shortcut của `run_edge.bat`.

---

## 6b. ĐĂNG NHẬP & CAMERA CỦA TRÌNH DUYỆT (cách dùng mặc định, không cần PC Mini)

**Đăng nhập trên máy nào → dùng camera của máy đó.** Không cần cài Python hay chạy edge_client.

1. Mở `https://postureguard-fnyi.onrender.com` trên laptop / PC / điện thoại có webcam.
2. Lần đầu: gõ **Tên máy** tự đặt (vd `laptop-cua-vy`) + **PIN** (≥ 4 ký tự) → bấm **Tạo máy mới**.
   Những lần sau chỉ cần **Đăng nhập**.
3. Chọn **Thủ công → Bật Camera** → trình duyệt hỏi quyền camera → bấm **Cho phép**.
   Lần đầu tải bộ nhận dạng tư thế ~15 MB (MediaPipe Pose), sau đó trình duyệt nhớ.
4. Ngồi thẳng 3 giây để hiệu chuẩn. Skeleton hiện ngay trên video; Render chấm điểm và nhắc nhở.

- Video **không** rời khỏi máy: trình duyệt chỉ gửi 17 điểm khớp lên Render (~5 lần/giây).
- Mở cùng tên máy trên máy khác: máy vừa đăng nhập giữ camera; máy kia hiện nút **Dùng camera máy này**.
- **ESP32**: đặt `DEVICE_ID` trong firmware = đúng tên máy. Cảm biến báo sai ≥ 3 giây ở chế độ Tự động →
  camera của trình duyệt đang mở tự bật; AI thấy ngồi tốt 3 giây → tự tắt. Trang web phải đang mở.
- Render ngủ dậy: trình duyệt đã đăng nhập tự khôi phục máy (cookie có chữ ký). Muốn chắc chắn thêm,
  đặt `DEVICE_PINS=ten-may:PIN` trên Render.
- PC Mini + `edge_client.py` (cách cũ) vẫn chạy được cho máy chưa có trình duyệt nào đăng nhập.

---

## 7. GIỮ SERVER KHÔNG NGỦ

Render Free ngủ sau 15 phút không có request. ESP32 gửi mỗi giây nên thường không ngủ; nếu tắt ESP32,
tạo monitor HTTP(s) trên uptimerobot.com: URL `https://…onrender.com/api/health`, mỗi **5 phút**.

---

## 8. KIỂM THỬ THỦ CÔNG (đánh dấu từng mục)

| # | Việc | Đạt khi |
|---|---|---|
| 1 | Bấm pill 🎙️, nói "Xin chào" **10 lần liên tiếp**, cách nhau ~5s | ≥ 9/10 lần trả lời, không lần nào kích hoạt nhầm |
| 2 | Nói câu thường có "chị", "thích", "hình", "hại", "hai giờ" | không kích hoạt |
| 3 | "Trợ lý ơi, tư thế mình thế nào?" rồi trong 6s hỏi tiếp "còn bài tập nào?" (không wake word) | trả lời nối tiếp đúng ngữ cảnh |
| 4 | Để trợ lý đang nói | không tự nghe chính nó; nói to chen vào → dừng đọc và nghe bạn |
| 5 | "Hẹn giờ ba mươi phút", "bật camera", "chế độ tự động" | thực hiện đúng, pill/đồng hồ cập nhật |
| 6 | Rút mạng PC Mini 1 phút rồi cắm lại | edge in "Mất kết nối", tự nối lại; vẫn nhắc bằng loa tại chỗ |
| 7 | Tắt hẳn PC Mini, mở link | web vào được, video STANDBY, pill xám "PC Mini đang tắt", chat vẫn chạy |
| 8 | Mở web trên 2 máy cùng lúc | cả hai cập nhật realtime, video không giật thêm |
| 9 | iOS Safari + Chrome Android | mic xin quyền đúng; từ chối quyền → thông báo tiếng Việt hướng dẫn bật lại |
| 10 | Bật "Công thức: đọc đầy đủ", hỏi 10 câu: phương trình bậc 2, đạo hàm sin, tích phân, giới hạn, ma trận 2×2, cân bằng H2+O2, ion SO4²⁻, pH HCl 0,01M, định luật Ohm, rơi tự do | đọc thành câu tiếng Việt, không đọc "đô la", "gạch chéo", "mũ ngoặc" |
| 11 | Chrome DevTools → Performance, ghi 10s trên điện thoại tầm trung | không còn request `/api/stats` lặp lại; long task < 50ms; cuộn mượt |
| 12 | Console trình duyệt sau mỗi lượt nói | log `[Wake] Độ trễ` — `tổng_ms` mục tiêu < 1500 |
| 13 | Ngồi gù 5–6 giây | buzzer bíp → camera bật → AI nhắc → ngồi thẳng 3s → camera tự tắt |
| 14 | `https://…/api/health` | `{"status":"ok","edge_online":true,"sensor_online":true,...}` |

---

## 9. XỬ LÝ SỰ CỐ

- **Ô cảm biến "No Arduino"**: Serial Monitor ESP32 có `[Cloud] OK` không? Sai token / WiFi 5 GHz?
- **Chatbot báo lỗi model**: kiểm tra `GROQ_MODEL`, `GROQ_VISION_MODEL` trên Render → **Manual Deploy**.
- **Video mãi STANDBY**: `edge_client.py` có chạy không, có báo `SAI DEVICE_TOKEN` hay lỗi camera? Thử `CAMERA_INDEX=1`.
- **Trình duyệt không hiện MJPEG** (một số webview): trang tự chuyển sang ảnh tĩnh ~5 khung/giây.
- **Log Windows lỗi `UnicodeEncodeError`**: đã xử lý (ép UTF-8); nếu còn, đặt biến `PYTHONIOENCODING=utf-8`.
- **Mic không chạy**: chỉ chạy qua HTTPS hoặc `localhost`; bấm "Cho phép" khi trình duyệt hỏi.

---

## 10. GIỚI HẠN CẦN BIẾT

| Giới hạn | Chi tiết |
|---|---|
| Render Free ngủ | sau 15 phút không request → ESP32 + UptimeRobot |
| Ổ đĩa Render không bền | `posture_memory.db` mất khi restart → cần Postgres nếu muốn lưu lâu |
| Link public | ai có link đều xem được giao diện; `DEVICE_TOKEN` chỉ chặn gửi dữ liệu giả |
| ESP32 `setInsecure()` | vẫn mã hoá TLS nhưng không xác thực chứng chỉ server |
| Độ trễ video cloud | ~0,5–2 giây |
| Wake word trên server | mỗi câu nói đều qua Whisper → tốn quota Groq khi bật mic lâu |
