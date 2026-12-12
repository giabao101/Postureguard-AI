// ==============================================================================
//  POSTURE GUARD — CHẾ ĐỘ 1 "PHẦN CỨNG": ESP32 + CẢM BIẾN, CHẠY PIN DỰ PHÒNG
// ==============================================================================
//  Đọc HC-SR04 + 2 cảm biến IR, tự chấm tư thế, tự nhắc bằng buzzer — KHÔNG cần camera, KHÔNG cần mạng.
//  Ngồi sai liên tục: < 5 s chỉ theo dõi · 5 s còi kêu (cần chú ý) · 15 s còi dài + web báo, vẫn sai thì
//  30 s bíp lại · ngồi đúng lại là đếm về 0.
//  Có WiFi thì gửi thêm số liệu lên web để xem trực tiếp và vào báo cáo (chọn kiểu gửi ở NET_MODE):
//    NET_HTTPS (mặc định) — gửi thẳng tới <SERVER_URL>/api/sensor, chỉ cần WiFi + DEVICE_TOKEN
//    NET_MQTT             — qua broker MQTT (HiveMQ…, mqtt_bridge.py), cần thêm tài khoản broker
//    NET_OFF              — không bật WiFi: ESP32 tự đo, tự bíp, tốn pin ít nhất, web không có số liệu
//  Web chuyển sang chế độ 2 (camera) → ESP32 im lặng, ngừng đo.
//
//  Nguồn: pin dự phòng 5V cắm cổng USB của ESP32. Tiết kiệm điện (POWER_SAVE 1): CPU 80 MHz, WiFi ngủ
//  giữa hai nhịp, đo thưa hơn khi không có người, chỉ gửi khi số liệu đổi, mất WiFi thì tắt sóng.
//  Pin dự phòng tự ngắt sau vài chục giây (dòng quá nhỏ)? Bật chế độ dòng thấp của pin, hoặc POWER_SAVE 0.
//
//  Nút BOOT trên bo: bấm để bật / tắt nhắc ngay tại chỗ (2 bíp ngắn = đang canh, 1 bíp dài = im lặng).
//
//  Đấu nối — đúng docs/so_do_noi_day_esp32.png:
//    Tất cả lấy nguồn 3,3V từ chân 3V3 (pin dự phòng cắm cổng USB-C của ESP32). Mạch ESP32-S3 (N16R8):
//    HC-SR04 VCC → 3V3 | GND → GND | TRIG → GPIO 5 | ECHO → GPIO 18 (nguồn 3,3V nên ECHO ra 3,3V, nối thẳng)
//    IR trái OUT → GPIO 6 | IR phải OUT → GPIO 7 (dùng trở kéo lên bên trong, không cần trở ngoài)
//    IR VCC → 3V3 | Buzzer thụ động + → GPIO 16, − → GND
//    ESP32-S3 KHÔNG dùng: GPIO 19/20 (USB), 35/36/37 (PSRAM của bản R8), 0/3/45/46 (chân khởi động).
//    Mạch ESP32 thường (WROOM-32): IR → GPIO 32/33, buzzer → GPIO 19 (tự chọn theo board khi biên dịch).
//    HC-SR04 bản thường cần 5V, ở 3,3V có thể đo sai → nên dùng HC-SR04P (chạy 3–5,5V).
//
//  HTTPS: POST <SERVER_URL>/api/sensor, header X-Device-Token + X-Device-Id,
//         thân {"status","score","distance_cm","ir_left","ir_right","buzzer"}
//         trả về {"ok","mode":"auto"|"manual","buzz","reset"} (cùng ý nghĩa với 2 chủ đề nhận bên dưới)
//
//  Chủ đề MQTT (<id> = DEVICE_ID):
//    gửi   postureguard/<id>/sensor  {"token","status","score","distance_cm","ir_left","ir_right","buzzer"}
//    gửi   postureguard/<id>/online  "1" / "0" (Last Will khi mất điện, mất mạng)
//    nhận  postureguard/<id>/mode    "auto" (chế độ 1) | "manual" (chế độ 2, camera lo → im lặng)
//    nhận  postureguard/<id>/cmd     {"buzz":true}  → bíp 2000 Hz/180 ms (AI vừa cảnh báo)
//                                    {"reset":true} → xoá cờ đã bíp
//
//  Arduino IDE: Board "ESP32S3 Dev Module" (mạch ESP32 thường: "ESP32 Dev Module"), core esp32 ≥ 3.0.
//  Thư viện (Library Manager): ArduinoJson (Benoit Blanchon) ≥ 7; thêm PubSubClient (Nick O'Leary) ≥ 2.8
//  nếu dùng NET_MQTT.
//  Bí mật nằm trong secrets.h — copy secrets.h.example → secrets.h rồi điền (đã bị .gitignore chặn).
//  ESP32 chỉ bắt WiFi 2,4 GHz.
// ==============================================================================

