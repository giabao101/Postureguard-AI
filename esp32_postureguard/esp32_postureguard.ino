// ==============================================================================
//  POSTURE GUARD — ESP32 WIFI SENSOR v15
// ==============================================================================
//  Gửi dữ liệu cảm biến lên cloud (Render) qua HTTPS mỗi giây, không cần PC Mini.
//
//  Đấu nối (xem HUONG_DAN_TRIEN_KHAI.md mục 5):
//    HC-SR04 VCC → VIN (5V) | GND → GND | TRIG → GPIO 5
//    HC-SR04 ECHO → [1kΩ] → GPIO 18, và GPIO 18 → [2kΩ] → GND   (BẮT BUỘC chia áp 5V → 3,3V)
//    IR trái OUT → GPIO 34 | IR phải OUT → GPIO 35 (chỉ đọc, cần trở kéo lên 10kΩ → 3,3V)
//    Buzzer + → GPIO 19 | Buzzer − → GND
//
//  Thư viện: ArduinoJson (Benoit Blanchon) ≥ 7. Board: "ESP32 Dev Module" (core ≥ 3.0).
//  ESP32 chỉ bắt WiFi 2,4 GHz.
// ==============================================================================

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

// ── CẤU HÌNH ──────────────────────────────────────────────────────────────────
// Bí mật (WiFi, token) nằm trong secrets.h — copy secrets.h.example → secrets.h rồi điền.
// secrets.h đã được .gitignore chặn, không bao giờ lên GitHub.
#include "secrets.h"
const char* WIFI_SSID     = SECRET_WIFI_SSID;
const char* WIFI_PASSWORD = SECRET_WIFI_PASSWORD;
const char* DEVICE_TOKEN  = SECRET_DEVICE_TOKEN;
const char* CLOUD_URL     = "https://postureguard-fnyi.onrender.com";  // KHÔNG có "/" ở cuối
// Mã máy của PC Mini cùng bàn (dòng "Mã máy" khi chạy edge_client.py) — chữ thường, không dấu cách
const char* DEVICE_ID     = "pg-demo-s5suc";

// ── Chân ──────────────────────────────────────────────────────────────────────
#define TRIG_PIN      5
#define ECHO_PIN      18
#define IR_LEFT_PIN   34
#define IR_RIGHT_PIN  35
#define BUZZER_PIN    19

// Cảm biến IR: module ra tín hiệu SỐ (LOW = có vật) → để IR_ANALOG 0.
// Module ra tín hiệu TƯƠNG TỰ → đặt 1 và chỉnh ngưỡng (ADC ESP32 0–4095).
#define IR_ANALOG           0
#define IR_THRESHOLD_LEFT   1800
#define IR_THRESHOLD_RIGHT  1600

// Ngưỡng khoảng cách (cm) — giống bản Uno
#define DIST_MIN_GOOD   18.0
#define DIST_MAX_GOOD   25.0
#define DIST_TOO_CLOSE  10.0
#define DIST_TOO_FAR    40.0
#define DIST_NO_PERSON  80.0

#define SEND_INTERVAL_MS   1000
#define BAD_BEEP_AFTER_MS  1200

bool isManualMode = false;
bool buzzerAlreadyBeeped = false;
unsigned long badPostureStartTime = 0;
unsigned long lastSendTime = 0;
unsigned long lastWifiTry = 0;
int failCount = 0;

String lastStatus = "KHOI_DONG";
int lastScore = 100;
float lastDist = 0;
bool lastIrL = false, lastIrR = false;

// ── Cảm biến ──────────────────────────────────────────────────────────────────
float readDistanceCm() {
  float total = 0;
  int valid = 0;
  for (int i = 0; i < 3; i++) {
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);
    long duration = pulseIn(ECHO_PIN, HIGH, 25000);
    if (duration > 0) {
      float d = duration * 0.0343f / 2.0f;
      if (d >= 2.0f && d <= 400.0f) { total += d; valid++; }
    }
    delay(15);
  }
  return valid ? total / valid : 400.0f;
}

bool readIr(int pin, int threshold) {
  int hits = 0;
  for (int i = 0; i < 3; i++) {
#if IR_ANALOG
    if (analogRead(pin) < threshold) hits++;
#else
    if (digitalRead(pin) == LOW) hits++;
#endif
    delay(5);
  }
  return hits >= 2;
}

void beepOnce(int freq = 1800, int ms = 250) {
  if (isManualMode) return;
  tone(BUZZER_PIN, freq, ms);
  delay(ms);
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);
}

// ── Phân tích tư thế (giống firmware Uno v14.1) ───────────────────────────────
void analyze(float dist, bool irL, bool irR, String &status, int &score, bool &bad) {
  if (dist >= DIST_NO_PERSON || dist <= 0.5f) { status = "KHONG_NGUOI"; score = 100; bad = false; }
  else if (irL && irR)               { status = "VAT_CAN";      score = 20;  bad = true; }
  else if (irL)                      { status = "NGHIENG_TRAI"; score = 40;  bad = true; }
  else if (irR)                      { status = "NGHIENG_PHAI"; score = 40;  bad = true; }
  else if (dist < DIST_TOO_CLOSE)    { status = "CUI_GAP";      score = 30;  bad = true; }
  else if (dist >= DIST_TOO_FAR)     { status = "NGOI_XA";      score = 45;  bad = true; }
  else if (dist >= DIST_MIN_GOOD && dist <= DIST_MAX_GOOD) { status = "CHUAN"; score = 100; bad = false; }
  else                               { status = "BINH_THUONG";  score = 80;  bad = false; }
}

