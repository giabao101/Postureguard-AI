// ==============================================================================
//  POSTURE GUARD — ESP32 GỬI DỮ LIỆU QUA MQTT (WiFi) — thay cho ESPHome
// ==============================================================================
//  Đọc HC-SR04 + 2 cảm biến IR, tự chấm tư thế, buzzer kêu MỘT lần cho mỗi đợt ngồi sai
//  (chạy cả khi mất mạng), gửi số liệu lên broker MQTT mỗi giây. Server Render (mqtt_bridge.py)
//  nghe broker, đưa vào FSM y như POST /api/sensor, rồi gửi lại chế độ / lệnh bíp / lệnh reset.
//
//  Đấu nối — đúng docs/so_do_noi_day_esp32.png:
//    HC-SR04 VCC → VIN (5V) | GND → GND | TRIG → GPIO 5
//    HC-SR04 ECHO → [1kΩ] → GPIO 18, và GPIO 18 → [2kΩ] → GND   (BẮT BUỘC chia áp 5V → 3,3V)
//    IR trái OUT → GPIO 34 | IR phải OUT → GPIO 35 (chỉ đọc, trở kéo lên 10kΩ → 3,3V)
//    IR VCC → 3V3 (để tín hiệu không vượt 3,3V) | Buzzer thụ động + → GPIO 19, − → GND
//
//  Chủ đề MQTT (<id> = DEVICE_ID):
//    gửi   postureguard/<id>/sensor  {"token","status","score","distance_cm","ir_left","ir_right","buzzer"}
//    gửi   postureguard/<id>/online  "1" / "0" (Last Will khi mất điện, mất mạng)
//    nhận  postureguard/<id>/mode    "auto" | "manual"   (thủ công → tắt buzzer)
//    nhận  postureguard/<id>/cmd     {"buzz":true}  → bíp 2000 Hz/180 ms (AI vừa cảnh báo)
//                                    {"reset":true} → xoá cờ đã bíp
//
//  Arduino IDE: Board "ESP32 Dev Module" (core esp32 ≥ 3.0).
//  Thư viện (Library Manager): PubSubClient (Nick O'Leary) ≥ 2.8, ArduinoJson (Benoit Blanchon) ≥ 7.
//  Bí mật nằm trong secrets.h — copy secrets.h.example → secrets.h rồi điền (đã bị .gitignore chặn).
//  ESP32 chỉ bắt WiFi 2,4 GHz.
// ==============================================================================

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "secrets.h"

// ── CẤU HÌNH ──────────────────────────────────────────────────────────────────
// Mã máy trên web (chữ thường, không dấu cách) — giống bản ESPHome cũ
const char* DEVICE_ID    = "pg-demo-s5suc";
const char* TOPIC_PREFIX = "postureguard";     // phải giống MQTT_TOPIC_PREFIX trên Render

// ── Chân (theo sơ đồ) ─────────────────────────────────────────────────────────
#define TRIG_PIN      5
#define ECHO_PIN      18
#define IR_LEFT_PIN   34
#define IR_RIGHT_PIN  35
#define BUZZER_PIN    19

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

#define ANALYZE_INTERVAL_MS  200     // chấm 5 lần/giây
#define SEND_INTERVAL_MS     1000    // gửi 1 lần/giây
#define BAD_BEEP_AFTER_MS    1200    // sai liên tục 1,2 s → bíp 1 lần
#define WIFI_RETRY_MS        10000
#define MQTT_RETRY_MS        5000

// ── Trạng thái ────────────────────────────────────────────────────────────────
bool manualMode = false;
bool buzzerBeeped = false;
unsigned long badSince = 0;
unsigned long lastAnalyze = 0, lastSend = 0, lastWifiTry = 0, lastMqttTry = 0;

const char* postureStatus = "KHOI_DONG";
int postureScore = 100;
float lastDist = 0;
bool lastIrL = false, lastIrR = false;

char topicSensor[96], topicOnline[96], topicMode[96], topicCmd[96];

WiFiClientSecure net;
PubSubClient mqtt(net);