// ── Kiểu gửi số liệu lên web ──────────────────────────────────────────────────
#define NET_OFF    0
#define NET_HTTPS  1
#define NET_MQTT   2
#define NET_MODE   NET_HTTPS

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>
#if NET_MODE == NET_HTTPS
  #include <HTTPClient.h>
#elif NET_MODE == NET_MQTT
  #include <PubSubClient.h>
#endif

// ── CẤU HÌNH ──────────────────────────────────────────────────────────────────
#include "secrets.h"

// Địa chỉ web trên Render (không phải bí mật). Đổi trong secrets.h bằng SECRET_SERVER_URL nếu cần.
#ifdef SECRET_SERVER_URL
const char* SERVER_URL = SECRET_SERVER_URL;
#else
const char* SERVER_URL = "https://postureguard-rnfj.onrender.com";
#endif

// Mã máy trên web (chữ thường, không dấu cách) — giống bản ESPHome cũ
// Mã máy trên web: đặt SECRET_DEVICE_ID trong secrets.h = mã web hiện ở Chế độ 1 ("phải là …")
#ifdef SECRET_DEVICE_ID
const char* DEVICE_ID    = SECRET_DEVICE_ID;
#else
const char* DEVICE_ID    = "pg-demo-s5suc";
#endif
const char* TOPIC_PREFIX = "postureguard";     // phải giống MQTT_TOPIC_PREFIX trên Render

// ── Chân (theo sơ đồ) ─────────────────────────────────────────────────────────
#if CONFIG_IDF_TARGET_ESP32S3          // ESP32-S3 DevKit (N16R8) — mạch đang dùng
  #define TRIG_PIN      5
  #define ECHO_PIN      18
  #define IR_LEFT_PIN   6
  #define IR_RIGHT_PIN  7
  #define BUZZER_PIN    16
#else                                   // ESP32 thường (WROOM-32 DevKit)
  #define TRIG_PIN      5
  #define ECHO_PIN      18
  #define IR_LEFT_PIN   32
  #define IR_RIGHT_PIN  33
  #define BUZZER_PIN    19
#endif

// Module IR ra tín hiệu SỐ (LOW = có vật) → để IR_ANALOG 0.
// Module ra tín hiệu TƯƠNG TỰ → đặt 1 và chỉnh ngưỡng (ADC ESP32 0–4095).
#define IR_ANALOG           0
#define IR_THRESHOLD_LEFT   1800
#define IR_THRESHOLD_RIGHT  1600

// Ngưỡng khoảng cách (cm) — giống bản Arduino Uno / ESPHome
#define DIST_MIN_GOOD   18.0f
#define DIST_MAX_GOOD   25.0f
#define DIST_TOO_CLOSE  10.0f
#define DIST_TOO_FAR    40.0f
#define DIST_NO_PERSON  80.0f

// ── Nhắc theo thời gian ngồi sai liên tục (giống mốc của chế độ camera) ───────
#define ATTENTION_AFTER_MS  5000     // sai 5 s  → còi kêu "cần chú ý"
#define ALERT_AFTER_MS      15000    // sai 15 s → bíp cảnh báo
#define ALERT_REPEAT_MS     30000    // vẫn sai  → bíp lại sau mỗi 30 s

