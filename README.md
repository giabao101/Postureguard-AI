# PostureGuard AI

Theo dõi tư thế ngồi và nhắc nhở, có hai chế độ: **1 · Phần cứng** (ESP32 + cảm biến, chạy pin dự phòng, không camera)
và **2 · Phần mềm** (camera trình duyệt + AI, nhắc bằng giọng nói).
Chạy 24/7 trên Render: https://postureguard-fnyi.onrender.com

👉 **Hướng dẫn từng bước:** [HUONG_DAN.md](HUONG_DAN.md)

---

## Sơ đồ thư mục

```
esp32_ai/
│
├── ☁️  SERVER CHẠY TRÊN RENDER ──────────────────────────────────────────────
│   ├── cloud_server.py          Server chính: đăng ký/đăng nhập tài khoản, link xem (chia sẻ chỉ xem),
│   │                            máy giữ camera, chia sẻ video cho người xem, nhận dữ liệu ESP32,
│   │                            hẹn giờ, nhắc nhở. Lệnh chạy: uvicorn cloud_server:app
│   ├── hardware_mode.py         Chế độ 1 (phần cứng): đếm thời gian ngồi sai từ cảm biến, không dùng camera
│   ├── sessions.py              Phiên học theo hẹn giờ, nhắc nghỉ khi hết giờ, nhật ký cảnh báo sai
│   ├── browser_engine.py        Chấm điểm tư thế từ 17 điểm khớp trình duyệt gửi lên + điều khiển camera
│   ├── api_common.py            API dùng chung: chat AI, giọng nói, báo cáo sức khỏe, SSE realtime
│   ├── accounts.py              Tài khoản: tên đăng nhập + mật khẩu băm PBKDF2-SHA256 có muối (Neon/SQLite)
│   ├── dashboard_html.py        Giao diện web: dashboard + trang /login (HTML/CSS/JS), bản điện thoại
│   ├── static/sw.js, static/icons/   Ứng dụng cài được trên điện thoại (PWA): service worker + biểu tượng
│   ├── render.yaml              Cấu hình deploy Render (lệnh build/start, biến môi trường)
│   └── requirements.txt         Thư viện Python cho Render (không có opencv/torch)
│
├── 🧠  THUẬT TOÁN & AI (dùng chung cho mọi chế độ) ────────────────────────────
│   ├── posture_algorithms.py    Thuật toán tư thế: chuẩn hoá theo cơ thể, bù camera nghiêng,
│   │                            làm mượt One-Euro, hiệu chuẩn 3 giây, chấm điểm, hysteresis
│   ├── camera_fsm.py            Máy trạng thái bật/tắt camera & cảnh báo (cảm biến → AI xác nhận → nhắc)
│   ├── groq_chatbot.py          Trợ lý AI (Groq): trả lời tiếng Việt tự nhiên, xem ảnh, nhận giọng nói;
│   │                            vai GIA SƯ (dạy từng bước theo lớp, gợi ý trước khi cho đáp án, ra đề ôn tập)
│   ├── learning.py              Hồ sơ người học, nhật ký học, thời gian ngồi theo ngày, BÁO CÁO TUẦN của
│   │                            quan sát viên (tư thế + học tập + kế hoạch tuần tới)
│   ├── storage.py               CSDL dùng chung: Neon Postgres (DATABASE_URL, lưu lâu dài) hoặc SQLite
│   ├── deeptutor_client.py      Gia sư DeepTutor (tuỳ chọn, DEEPTUTOR_URL): câu hỏi học tập trong chat hỏi
│   │                            DeepTutor qua WebSocket; giọng nói + câu hỏi tư thế dùng Groq; lỗi → Groq
│   ├── deploy/deeptutor/        Bộ cài DeepTutor 24/24 trên Oracle Cloud Always Free (Docker + Caddy
│   │                            HTTPS + đăng nhập) — hướng dẫn trong deploy/deeptutor/README.md
│   ├── math_speech.py           Đọc công thức Toán/Lý/Hoá thành câu nói tiếng Việt
│   ├── wake_engine.py           Từ khoá đánh thức ("Xin chào", "Trợ lý ơi") + hội thoại rảnh tay
│   ├── voice_command.py         Lớp tương thích cho API giọng nói cũ
│   ├── posture_memory.py        Bộ nhớ dài hạn (SQLite): lịch sử lỗi tư thế, thống kê 7 ngày
│   ├── report_excel.py          Xuất báo cáo tuần ra Excel (bảng theo ngày + biểu đồ)
│   └── notifications.py         Nhắc nhở hằng ngày qua Telegram (tuỳ chọn, bản local)
│
├── 🌐  static/  — FILE TRÌNH DUYỆT TẢI VỀ ──────────────────────────────────────
│   ├── js/browsercam.js         Mở webcam, nhận dạng tư thế bằng MediaPipe ngay trên máy,
│   │                            gửi điểm khớp + chia sẻ ảnh khi có người xem, nút "Dùng camera máy này"
│   ├── js/pgmode.js             Giao diện hai chế độ + kết quả phiên học (tab Hẹn giờ)
│   ├── js/wake.js               (không còn nạp trên dashboard) mic rảnh tay "Xin chào" cũ
│   └── standby.jpg              Ảnh "CAMERA STANDBY" khi chưa có video
│
├── 📶  esp32_mqtt/  — FIRMWARE ESP32 (Arduino IDE, cách đang dùng) ───────────────
│   ├── esp32_mqtt.ino           Đọc HC-SR04 + 2 IR, bíp buzzer, tiết kiệm pin, gửi HTTPS thẳng /api/sensor (hoặc MQTT), nhận chế độ/lệnh bíp
│   ├── secrets.h.example        Mẫu file bí mật (WiFi, DEVICE_TOKEN, địa chỉ web; broker MQTT nếu dùng)
│   └── secrets.h                (tự tạo, KHÔNG lên GitHub)
├── mqtt_bridge.py               Server nghe broker MQTT → cùng đường với POST /api/sensor
├── keep_awake.py                Tự giữ web thức trên Render: gọi /api/health mỗi 10 phút
│
├── 📡  esphome/  — ESP32 CHẠY ESPHOME (cách cũ, gửi HTTP) ──────────────────────
│   ├── postureguard.yaml        Đọc HC-SR04 + 2 IR, bíp buzzer, gửi lên Render qua WiFi; nạp lại
│   │                            qua WiFi (OTA), trang http://postureguard.local. Sửa device_id = tên máy
│   ├── secrets.yaml.example     Mẫu file bí mật (WiFi, DEVICE_TOKEN, mật khẩu OTA)
│   └── secrets.yaml             (tự tạo, KHÔNG lên GitHub) WiFi + token thật
│
├── 🖥️  PC MINI / CHẠY OFFLINE (tuỳ chọn — không cần cho bản web) ────────────────
│   ├── app_hybrid.py            Chạy tất cả trên 1 máy, không cần Internet: webcam + YOLO + Arduino Uno
│   ├── edge_client.py           PC Mini chạy nền (không cần mở trình duyệt), đẩy kết quả YOLO lên Render
│   ├── pose_detector.py         Nhận dạng tư thế bằng YOLO (exp.pt)
│   ├── hardware.py              Mở webcam, đọc Arduino Uno qua cổng COM
│   ├── config.py                Cấu hình chung (đọc .env)
│   ├── exp.pt                   Model YOLO pose (~7,5 MB)
│   ├── requirements_edge.txt    Thư viện cho PC Mini (ultralytics, opencv, pyserial...)
│   ├── run.bat                  Nhấp đúp để chạy app_hybrid.py (bản offline)
│   ├── run_edge.bat             Nhấp đúp để chạy edge_client.py (tự chạy lại khi lỗi)
│   └── arduino_posture_buzzer_d9/
│       └── arduino_posture_buzzer_d9.ino   Firmware Arduino Uno (cắm USB vào PC Mini)
│
├── 🧪  tests/  — KIỂM THỬ (438 test, chạy offline) ──────────────────────────────
│   ├── test_pose_algorithms.py  Tư thế: gù, nghiêng, lệch vai, ngồi xa, camera nghiêng...
│   ├── test_camera_fsm.py       Bật/tắt camera, cảnh báo, hẹn giờ
│   ├── test_browser_camera.py   Camera trình duyệt, giữ camera, chia sẻ video
│   ├── test_auto_device.py      Tài khoản, đổi mật khẩu, máy cũ, link xem (chỉ xem), PWA
│   ├── test_cloud_api.py        API Render, ESP32, tách biệt giữa các máy
│   ├── test_math_speech.py      87 công thức Toán/Lý/Hoá → lời đọc
│   ├── test_wake_word.py        Từ khoá đánh thức, chống kích hoạt nhầm
│   ├── test_chat_text.py        Xử lý câu trả lời AI (tiếng Việt, danh sách, lịch sử)
│   ├── test_chat_quality_checker.py + chat_quality_check.py + chat_quality_cases.md
│   │                            Bộ chấm 20 câu hỏi mẫu (chạy thật với --live)
│
├── 📄  TÀI LIỆU & CẤU HÌNH ────────────────────────────────────────────────────
│   ├── README.md                File này: sơ đồ thư mục
│   ├── HUONG_DAN.md             Hướng dẫn từng bước (bản mới nhất)
│   ├── .env.example             Mẫu biến môi trường
│   └── .gitignore               Chặn file bí mật/dữ liệu khỏi GitHub
│
└── 🔒  CHỈ CÓ TRÊN MÁY BẠN (không lên GitHub) ──────────────────────────────────
    ├── .env                     API key Groq, token... (bí mật)
    ├── posture_memory.db        Lịch sử tư thế của bản chạy offline
    └── backup/                  Bản sao code GỐC trước khi nâng cấp (giữ để đối chiếu)
```

## Luồng hoạt động (bản web)

```
 Chế độ 2 · Phần mềm
 Laptop/PC/điện thoại mở web ──► MediaPipe nhận dạng trên máy ──► 17 điểm khớp ──► Render chấm điểm
          ▲                                                                           │
          └──────── nhắc nhở bằng giọng nói · điểm số · mô hình 3D ◄─────────────────┤
 Điện thoại khách (quét QR) ◄── ảnh video (chỉ khi có người xem) ◄────────────────────┘

 Chế độ 1 · Phần cứng
 ESP32 (HC-SR04 + IR + buzzer, pin dự phòng) ──► tự chấm, tự bíp ──► (có mạng) HTTPS ──► Render ──► web
```