// ── WiFi ──────────────────────────────────────────────────────────────────────
void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  if (millis() - lastWifiTry < 10000 && lastWifiTry != 0) return;
  lastWifiTry = millis();
  Serial.printf("[WiFi] Dang ket noi '%s'...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 8000) delay(250);
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WiFi] ✅ Da ket noi! IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("[WiFi] ❌ Chua ket noi duoc (kiem tra ten/mat khau, bang tan 2.4GHz)");
  }
}

// ── Gửi lên cloud ─────────────────────────────────────────────────────────────
void sendToCloud() {
  if (WiFi.status() != WL_CONNECTED) return;
  WiFiClientSecure client;
  // Không ghim chứng chỉ để chạy được ngay với Render; dữ liệu vẫn được mã hoá TLS.
  // Muốn chặt hơn: dùng client.setCACert(<chứng chỉ gốc>) thay cho setInsecure().
  client.setInsecure();
  HTTPClient http;
  http.setTimeout(8000);
  if (!http.begin(client, String(CLOUD_URL) + "/api/sensor")) return;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Token", DEVICE_TOKEN);
  http.addHeader("X-Device-Id", DEVICE_ID);

  JsonDocument doc;
  doc["status"] = lastStatus;
  doc["score"] = lastScore;
  doc["distance_cm"] = lastDist;
  doc["ir_left"] = lastIrL ? 1 : 0;
  doc["ir_right"] = lastIrR ? 1 : 0;
  doc["buzzer"] = buzzerAlreadyBeeped ? 1 : 0;
  String body;
  serializeJson(doc, body);

  int code = http.POST(body);
  if (code == 200) {
    failCount = 0;
    JsonDocument res;
    if (!deserializeJson(res, http.getString())) {
      bool manual = String((const char*)(res["mode"] | "auto")) == "manual";
      if (manual != isManualMode) {
        isManualMode = manual;
        Serial.println(manual ? "[Cloud] Che do THU CONG — tat buzzer" : "[Cloud] Che do TU DONG");
        noTone(BUZZER_PIN);
      }
      if (res["buzz"] | false) beepOnce(2000, 180);          // AI trên PC Mini vừa cảnh báo
      if (res["reset"] | false) { buzzerAlreadyBeeped = false; badPostureStartTime = 0; }
    }
    Serial.printf("[Cloud] OK | %s | %.1fcm | %d%%\n", lastStatus.c_str(), lastDist, lastScore);
  } else if (code == 401) {
    Serial.println("[Cloud] ❌ SAI DEVICE_TOKEN — sửa cho giống hệt biến DEVICE_TOKEN trên Render");
  } else {
    failCount++;
    Serial.printf("[Cloud] ⚠️ Loi %d (%s) — lan %d\n", code, http.errorToString(code).c_str(), failCount);
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(IR_LEFT_PIN, INPUT);     // GPIO 34/35 không có trở kéo lên nội bộ
  pinMode(IR_RIGHT_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(TRIG_PIN, LOW);
  digitalWrite(BUZZER_PIN, LOW);
  tone(BUZZER_PIN, 2000, 100);
  delay(120);
  noTone(BUZZER_PIN);
  Serial.println("PostureGuard ESP32 v15 khoi dong");
  ensureWifi();
}

void loop() {
  unsigned long now = millis();
  ensureWifi();

  if (!isManualMode) {
    float dist = readDistanceCm();
    bool irL = readIr(IR_LEFT_PIN, IR_THRESHOLD_LEFT);
    bool irR = readIr(IR_RIGHT_PIN, IR_THRESHOLD_RIGHT);
    String status; int score; bool bad;
    analyze(dist, irL, irR, status, score, bad);
    lastStatus = status; lastScore = score; lastDist = dist; lastIrL = irL; lastIrR = irR;

    // Buzzer kêu MỘT lần cho mỗi đợt sai (giống bản Uno), kể cả khi mất mạng
    if (bad) {
      if (badPostureStartTime == 0) badPostureStartTime = now;
      if (now - badPostureStartTime >= BAD_BEEP_AFTER_MS && !buzzerAlreadyBeeped) {
        beepOnce();
        buzzerAlreadyBeeped = true;
      }
    } else {
      badPostureStartTime = 0;
      buzzerAlreadyBeeped = false;
    }
  }

  // Mất mạng lâu → giãn chu kỳ gửi để đỡ tốn pin/CPU (tối đa 10 giây)
  unsigned long interval = SEND_INTERVAL_MS * (unsigned long)min(10, 1 + failCount);
  if (now - lastSendTime >= interval) {
    lastSendTime = now;
    sendToCloud();
  }
  delay(40);
}