// ── Nguồn pin dự phòng ────────────────────────────────────────────────────────
#define POWER_SAVE  1                // 0 = chạy hết công suất (cắm sạc, hoặc pin tự ngắt vì dòng nhỏ)

#if POWER_SAVE
  #define ANALYZE_INTERVAL_MS  500   // có người: đo 2 lần/giây
  #define ANALYZE_EMPTY_MS     1000  // không có người: đo 1 lần/giây
  #define SEND_IDLE_MS         4000  // không có gì mới: 4 s báo một lần cho web biết còn sống (web chờ tối đa 10 s)
#else
  #define ANALYZE_INTERVAL_MS  200
  #define ANALYZE_EMPTY_MS     200
  #define SEND_IDLE_MS         1000
#endif
#define SEND_MIN_MS          1000    // có thay đổi: gửi ngay, nhưng không quá 1 tin/giây
#define SEND_DIST_STEP_CM    3.0f    // khoảng cách đổi từng này mới coi là thay đổi
#define WIFI_TRY_MS          10000   // mỗi lần thử nối WiFi tối đa 10 s
#define RETRY_MIN_MS         15000   // mất mạng: thử lại sau 15 s, rồi 30 s, 60 s, tối đa 2 phút
#define RETRY_MAX_MS         120000
#define BOOT_BUTTON          0       // nút BOOT có sẵn trên bo

// ── Trạng thái ────────────────────────────────────────────────────────────────
bool manualMode = false;             // true = chế độ 2 (camera lo phần nhắc) → ESP32 im lặng
int  serverMode = -1;                // chế độ server báo lần gần nhất (-1 = chưa báo)
bool attentionBeeped = false;
bool buzzerBeeped = false;           // đợt sai này đã bíp cảnh báo
unsigned long badSince = 0, lastAlert = 0;
unsigned long lastAnalyze = 0, lastSend = 0, lastWifiTry = 0, lastMqttTry = 0, lastButton = 0;
unsigned long wifiRetryMs = RETRY_MIN_MS, mqttRetryMs = RETRY_MIN_MS, httpRetryMs = 0;
bool wifiTrying = false;

const char* postureStatus = "KHOI_DONG";
int postureScore = 100;
float lastDist = 0;
bool lastIrL = false, lastIrR = false;
const char* sentStatus = "";         // số liệu của tin gửi gần nhất → không đổi thì khỏi gửi
float sentDist = -100;
bool sentMode = false;

char topicSensor[96], topicOnline[96], topicMode[96], topicCmd[96];

#if NET_MODE == NET_MQTT
WiFiClientSecure net;
PubSubClient mqtt(net);
#elif NET_MODE == NET_HTTPS
// Gửi HTTPS chạy ở tác vụ riêng: bắt tay TLS / Render đang ngủ dậy mất vài giây → vòng lặp chính
// vẫn đo + bíp đúng giờ. Hai hàng đợi 1 chỗ: tin mới nhất đi lên, lệnh mới nhất đi về.
// status trỏ tới chuỗi hằng ("CHUAN"…) nên chuyển qua lại giữa hai tác vụ vẫn an toàn
struct Outgoing { char body[256]; const char* status; float dist; bool manual; };
struct Reply    { int8_t mode; bool buzz; bool reset; bool ok; const char* status; float dist; bool manual; };
QueueHandle_t outQ, replyQ;
volatile bool httpBusy = false;
#endif

// ── Buzzer ────────────────────────────────────────────────────────────────────
void beep(int freq, int ms) {
  if (manualMode) return;                // chế độ 2 → không kêu
  tone(BUZZER_PIN, freq, ms);            // core ESP32 3.x: không chặn vòng lặp
}

