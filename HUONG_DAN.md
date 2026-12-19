# 📘 HƯỚNG DẪN SỬ DỤNG POSTUREGUARD AI (bản mới nhất)

Link web: **https://postureguard-fnyi.onrender.com**

| Phần | Nội dung | Bắt buộc? |
|---|---|---|
| [1](#1-dùng-ngay-trên-web--không-cần-cài-gì) | Dùng ngay trên web | ✅ |
| [2](#2-thêm-điện-thoại--máy-khác-xem-cùng) | Thêm điện thoại / máy khác xem cùng | Khi cần |
| [3](#3-đặt-tên-máy--pin-dự-phòng) | Đặt tên máy & PIN dự phòng | Nên làm |
| [4](#4-kiểm-tra-cấu-hình-render) | Kiểm tra cấu hình Render | Một lần |
| [5](#5-lắp-và-nạp-esp32) | Lắp và nạp ESP32 (cảm biến) | Khi có ESP32 |
| [6](#6-trình-chiếu-cho-khách-hàng) | Trình chiếu cho khách hàng | Khi demo |
| [7](#7-cập-nhật-code-lên-render) | Cập nhật code lên Render | Khi sửa code |
| [8](#8-tuỳ-chọn-pc-mini-chạy-nền--chạy-offline) | PC Mini chạy nền / chạy offline | Tuỳ chọn |
| [9](#9-xử-lý-sự-cố) | Xử lý sự cố | — |

---

## 1. Dùng ngay trên web — không cần cài gì

1. Mở **https://postureguard-fnyi.onrender.com** trên laptop / PC / điện thoại có webcam
   (Chrome, Edge hoặc Safari mới).
   > Lần đầu sau lúc web "ngủ", trang có thể mất ~50 giây để mở. Đợi một chút là được.
2. **Đăng ký tài khoản** (lần đầu): bấm **Đăng ký** → đặt **tên đăng nhập** (chữ thường không dấu, số,
   `.` `_` `-`, 3–32 ký tự) và **mật khẩu** (ít nhất 8 ký tự) → **Tạo tài khoản**.
   Tài khoản được cấp một **mã máy**, ví dụ `may-7k3q` (xem ở ⚙️ → 👤 tên của bạn). Mã này điền vào ESP32.
   Lần sau, ở bất kỳ máy nào: **Đăng nhập** bằng tên + mật khẩu là thấy đúng số liệu của mình.
   > 🔒 Mật khẩu chỉ lưu dạng mã hoá một chiều (PBKDF2-SHA256 có muối), không ai đọc lại được.
   > Đoán sai nhiều lần sẽ bị khoá tạm thời. Đổi mật khẩu: ⚙️ → 👤 → **Đổi mật khẩu** — các máy khác bị đăng xuất.
   > Máy đã dùng từ trước khi có tài khoản: mở trang sẽ được đưa tới **Đăng ký** — tài khoản mới **giữ nguyên mã máy cũ**,
   > ESP32 không phải nạp lại.
3. Chọn chế độ (đổi lại ở đầu trang lúc nào cũng được):
   - **📟 Chế độ 1 · Phần cứng**: chỉ ESP32 + cảm biến, cắm pin dự phòng, không dùng camera (xem phần 5).
   - **🎥 Chế độ 2 · Phần mềm**: bấm **Bật camera** → **Cho phép** khi trình duyệt hỏi quyền. Các bước 4, 5 dành cho chế độ này.
4. Lần đầu trang tải bộ nhận dạng tư thế (~15 MB). Sau đó **ngồi thẳng 3 giây** để hệ thống hiệu chuẩn.
5. Xong! Skeleton hiện trên video:
   - **Xanh** = ngồi tốt · **Đỏ** = sai tư thế.
   - Ngồi sai dưới 5 giây → chỉ theo dõi; 5–15 giây → thẻ **"Cần chú ý"** màu cam;
     sai liên tục **quá 15 giây** → trang **nhắc bằng giọng nói** (ngồi thẳng lại là đếm lại từ đầu).
6. Muốn trò chuyện với AI: bấm nút 🤖 góc dưới phải, gõ hoặc bấm 🎤 trong khung chat để nói.
7. Dưới tiêu đề có **thanh tab**: Giám sát (chế độ 1: số liệu cảm biến; chế độ 2: camera + mô hình 3D, điểm,
   7 chỉ số góc khớp; lịch sử cảnh báo) · 📊 Báo cáo & đồ thị · ⏱️ Hẹn giờ · ⚙️ Cài đặt. Trang nhớ tab đang mở.
8. Tab **📊 Báo cáo & đồ thị**: biểu đồ thời gian ngồi đúng/sai, điểm theo ngày và lỗi tư thế; bấm **📊 Xuất Excel** để
   tải file `.xlsx` (bảng + biểu đồ + kết quả phiên học + cảnh báo sai đã ghi).
9. Tab **⏱️ Hẹn giờ**: đặt giờ học rồi bấm **Bắt đầu**. Hết giờ mà còn ngồi thì hệ thống nhắc nghỉ giải lao, rồi hiện **kết
   quả phiên học** (thời gian học, số lần cảnh báo, tư thế cần cải thiện nhiều nhất, thời gian tư thế cần chú ý).
   Bấm **🖼️ Tải ảnh đồ thị** để lấy ảnh chèn vào bài báo cáo. Hệ thống nhắc nhầm → bấm **Nhận diện sai** hoặc
   **Không hợp lý** ngay bên dưới để ghi lại.

> 🔒 Video **không rời khỏi máy** khi không ai xem — trình duyệt chỉ gửi 17 điểm khớp lên máy chủ.

### Cài thành ứng dụng trên điện thoại (miễn phí)

- **Android (Chrome/Edge):** mở trang → ⚙️ → **📲 Cài ứng dụng** (hoặc menu ⋮ → **Cài đặt ứng dụng**).
- **iPhone/iPad (Safari):** nút **Chia sẻ** → **Thêm vào MH chính**.
- Ứng dụng mở toàn màn hình, có biểu tượng riêng. Thanh **Giám sát · Báo cáo · Hẹn giờ · Cài đặt** nằm dưới đáy;
  **vuốt ngang** trên nội dung để chuyển thẻ. Mất mạng thì hiện trang báo, có mạng lại bấm **Thử lại**.
- Muốn file `.apk` để cài như ứng dụng thường: dán địa chỉ trang vào **pwabuilder.com** (miễn phí) → **Android**.

---

## 2. Thêm điện thoại / máy khác xem cùng

1. Trên máy đang dùng camera, bấm nhãn **🖥️** → **Tạo mã liên kết**.
2. Trên điện thoại: **quét mã QR** bằng camera điện thoại → mở link → vào thẳng cùng máy.
   Hoặc mở `…onrender.com/login` → gõ **mã 6 số** → **Vào bằng mã liên kết**.
3. Điện thoại sẽ **xem video trực tiếp** từ máy giữ camera, cùng điểm số và lời nhắc.
4. Muốn dùng camera của điện thoại thay cho laptop: trên điện thoại bấm **Dùng camera máy này**.
   Laptop tự tắt webcam và chuyển sang xem video từ điện thoại.

> Mã liên kết chỉ dùng **1 lần** và hết hạn sau **5 phút**. Cần thêm máy nữa thì tạo mã mới.

---

## 3. Đặt tên máy & PIN (dự phòng, chỉ cho máy chưa có tài khoản)

Đã đăng ký tài khoản (phần 1) thì **bỏ qua phần này** — tài khoản thay cho PIN.
Phần này giữ lại cho máy cũ / máy trình chiếu muốn đăng nhập nhanh bằng tên máy + PIN.

1. Bấm nhãn **🖥️** → mục **Đặt tên & PIN**.
2. **Tên máy:** gõ tên dễ nhớ — chữ thường không dấu, số, dấu `-` (ví dụ `pg-demo-s5suc`).
   **PIN:** ít nhất 4 ký tự (nên 6 số).
3. Bấm **Lưu tên & PIN**.
4. Sau này đăng nhập lại ở máy bất kỳ: mở `/login` → **Cách khác** → gõ **tên máy + PIN** → **Vào bằng PIN**.
   Máy vừa đăng nhập sẽ giữ camera.
5. *(Khuyến nghị)* Để luôn đăng nhập được kể cả khi Render vừa khởi động lại: vào Render →
   service **postureguard** → **Environment** → thêm `DEVICE_PINS` = `pg-demo-s5suc:PIN_CỦA_BẠN`
   → **Save Changes**.

> ⚠️ Đổi tên máy thì ESP32 phải nạp lại với `DEVICE_ID` mới. Đổi PIN thì các máy khác đang mở
> cùng tên sẽ phải đăng nhập lại.

---

## 4. Kiểm tra cấu hình Render

Vào **dashboard.render.com** → service **postureguard** → **Environment**. Cần có:

| Biến | Giá trị | Ghi chú |
|---|---|---|
| `GROQ_API_KEY` | key Groq | Cho chatbot & giọng nói |
| `DEVICE_TOKEN` | chuỗi bí mật tự đặt | Phải **giống hệt** `device_token` trong `esphome/secrets.yaml` |
| `PYTHON_VERSION` | `3.11.9` | |
| `DEVICE_PINS` | `ten-may:PIN` | Tuỳ chọn (xem phần 3) |

Tạo `DEVICE_TOKEN` ngẫu nhiên (chạy trên máy tính, rồi dán vào Render):

```bash
python -c "import secrets; print('pg_' + secrets.token_urlsafe(24))"
```

Kiểm tra web còn sống: mở `https://postureguard-fnyi.onrender.com/api/health` → thấy `"status":"ok"`.

---

## 5. Lắp và nạp ESP32

### 5.1 Đấu dây

Sơ đồ: `docs/so_do_noi_day_esp32.png` (mạch **ESP32-S3 N16R8**, 2 cổng USB-C). Tất cả lấy nguồn **3,3V từ chân
3V3**, không cần điện trở nào.

| Linh kiện | Chân ESP32 | Ghi chú |
|---|---|---|
| HC-SR04 VCC / GND | 3V3 / GND | nên dùng **HC-SR04P** (chạy 3–5,5V) |
| HC-SR04 TRIG | GPIO 5 | nối thẳng |
| HC-SR04 ECHO | GPIO 18 | nối thẳng (nguồn 3,3V nên ECHO ra 3,3V) |
| IR trái OUT | GPIO 6 | trở kéo lên bên trong ESP32 |
| IR phải OUT | GPIO 7 | trở kéo lên bên trong ESP32 |
| IR VCC / GND | 3V3 / GND | |
| Buzzer + / − | GPIO 16 / GND | |

> ⚠️ HC-SR04 bản thường cần 5V; cấp 3,3V có thể đo sai hoặc luôn báo "không có người". Gặp vậy thì đổi sang
> HC-SR04P, hoặc cấp HC-SR04 từ chân VIN (5V) **và** thêm cầu chia áp ECHO →1kΩ→ GPIO18 →2kΩ→ GND.
> Không bao giờ nối ECHO của HC-SR04 chạy 5V thẳng vào ESP32.
>
> ESP32-S3 **không** dùng GPIO 19/20 (USB), 35/36/37 (PSRAM của bản R8), 0/3/45/46 (chân khởi động).
> Mạch ESP32 thường (WROOM-32): IR → GPIO 32/33, buzzer → GPIO 19; firmware tự chọn theo board lúc nạp.

### 5.1b Nạp firmware (Arduino IDE — thay cho ESPHome ở mục 5.2–5.4)

Mặc định ESP32 gửi **thẳng lên web qua HTTPS** (`NET_MODE NET_HTTPS`) — **không cần HiveMQ / broker**.

1. **Render → Environment** của web đang dùng: phải có `DEVICE_TOKEN` (một chuỗi bí mật tự đặt).
   Thiếu thì ESP32 báo `[HTTPS] Loi 503`. Thêm xong bấm *Save* → Render tự deploy lại.
2. **Arduino IDE**: *Boards Manager* cài **esp32** (Espressif, ≥ 3.0); *Library Manager* cài **ArduinoJson**
   (Benoit Blanchon, ≥ 7).
3. Trong `esp32_mqtt/`, copy `secrets.h.example` thành **`secrets.h`**, điền WiFi và `DEVICE_TOKEN` (giống hệt
   Render). Web không phải `postureguard-rnfj.onrender.com` thì bỏ `//` ở dòng `SECRET_SERVER_URL` và sửa.
   `SECRET_DEVICE_ID` = mã máy web hiện ở **Chế độ 1** (dòng *"DEVICE_ID phải là …"*, vd `may-2xw6`).
4. Board **ESP32S3 Dev Module** (mạch ESP32 thường: **ESP32 Dev Module**), chọn cổng COM → **Upload**
   (báo `Connecting…` thì giữ nút BOOT).
5. *Serial Monitor* 115200: đúng thì thấy `[Mang] Gui HTTPS len https://…` rồi các dòng
   `[HTTPS] may-xxxx | CHUAN | 21.4cm | 100% | IR 00` (mã máy phải giống web). Web hiện cảm biến **ESP32-WiFi**.

| Lỗi trên Serial | Cách sửa |
|---|---|
| `[WiFi] Chua noi duoc` | Xem `ma` và danh sách mạng in ngay dưới: **ma 1** / không có dòng `=>` → sai tên hoặc WiFi 5 GHz (điểm phát điện thoại: chọn 2,4 GHz / *Mở rộng khả năng tương thích*); **ma 4** hoặc **6** → sai mật khẩu |
| `[HTTPS] Loi -1` / `-11` | Web đang ngủ (Render miễn phí), chờ ~1 phút sẽ tự được; hoặc sai `SECRET_SERVER_URL` |
| `[HTTPS] Loi 401` | `DEVICE_TOKEN` trong `secrets.h` khác Render |
| `[HTTPS] Loi 503` | Render chưa có biến `DEVICE_TOKEN` (bước 1) |

Không cần web, chỉ để ESP32 tự bíp (tốn pin ít nhất): sửa `#define NET_MODE   NET_OFF` rồi nạp lại.

**Muốn dùng MQTT thay HTTPS** (tuỳ chọn, `#define NET_MODE   NET_MQTT`, cài thêm thư viện **PubSubClient**):

1. **Tạo broker** (một lần): đăng ký HiveMQ Cloud gói *Serverless* (miễn phí, không cần thẻ) → tạo cluster →
   mục *Access Management* tạo tài khoản MQTT (tên + mật khẩu). Ghi lại địa chỉ cluster
   (`xxxxxxxx.s1.eu.hivemq.cloud`) và cổng TLS `8883`.
2. **Render → Environment**: thêm `MQTT_HOST`, `MQTT_USER`, `MQTT_PASS` (cổng và prefix đã có trong
   `render.yaml`). Deploy lại → mở `/api/health` thấy `"mqtt_connected": true`.
3. Điền thêm 4 dòng `SECRET_MQTT_*` trong `secrets.h`, nạp lại. Serial thấy `[MQTT] Da ket noi`.

| Lỗi trên Serial | Cách sửa |
|---|---|
| `[MQTT] Loi -2` | Sai `SECRET_MQTT_HOST`/cổng, hoặc WiFi chặn cổng 8883 |
| `[MQTT] Loi 4` / `5` | Sai tên/mật khẩu MQTT, hoặc tài khoản chưa có quyền publish/subscribe |

### 5.2 Cài ESPHome (một lần)

ESP32 chạy **ESPHome**: cấu hình bằng một file YAML (`esphome/postureguard.yaml`), không cần
Arduino IDE hay thư viện. Mở PowerShell và chạy:

```bash
py -3.11 -m pip install esphome
```

> ESPHome cần Python 3.11–3.13 (máy đã có 3.11). Lần biên dịch đầu tiên ESPHome tự tải bộ công cụ
> cho ESP32 (vài trăm MB, có thể tới 20–30 phút); các lần sau chỉ khoảng 1 phút.
> ⚠️ Chạy lệnh trong **PowerShell** hoặc **Command Prompt**, KHÔNG dùng Git Bash — Git Bash làm
> bộ công cụ ESP-IDF báo lỗi `MSys/Mingw is not supported`.

### 5.3 Điền thông tin

1. Trong thư mục `esphome`, copy `secrets.yaml.example` thành **`secrets.yaml`** rồi điền:
   ```yaml
   wifi_ssid: "tên WiFi 2,4 GHz"
   wifi_password: "mật khẩu WiFi"
   device_token: "giống hệt DEVICE_TOKEN trên Render"
   ap_password: "mật khẩu WiFi dự phòng, ≥ 8 ký tự"
   ota_password: "mật khẩu nạp lại qua WiFi"
   ```
2. Mở `esphome/postureguard.yaml`, kiểm tra dòng:
   ```yaml
   device_id: pg-demo-s5suc   # = tên máy trên web (phần 3)
   ```

### 5.4 Nạp code

1. Cắm ESP32 bằng cáp USB **có truyền dữ liệu** (không thấy cổng COM → cài driver CP210x hoặc CH340/CH343).
2. Nạp lần đầu qua USB:
   ```bash
   cd esphome
   py -3.11 -m esphome run postureguard.yaml
   ```
   Khi được hỏi, chọn cổng **COM** của ESP32. Báo lỗi `Connecting…` → **giữ nút BOOT** trên ESP32
   tới khi hiện `Writing at…`.
3. Nạp xong, ESPHome tự hiện log. Đúng thì thấy:
   ```
   [wifi] WiFi Connected!
   [cloud] OK | CHUAN | 22.0cm | 100%
   ```
4. Mở web trên máy có tên `pg-demo-s5suc` → ô **cảm biến** hiện **ESP32-WiFi** và số cm.

**Các lần sau** (sửa YAML rồi nạp lại) không cần cắm dây, ESP32 và máy tính chỉ cần chung WiFi:

```bash
py -3.11 -m esphome run postureguard.yaml --device postureguard.local
```

| Việc | Cách làm |
|---|---|
| Xem log | `py -3.11 -m esphome logs postureguard.yaml` |
| Xem cảm biến trong mạng nhà | Mở `http://postureguard.local` |
| Đổi WiFi mà không nạp lại | ESP32 không vào được WiFi ~1 phút sẽ phát WiFi **PostureGuard Setup** → điện thoại kết nối (mật khẩu `ap_password`) → chọn WiFi mới |
| Module IR ra tín hiệu tương tự | Làm theo khối "adc" ở cuối `postureguard.yaml` |
| Lỗi chứng chỉ HTTPS | Tạm đặt `verify_ssl: false` trong `postureguard.yaml` |

### 5.5 Chế độ 1 · Phần cứng với pin dự phòng

1. Cắm pin dự phòng 5V vào cổng USB của ESP32, nghe một tiếng bíp là đã chạy. Không cần mở web, không cần camera.
2. Ngồi sai 5 giây → tít ngắn; 15 giây → bíp cảnh báo; vẫn sai → bíp lại mỗi 30 giây.
3. Nhấn nút **BOOT** trên ESP32 để tạm im lặng (1 bíp dài) / hoạt động lại (2 bíp ngắn).
4. Muốn xem số liệu: mở web, chọn **Chế độ 1**. `SECRET_DEVICE_ID` trong `secrets.h` phải trùng mã máy trên web.

> Pin dự phòng tự ngắt sau vài chục giây: bật **chế độ dòng thấp** của pin (thường nhấn nút nguồn 2 lần), hoặc sửa
> `#define POWER_SAVE 0` rồi nạp lại.

---

## 6. Trình chiếu cho khách hàng

1. Trên laptop trình chiếu: mở `/login` → **Đăng nhập** bằng tài khoản → laptop giữ camera → **Chế độ 2 → Bật camera**.
2. Bật ESP32 (nếu có). Tại chỗ khác WiFi đã nạp: đợi ~1 phút, ESP32 phát WiFi **PostureGuard Setup**
   → dùng điện thoại kết nối vào và chọn WiFi tại chỗ (phần 5.4).
3. Bấm **🖥️ → Tạo mã liên kết** → khách **quét QR** → khách xem video, điểm số, mô hình 3D.
4. Khách muốn thử bằng điện thoại/iPad của mình: khách bấm **Dùng camera máy này**.
   Lấy lại: trên laptop bấm **Dùng camera máy này**.

> Khách tự mở link (không quét QR) sẽ nhận một **máy mới trống**, không thấy laptop của bạn.
> Mỗi mạng WiFi chỉ tạo tối đa 30 máy mới/giờ — quét QR không bị tính.

---

## 7. Cập nhật code lên Render

1. Sửa code trên máy → mở terminal trong thư mục dự án:
   ```bash
   git add -A
   ```
   ```bash
   git commit -m "Mô tả thay đổi"
   ```
   ```bash
   git push
   ```
2. Render tự build lại sau 2–5 phút. Nếu không thấy: Render → **postureguard** →
   **Manual Deploy → Deploy latest commit**.
3. Trước khi đẩy, nên chạy kiểm thử (phải thấy `OK`):
   ```bash
   python -m unittest discover -s tests
   ```

---

## 8. (Tuỳ chọn) PC Mini chạy nền / chạy offline

Chỉ cần nếu muốn **không mở trình duyệt** hoặc **không có Internet**.

| Muốn | Chạy | Cần |
|---|---|---|
| PC Mini đẩy kết quả YOLO lên web, chạy nền 24/7 | `run_edge.bat` (edge_client.py) | `.env` có `CLOUD_URL`, `DEVICE_TOKEN`, `DEVICE_ID`, `DEVICE_PIN` |
| Chạy hoàn toàn trên 1 máy, không Internet | `run.bat` (app_hybrid.py) → mở `http://localhost:8080` | Webcam; Arduino Uno qua USB (tuỳ chọn) |

Cài thư viện (lần đầu ~2 GB):
```bash
python -m pip install -r requirements_edge.txt
```

**PC Mini giữ webcam, điện thoại chỉ xem** (mặc định `EDGE_CAMERA_HOST=1`):
- Edge client báo web "PC Mini giữ webcam" → điện thoại, máy tính khác đăng nhập cùng máy **chỉ xem** webcam PC Mini,
  không mở camera riêng (không có nút "Dùng camera máy này"). Bấm "Bật camera" trên điện thoại = bật webcam PC Mini.
- Ảnh gửi lên web thu nhỏ 480 px (`STREAM_WIDTH`, `JPEG_QUALITY=60`) và chỉ gửi khi có người xem → ít trễ.
- **Cho chạy nền, tự chạy khi bật máy** (đóng web / app / cửa sổ trên PC Mini, điện thoại vẫn thấy camera + số liệu):
  ```powershell
  powershell -ExecutionPolicy Bypass -File tools\edge_autostart.ps1
  ```
  Kiểm tra: thêm `-Status` (xem 15 dòng cuối `edge.log`). Gỡ: thêm `-Remove`. Đang mở `run_edge.bat` thì đóng cửa sổ đó
  trước — chỉ một bản chạy cùng lúc.
- PC Mini tắt hẳn → web hiện "PC Mini đang tắt" (không chuyển sang camera điện thoại). Sau 6 giờ không thấy PC Mini
  (`EDGE_CAMERA_STICKY_SEC` trên Render) web mới cho dùng camera trình duyệt lại.

> Không chạy edge client: mở web ngay trên PC Mini (phần 1) — nhưng đóng web là mất camera.

---

## 9. Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| Trang mở rất chậm lần đầu | Render gói Free đang "ngủ", đợi ~50 giây. Giữ web thức: chạy `tools\keep_awake.ps1` (gọi web mỗi 5 phút, khi máy tính bật) hoặc UptimeRobot trỏ vào `/api/health` |
| Đăng nhập ở điện thoại / máy khác báo sai mật khẩu, tài khoản "mất" sau một lúc | Render chưa có `DATABASE_URL` → tài khoản lưu SQLite trên ổ tạm, mất mỗi lần web ngủ dậy / deploy. Mở `…onrender.com/api/health`: thấy `"storage":"sqlite"` là thiếu. Thêm `DATABASE_URL` (Neon Postgres miễn phí) trong Render → **Environment**, rồi đăng ký lại |
| Video đen | Mở nắp che webcam / bật phím camera (Fn) / Windows **Settings → Privacy & security → Camera** cho phép trình duyệt |
| "Bạn chưa cho phép camera" | Bấm biểu tượng ổ khoá cạnh thanh địa chỉ → **Camera: Cho phép** → bật lại |
| "Webcam đang bị ứng dụng khác dùng" | Tắt Zoom / Teams / Camera app rồi bấm Bật Camera lại |
| "Đang xem camera của thiết bị khác" | Máy khác đang giữ camera → bấm **Dùng camera máy này** nếu muốn dùng máy này |
| Mất máy cũ sau khi xoá dữ liệu trình duyệt | `/login` → **Đăng nhập** bằng tài khoản (hoặc tên máy + PIN, phần 3), hoặc quét mã liên kết từ máy khác đang mở |
| Quên mật khẩu | Chưa có khôi phục qua email. Máy nào còn đăng nhập vẫn dùng bình thường → ⚙️ → 🖥️ → **Tạo mã liên kết** để vào thêm máy khác |
| "Máy này thuộc một tài khoản" khi vào bằng PIN | Máy đã gắn tài khoản → dùng **Đăng nhập** tên + mật khẩu |
| "Mã liên kết sai hoặc đã hết hạn" | Tạo mã mới (mã sống 5 phút, dùng 1 lần) |
| ESP32 `SAI DEVICE_TOKEN` | Sửa `device_token` trong `esphome/secrets.yaml` cho giống hệt Render, nạp lại |
| ESP32 không vào WiFi | Sai tên/mật khẩu, hoặc router chỉ phát 5 GHz (ESP32 chỉ bắt 2,4 GHz) → chọn lại qua WiFi **PostureGuard Setup** |
| ESP32 `Không gửi được` | Render đang ngủ — đợi ~1 phút, ESP32 tự gửi lại |
| Web báo "ESP32 chưa nối" / "Chưa có tín hiệu" | `SECRET_DEVICE_ID` trong `secrets.h` chưa giống mã máy trên web → sửa, nạp lại |
| Chatbot báo lỗi | Kiểm tra `GROQ_API_KEY` trên Render → **Manual Deploy** |