// ── Buzzer ────────────────────────────────────────────────────────────────────
void beep(int freq, int ms) {
  if (manualMode) return;                // chế độ thủ công → không kêu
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
void analyze(float d, bool l, bool r, const char*& st, int& sc, bool& bad) {
  if (d >= DIST_NO_PERSON || d <= 0.5f)              { st = "KHONG_NGUOI";  sc = 100; bad = false; }
  else if (l && r)                                   { st = "VAT_CAN";      sc = 20;  bad = true; }
  else if (l)                                        { st = "NGHIENG_TRAI"; sc = 40;  bad = true; }
  else if (r)                                        { st = "NGHIENG_PHAI"; sc = 40;  bad = true; }
  else if (d < DIST_TOO_CLOSE)                       { st = "CUI_GAP";      sc = 30;  bad = true; }
  else if (d >= DIST_TOO_FAR)                        { st = "NGOI_XA";      sc = 45;  bad = true; }
  else if (d >= DIST_MIN_GOOD && d <= DIST_MAX_GOOD) { st = "CHUAN";        sc = 100; bad = false; }
  else                                               { st = "BINH_THUONG";  sc = 80;  bad = false; }
}

void analyzeTick() {
  if (manualMode) return;                // thủ công: ngừng chấm, tắt buzzer (giống ESPHome)
  float d = readDistanceCm();
  bool l = readIr(IR_LEFT_PIN, IR_THRESHOLD_LEFT);
  bool r = readIr(IR_RIGHT_PIN, IR_THRESHOLD_RIGHT);
  bool bad;
  analyze(d, l, r, postureStatus, postureScore, bad);
  lastDist = d; lastIrL = l; lastIrR = r;

  // Buzzer kêu MỘT lần cho mỗi đợt sai
  unsigned long now = millis();
  if (bad) {
    if (badSince == 0) badSince = now ? now : 1;
    if (now - badSince >= BAD_BEEP_AFTER_MS && !buzzerBeeped) {
      buzzerBeeped = true;
      beep(1800, 250);
      Serial.printf("[Buzzer] Bip: %s\n", postureStatus);
    }
  } else {
    badSince = 0;
    buzzerBeeped = false;
  }
}

// ── MQTT: nhận lệnh từ server ─────────────────────────────────────────────────
void onMessage(char* topic, byte* payload, unsigned int len) {
  if (strcmp(topic, topicMode) == 0) {
    bool manual = len >= 6 && strncmp((const char*)payload, "manual", 6) == 0;
    if (manual != manualMode) {
      manualMode = manual;
      noTone(BUZZER_PIN);
      Serial.println(manual ? "[MQTT] Che do THU CONG - tat buzzer" : "[MQTT] Che do TU DONG");
    }
    return;
  }
  if (strcmp(topic, topicCmd) == 0) {
    JsonDocument doc;
    if (deserializeJson(doc, payload, len)) return;
    if (doc["buzz"] | false) beep(2000, 180);           // AI vừa cảnh báo
    if (doc["reset"] | false) { buzzerBeeped = false; badSince = 0; }
  }
}

// ── Kết nối ───────────────────────────────────────────────────────────────────
void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  if (lastWifiTry != 0 && millis() - lastWifiTry < WIFI_RETRY_MS) return;
  lastWifiTry = millis();
  Serial.printf("[WiFi] Dang ket noi '%s'...\n", SECRET_WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(SECRET_WIFI_SSID, SECRET_WIFI_PASSWORD);   // không chặn: vòng lặp vẫn chấm + bíp
}

void ensureMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
  if (lastMqttTry != 0 && millis() - lastMqttTry < MQTT_RETRY_MS) return;
  lastMqttTry = millis();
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
    Serial.printf("[MQTT] Loi %d - thu lai sau %d s\n", mqtt.state(), MQTT_RETRY_MS / 1000);
  }
}

void sendSensor() {
  if (!mqtt.connected()) return;
  JsonDocument doc;
  doc["token"] = SECRET_DEVICE_TOKEN;
  doc["status"] = postureStatus;
  doc["score"] = postureScore;
  doc["distance_cm"] = roundf(lastDist * 10.0f) / 10.0f;
  doc["ir_left"] = lastIrL ? 1 : 0;
  doc["ir_right"] = lastIrR ? 1 : 0;
  doc["buzzer"] = buzzerBeeped ? 1 : 0;
  char buf[256];
  size_t n = serializeJson(doc, buf, sizeof(buf));
  if (mqtt.publish(topicSensor, (const uint8_t*)buf, n, false)) {
    Serial.printf("[MQTT] %s | %.1fcm | %d%% | IR %d%d\n", postureStatus, lastDist, postureScore, lastIrL, lastIrR);
  }
}

// ── setup / loop ──────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(IR_LEFT_PIN, INPUT);     // GPIO 34/35 không có trở kéo lên nội bộ → dùng 10kΩ ngoài
  pinMode(IR_RIGHT_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(TRIG_PIN, LOW);

  snprintf(topicSensor, sizeof(topicSensor), "%s/%s/sensor", TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicOnline, sizeof(topicOnline), "%s/%s/online", TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicMode,   sizeof(topicMode),   "%s/%s/mode",   TOPIC_PREFIX, DEVICE_ID);
  snprintf(topicCmd,    sizeof(topicCmd),    "%s/%s/cmd",    TOPIC_PREFIX, DEVICE_ID);

#ifdef SECRET_MQTT_CA_CERT
  net.setCACert(SECRET_MQTT_CA_CERT);   // kiểm tra chứng chỉ broker
#else
  net.setInsecure();                    // vẫn mã hoá TLS, nhưng không xác minh broker
#endif
  mqtt.setServer(SECRET_MQTT_HOST, SECRET_MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);

  Serial.println("\n=== PostureGuard ESP32 (MQTT) ===");
  tone(BUZZER_PIN, 2000, 100);          // bíp khởi động
  ensureWifi();
}

void loop() {
  ensureWifi();
  ensureMqtt();
  mqtt.loop();

  unsigned long now = millis();
  if (now - lastAnalyze >= ANALYZE_INTERVAL_MS) {
    lastAnalyze = now;
    analyzeTick();
  }
  if (now - lastSend >= SEND_INTERVAL_MS) {
    lastSend = now;
    sendSensor();
  }
}