// ── Cảm biến ──────────────────────────────────────────────────────────────────
float readDistanceCm() {
  float v[3];
  int n = 0;
  for (int i = 0; i < 3; i++) {
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);
    long us = pulseIn(ECHO_PIN, HIGH, 25000);          // tối đa ~4 m
    if (us > 0) {
      float d = us * 0.0343f / 2.0f;
      if (d >= 2.0f && d <= 400.0f) v[n++] = d;
    }
    delay(10);
  }
  if (n == 0) return 400.0f;                            // không có tiếng vọng → coi như rất xa
  if (n == 1) return v[0];
  if (n == 2) return (v[0] + v[1]) / 2.0f;
  // trung vị 3 lần đo
  float a = v[0], b = v[1], c = v[2];
  return max(min(a, b), min(max(a, b), c));
}

bool readIr(int pin, int threshold) {
  int hits = 0;
  for (int i = 0; i < 3; i++) {                         // đúng 2/3 lần đọc → chống nhiễu
#if IR_ANALOG
    if (analogRead(pin) < threshold) hits++;
#else
    (void)threshold;
    if (digitalRead(pin) == LOW) hits++;
#endif
    delay(3);
  }
  return hits >= 2;
}

// ── Chấm tư thế (giống bảng mục 1 docs/logic_hoat_dong.md) ────────────────────
// IR xét TRƯỚC khoảng cách: nghiêng hẳn sang một bên thì người ra khỏi tia HC-SR04 (đo thành rất xa),
// nhưng IR bên đó vẫn thấy → vẫn là nghiêng, không phải "không có người".
void analyze(float d, bool l, bool r, const char*& st, int& sc, bool& bad) {
  if (l && r)                                        { st = "VAT_CAN";      sc = 20;  bad = true; }
  else if (l)                                        { st = "NGHIENG_TRAI"; sc = 40;  bad = true; }
  else if (r)                                        { st = "NGHIENG_PHAI"; sc = 40;  bad = true; }
  else if (d >= DIST_NO_PERSON || d <= 0.5f)         { st = "KHONG_NGUOI";  sc = 100; bad = false; }
  else if (d < DIST_TOO_CLOSE)                       { st = "CUI_GAP";      sc = 30;  bad = true; }
  else if (d >= DIST_TOO_FAR)                        { st = "NGOI_XA";      sc = 45;  bad = true; }
  else if (d >= DIST_MIN_GOOD && d <= DIST_MAX_GOOD) { st = "CHUAN";        sc = 100; bad = false; }
  else                                               { st = "BINH_THUONG";  sc = 80;  bad = false; }
}

void resetBadRun() {
  badSince = 0;
  attentionBeeped = buzzerBeeped = false;
}

void analyzeTick() {
  if (manualMode) return;                // chế độ 2: ngừng đo, tắt buzzer
  float d = readDistanceCm();
  bool l = readIr(IR_LEFT_PIN, IR_THRESHOLD_LEFT);
  bool r = readIr(IR_RIGHT_PIN, IR_THRESHOLD_RIGHT);
  bool bad;
  analyze(d, l, r, postureStatus, postureScore, bad);
  lastDist = d; lastIrL = l; lastIrR = r;

  unsigned long now = millis();
  if (!bad) {
    resetBadRun();
    return;
  }
  if (badSince == 0) badSince = now ? now : 1;
  unsigned long held = now - badSince;
  if (held >= ALERT_AFTER_MS) {
    if (!buzzerBeeped || now - lastAlert >= ALERT_REPEAT_MS) {
      buzzerBeeped = true;
      lastAlert = now;
      beep(2200, 600);                   // mốc 15 s (web cũng báo) và mỗi 30 s sau đó
      Serial.printf("[Buzzer] Canh bao: %s (%lu s)\n", postureStatus, held / 1000);
    }
  } else if (held >= ATTENTION_AFTER_MS && !attentionBeeped) {
    attentionBeeped = true;
    beep(1800, 250);                     // sai 5 s → còi kêu (web mới báo ở mốc 15 s)
    Serial.printf("[Buzzer] Chu y: %s (5 s)\n", postureStatus);
  }
}

// ── Bật / tắt nhắc ────────────────────────────────────────────────────────────
void setManual(bool manual) {
  if (manual == manualMode) return;
  manualMode = manual;
  resetBadRun();
  noTone(BUZZER_PIN);
  Serial.println(manual ? "[Mode] Che do 2 (camera) - ESP32 im lang" : "[Mode] Che do 1 (phan cung) - dang canh");
}

void checkButton() {
  if (digitalRead(BOOT_BUTTON) == HIGH) return;
  unsigned long now = millis();
  bool held = now - lastButton < 400;                   // chống dội + giữ nút chỉ tính một lần
  lastButton = now;
  if (held) return;
  setManual(!manualMode);
  if (manualMode) {
    tone(BUZZER_PIN, 800, 500);
  } else {
    tone(BUZZER_PIN, 2000, 80);
    delay(160);
    tone(BUZZER_PIN, 2000, 80);
  }
}

// ── Nhận lệnh từ server ───────────────────────────────────────────────────────
void applyServerMode(bool manual) {
  // Server chỉ được đổi chế độ khi chính nó đổi (tin cũ gửi lại / mỗi lần trả lời HTTPS đều kèm mode)
  // → không đè lên nút BOOT vừa bấm
  if (serverMode != (int)manual) {
    serverMode = manual;
    setManual(manual);
  }
}

#if NET_MODE == NET_MQTT
void onMessage(char* topic, byte* payload, unsigned int len) {
  if (strcmp(topic, topicMode) == 0) {
    applyServerMode(len >= 6 && strncmp((const char*)payload, "manual", 6) == 0);
    return;
  }
  if (strcmp(topic, topicCmd) == 0) {
    JsonDocument doc;
    if (deserializeJson(doc, payload, len)) return;
    if (doc["buzz"] | false) beep(2000, 180);           // AI vừa cảnh báo
    if (doc["reset"] | false) resetBadRun();
  }
}
#endif

// ── Kết nối ───────────────────────────────────────────────────────────────────
int wifiFails = 0;

// In các WiFi ESP32 bắt được (chỉ 2,4 GHz). Không thấy tên mình → điểm phát đang ở 5 GHz hoặc quá xa.
void listNetworks() {
  WiFi.disconnect(false);
  int n = WiFi.scanNetworks();
  Serial.printf("[WiFi] Thay %d mang 2,4 GHz:\n", n < 0 ? 0 : n);
  for (int i = 0; i < n && i < 12; i++) {
    bool same = WiFi.SSID(i) == SECRET_WIFI_SSID;
    Serial.printf("   %s '%s'  %d dBm\n", same ? "=>" : "  ", WiFi.SSID(i).c_str(), WiFi.RSSI(i));
  }
  WiFi.scanDelete();
}

void ensureWifi() {
  unsigned long now = millis();
  if (WiFi.status() == WL_CONNECTED) {
    if (wifiTrying) Serial.printf("[WiFi] Da noi '%s', IP %s\n", SECRET_WIFI_SSID, WiFi.localIP().toString().c_str());
    wifiTrying = false;
    wifiFails = 0;
    wifiRetryMs = RETRY_MIN_MS;
    return;
  }
  if (wifiTrying) {
    if (now - lastWifiTry < WIFI_TRY_MS) return;
    wifiTrying = false;                                 // không nối được → tắt sóng, chờ lâu dần cho đỡ tốn pin
    lastWifiTry = now;
    wl_status_t st = WiFi.status();
    const char* why = st == WL_NO_SSID_AVAIL  ? "khong thay WiFi nay: sai ten, WiFi 5 GHz, hoac qua xa"
                    : st == WL_CONNECT_FAILED ? "sai mat khau"
                    : st == WL_DISCONNECTED   ? "WiFi tu choi - thuong la sai mat khau"
                    :                           "het gio cho";
    Serial.printf("[WiFi] Chua noi duoc '%s' (ma %d: %s), thu lai sau %lu s\n",
                  SECRET_WIFI_SSID, (int)st, why, wifiRetryMs / 1000);
    if (wifiFails++ < 3) listNetworks();               // 3 lần đầu: in các WiFi 2,4 GHz nhìn thấy để đối chiếu tên
#if POWER_SAVE
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
#endif
    return;
  }
  if (lastWifiTry != 0) {
    if (now - lastWifiTry < wifiRetryMs) return;
    wifiRetryMs = min(wifiRetryMs * 2, (unsigned long)RETRY_MAX_MS);
  }
  lastWifiTry = now ? now : 1;
  wifiTrying = true;
  Serial.printf("[WiFi] Dang ket noi '%s'...\n", SECRET_WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);                         // tự quản việc nối lại ở trên
#if POWER_SAVE
  WiFi.setSleep(WIFI_PS_MAX_MODEM);                     // sóng ngủ giữa các nhịp của router
#endif
  WiFi.begin(SECRET_WIFI_SSID, SECRET_WIFI_PASSWORD);   // không chặn: vòng lặp vẫn chấm + bíp
}

#if NET_MODE == NET_MQTT
void ensureMqtt() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqtt.connected()) {
    mqttRetryMs = RETRY_MIN_MS;
    return;
  }
  unsigned long now = millis();
  if (lastMqttTry != 0 && now - lastMqttTry < mqttRetryMs) return;
  String cid = String("pg-esp32-") + DEVICE_ID + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.printf("[MQTT] Dang noi %s:%d ...\n", SECRET_MQTT_HOST, SECRET_MQTT_PORT);
  // Last Will: mất điện / mất mạng → broker tự báo "0"
  if (mqtt.connect(cid.c_str(), SECRET_MQTT_USER, SECRET_MQTT_PASS, topicOnline, 0, true, "0")) {
    mqtt.publish(topicOnline, "1", true);
    mqtt.subscribe(topicMode);
    mqtt.subscribe(topicCmd);
    Serial.println("[MQTT] Da ket noi");
  } else {
    // -2: không mở được TLS/cổng · 4: sai user/pass · 5: không có quyền
    Serial.printf("[MQTT] Loi %d - thu lai sau %lu s\n", mqtt.state(), mqttRetryMs / 1000);
    mqttRetryMs = min(mqttRetryMs * 2, (unsigned long)RETRY_MAX_MS);
  }
  lastMqttTry = millis();
}
#endif

// Có gì mới để gửi không: đổi trạng thái / chế độ, hoặc khoảng cách lệch đáng kể
bool sensorChanged() {
  return strcmp(postureStatus, sentStatus) != 0 || manualMode != sentMode
      || fabsf(lastDist - sentDist) >= SEND_DIST_STEP_CM;
}

#if NET_MODE == NET_HTTPS
// Tác vụ gửi: chờ tin trong outQ → POST → đẩy câu trả lời vào replyQ
void httpTask(void*) {
  String url = String(SERVER_URL) + "/api/sensor";
  String host = String(SERVER_URL);
  host.replace("https://", "");
  host.replace("http://", "");
  if (host.indexOf('/') >= 0) host = host.substring(0, host.indexOf('/'));
  WiFiClientSecure tls;
#ifdef SECRET_SERVER_CA_CERT
  tls.setCACert(SECRET_SERVER_CA_CERT);   // kiểm tra chứng chỉ web
#else
  tls.setInsecure();                      // vẫn mã hoá TLS, nhưng không xác minh web
#endif
  HTTPClient http;
  http.setReuse(true);                    // giữ kết nối → khỏi bắt tay TLS mỗi lần gửi
  http.setTimeout(20000);                 // Render miễn phí ngủ dậy mất ~30–50 s: hết giờ thì lần sau thử lại
  http.setConnectTimeout(15000);
  Outgoing out;
  for (;;) {
    if (xQueueReceive(outQ, &out, portMAX_DELAY) != pdTRUE) continue;
    httpBusy = true;
    Reply rep = { -1, false, false, false, out.status, out.dist, out.manual };
    if (WiFi.status() == WL_CONNECTED && http.begin(tls, url)) {
      http.addHeader("Content-Type", "application/json");
      http.addHeader("X-Device-Token", SECRET_DEVICE_TOKEN);
      http.addHeader("X-Device-Id", DEVICE_ID);
      int code = http.POST((uint8_t*)out.body, strlen(out.body));
      if (code == 200) {
        JsonDocument doc;
        if (!deserializeJson(doc, http.getString())) {
          rep.ok = true;
          const char* m = doc["mode"] | "";
          rep.mode = strcmp(m, "manual") == 0 ? 1 : strcmp(m, "auto") == 0 ? 0 : -1;
          rep.buzz = doc["buzz"] | false;
          rep.reset = doc["reset"] | false;
        }
      } else {
        // <0: không nối được (mạng / web đang ngủ dậy) · 401: sai DEVICE_TOKEN · 503: web chưa cài DEVICE_TOKEN
        if (code < 0) {
          // Chỉ rõ hỏng ở đâu: không tra được tên miền (WiFi không có Internet) hay bắt tay TLS thất bại
          char tlsErr[96] = "";
          tls.lastError(tlsErr, sizeof(tlsErr));
          IPAddress ip;
          bool dns = WiFi.hostByName(host.c_str(), ip) == 1;
          Serial.printf("[HTTPS] Loi %d (%s) | DNS %s | TLS: %s\n", code, http.errorToString(code).c_str(),
                        dns ? ip.toString().c_str() : "LOI - WiFi khong co Internet?", tlsErr[0] ? tlsErr : "-");
        } else {
          Serial.printf("[HTTPS] Loi %d\n", code);
        }
        http.end();                       // bỏ kết nối hỏng, lần sau mở lại
      }
    }
    xQueueOverwrite(replyQ, &rep);
    httpBusy = false;
  }
}

// Vòng lặp chính: nhận câu trả lời (không chờ)
void pollReply() {
  Reply rep;
  if (xQueueReceive(replyQ, &rep, 0) != pdTRUE) return;
  if (!rep.ok) {
    httpRetryMs = min(max(httpRetryMs * 2, (unsigned long)5000), (unsigned long)60000);  // 5 s, 10 s … 60 s
    return;
  }
  httpRetryMs = 0;
  sentStatus = rep.status; sentDist = rep.dist; sentMode = rep.manual;
  Serial.printf("[HTTPS] %s | %s | %.1fcm | %d%% | IR %d%d\n", DEVICE_ID, postureStatus, lastDist, postureScore, lastIrL, lastIrR);
  if (rep.mode >= 0) applyServerMode(rep.mode == 1);
  if (rep.buzz) beep(2000, 180);          // AI vừa cảnh báo
  if (rep.reset) resetBadRun();
}
#endif

void sendSensor() {
#if NET_MODE == NET_OFF
  return;
#else
#if NET_MODE == NET_MQTT
  if (!mqtt.connected()) return;
#else
  if (WiFi.status() != WL_CONNECTED || httpBusy) return;
#endif
  JsonDocument doc;
#if NET_MODE == NET_MQTT
  doc["token"] = SECRET_DEVICE_TOKEN;     // MQTT không có header → token nằm trong tin
#endif
  doc["status"] = postureStatus;
  doc["score"] = postureScore;
  doc["distance_cm"] = roundf(lastDist * 10.0f) / 10.0f;
  doc["ir_left"] = lastIrL ? 1 : 0;
  doc["ir_right"] = lastIrR ? 1 : 0;
  doc["buzzer"] = buzzerBeeped ? 1 : 0;
#if NET_MODE == NET_MQTT
  char buf[256];
  size_t n = serializeJson(doc, buf, sizeof(buf));
  if (mqtt.publish(topicSensor, (const uint8_t*)buf, n, false)) {
    sentStatus = postureStatus; sentDist = lastDist; sentMode = manualMode;
    Serial.printf("[MQTT] %s | %.1fcm | %d%% | IR %d%d\n", postureStatus, lastDist, postureScore, lastIrL, lastIrR);
  }
#else
  Outgoing out;
  serializeJson(doc, out.body, sizeof(out.body));
  out.status = postureStatus;
  out.dist = lastDist;
  out.manual = manualMode;
  httpBusy = true;
  xQueueOverwrite(outQ, &out);
#endif
#endif
}

// ── setup / loop ──────────────────────────────────────────────────────────────
void setup() {
#if POWER_SAVE
  setCpuFrequencyMhz(80);               // 240 → 80 MHz (mức thấp nhất mà WiFi còn chạy)
#endif
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
#if IR_ANALOG
  pinMode(IR_LEFT_PIN, INPUT);
  pinMode(IR_RIGHT_PIN, INPUT);
#else
  pinMode(IR_LEFT_PIN, INPUT_PULLUP);     // trở kéo lên bên trong → không cần trở 10kΩ ngoài
  pinMode(IR_RIGHT_PIN, INPUT_PULLUP);
#endif
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(BOOT_BUTTON, INPUT_PULLUP);
  digitalWrite(TRIG_PIN, LOW);

  snprintf(topicSensor, sizeof(topicSensor), "%s/%s/sensor", TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicOnline, sizeof(topicOnline), "%s/%s/online", TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicMode,   sizeof(topicMode),   "%s/%s/mode",   TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicCmd,    sizeof(topicCmd),    "%s/%s/cmd",    TOPIC_PREFIX, DEVICE_ID);

#if NET_MODE == NET_MQTT
#ifdef SECRET_MQTT_CA_CERT
  net.setCACert(SECRET_MQTT_CA_CERT);   // kiểm tra chứng chỉ broker
#else
  net.setInsecure();                    // vẫn mã hoá TLS, nhưng không xác minh broker
#endif
  mqtt.setServer(SECRET_MQTT_HOST, SECRET_MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);
#elif NET_MODE == NET_HTTPS
  outQ = xQueueCreate(1, sizeof(Outgoing));
  replyQ = xQueueCreate(1, sizeof(Reply));
  xTaskCreate(httpTask, "pg-https", 12288, nullptr, 1, nullptr);
#endif

  Serial.println("\n=== PostureGuard ESP32 - che do phan cung ===");
  tone(BUZZER_PIN, 2000, 100);          // bíp khởi động
#if NET_MODE == NET_OFF
  WiFi.mode(WIFI_OFF);                  // không gửi gì → tắt hẳn sóng cho đỡ tốn pin
  Serial.println("[Mang] Tat - ESP32 tu do va tu bip");
#else
#if NET_MODE == NET_HTTPS
  Serial.printf("[Mang] Gui HTTPS len %s - ma may %s\n", SERVER_URL, DEVICE_ID);
#else
  Serial.printf("[Mang] Gui MQTT qua %s\n", SECRET_MQTT_HOST);
#endif
  ensureWifi();
#endif
}

void loop() {
  checkButton();
#if NET_MODE != NET_OFF
  ensureWifi();
#endif
#if NET_MODE == NET_MQTT
  ensureMqtt();
  mqtt.loop();
#elif NET_MODE == NET_HTTPS
  pollReply();
#endif

  unsigned long now = millis();
  bool empty = strcmp(postureStatus, "KHONG_NGUOI") == 0;
  if (now - lastAnalyze >= (empty ? ANALYZE_EMPTY_MS : ANALYZE_INTERVAL_MS)) {
    lastAnalyze = now;
    analyzeTick();
  }
  unsigned long sinceSend = now - lastSend;
  bool due = sinceSend >= SEND_IDLE_MS || (sinceSend >= SEND_MIN_MS && sensorChanged());
  if (due && sinceSend >= httpRetryMs) {               // HTTPS lỗi → giãn dần, không gửi dồn
    lastSend = now;
    sendSensor();
  }
#if POWER_SAVE
  delay(20);                            // nhường CPU cho tác vụ rảnh → lõi nghỉ, đỡ tốn điện
#endif
}
