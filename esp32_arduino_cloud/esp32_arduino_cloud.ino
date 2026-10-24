// ==============================================================================
//  POSTURE GUARD — ESP32 qua ARDUINO CLOUD (v15.2)
// ==============================================================================
//  ESP32 → Arduino Cloud (Thing, 5 biến) → Render (webhook hoặc REST API) → dashboard
//  Render → Arduino Cloud (biến cloud_cmd) → ESP32: chế độ thủ công / bíp khi AI cảnh báo / reset
//
//  Đấu nối giống esp32_postureguard.ino:
//    HC-SR04 TRIG → GPIO 5 | ECHO → [1kΩ] → GPIO 18 → [2kΩ] → GND (BẮT BUỘC chia áp)
//    IR trái → GPIO 34 | IR phải → GPIO 35 (trở kéo lên 10kΩ → 3,3V) | Buzzer → GPIO 19
//
//  Thư viện (Library Manager): ArduinoIoTCloud, Arduino_ConnectionHandler.
//  Board: "ESP32 Dev Module". WiFi 2,4 GHz.
//  Bí mật: copy arduino_secrets.h.example → arduino_secrets.h và điền.
// ==============================================================================

#include "thingProperties.h"

#define TRIG_PIN      5
#define ECHO_PIN      18
#define IR_LEFT_PIN   34
#define IR_RIGHT_PIN  35
#define BUZZER_PIN    19

// Module IR ra tín hiệu số (LOW = có vật) → 0. Ra tín hiệu tương tự → 1 và chỉnh ngưỡng (0–4095).
#define IR_ANALOG           0
#define IR_THRESHOLD_LEFT   1800
#define IR_THRESHOLD_RIGHT  1600

#define DIST_MIN_GOOD   18.0
#define DIST_MAX_GOOD   25.0
#define DIST_TOO_CLOSE  10.0
#define DIST_TOO_FAR    40.0
#define DIST_NO_PERSON  80.0

#define READ_INTERVAL_MS   1000   // đọc cảm biến & cập nhật biến mỗi giây (gói Free đủ dùng)
#define BAD_BEEP_AFTER_MS  1200

// Giải mã cloud_cmd = (số_thứ_tự << 3) | cờ
#define FLAG_MANUAL 1
#define FLAG_BUZZ   2
#define FLAG_RESET  4

bool isManualMode = false;
bool buzzerAlreadyBeeped = false;
unsigned long badPostureStartTime = 0;
unsigned long lastRead = 0;
int lastCmdSeq = -1;

float readDistanceCm() {
  float total = 0;
  int valid = 0;
  for (int i = 0; i < 3; i++) {
    digitalWrite(TRIG_PIN, LOW);  delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH); delayMicroseconds(10);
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

void beep(int freq, int ms) {
  if (isManualMode) return;
  tone(BUZZER_PIN, freq, ms);
  delay(ms);
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);
}

// Logic chấm điểm giống firmware Uno v14.1 / ESP32 WiFi
void analyze(float dist, bool irL, bool irR, String &status, int &sc, bool &bad) {
  if (dist >= DIST_NO_PERSON || dist <= 0.5f) { status = "KHONG_NGUOI"; sc = 100; bad = false; }
  else if (irL && irR)               { status = "VAT_CAN";      sc = 20;  bad = true; }
  else if (irL)                      { status = "NGHIENG_TRAI"; sc = 40;  bad = true; }
  else if (irR)                      { status = "NGHIENG_PHAI"; sc = 40;  bad = true; }
  else if (dist < DIST_TOO_CLOSE)    { status = "CUI_GAP";      sc = 30;  bad = true; }
  else if (dist >= DIST_TOO_FAR)     { status = "NGOI_XA";      sc = 45;  bad = true; }
  else if (dist >= DIST_MIN_GOOD && dist <= DIST_MAX_GOOD) { status = "CHUAN"; sc = 100; bad = false; }
  else                               { status = "BINH_THUONG";  sc = 80;  bad = false; }
}

// Render ghi biến cloud_cmd → hàm này chạy trên ESP32
void onCloudCmdChange() {
  int seq = cloud_cmd >> 3;
  bool manual = cloud_cmd & FLAG_MANUAL;
  if (manual != isManualMode) {
    isManualMode = manual;
    noTone(BUZZER_PIN);
    Serial.println(manual ? "[Cloud] Che do THU CONG - tat buzzer" : "[Cloud] Che do TU DONG");
  }
  if (seq == lastCmdSeq) return;              // cùng lệnh (ví dụ đồng bộ lại khi vừa kết nối) → bỏ qua
  bool firstSync = (lastCmdSeq < 0);
  lastCmdSeq = seq;
  if (firstSync) return;                      // giá trị cũ nhận lúc khởi động → không bíp
  if (cloud_cmd & FLAG_BUZZ) beep(2000, 180); // AI trên PC Mini vừa cảnh báo
  if (cloud_cmd & FLAG_RESET) { buzzerAlreadyBeeped = false; badPostureStartTime = 0; Serial.println("[Cloud] Reset"); }
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(IR_LEFT_PIN, INPUT);
  pinMode(IR_RIGHT_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(TRIG_PIN, LOW);
  digitalWrite(BUZZER_PIN, LOW);

  initProperties();
  ArduinoCloud.begin(ArduinoIoTPreferredConnection);
  setDebugMessageLevel(2);       // in trạng thái kết nối Arduino Cloud ra Serial Monitor
  ArduinoCloud.printDebugInfo();

  tone(BUZZER_PIN, 2000, 100); delay(120); noTone(BUZZER_PIN);
  Serial.println("PostureGuard ESP32 (Arduino Cloud) khoi dong");
}

void loop() {
  ArduinoCloud.update();
  unsigned long now = millis();
  if (isManualMode || now - lastRead < READ_INTERVAL_MS) return;
  lastRead = now;

  float dist = readDistanceCm();
  bool irL = readIr(IR_LEFT_PIN, IR_THRESHOLD_LEFT);
  bool irR = readIr(IR_RIGHT_PIN, IR_THRESHOLD_RIGHT);
  String status; int sc; bool bad;
  analyze(dist, irL, irR, status, sc, bad);

  // Gán biến → thư viện tự gửi lên Arduino Cloud khi giá trị đổi
  score = sc;
  distance_cm = dist;
  posture_status = status;
  ir_flags = (irL ? 1 : 0) | (irR ? 2 : 0);

  // Buzzer kêu MỘT lần cho mỗi đợt sai, kể cả khi mất mạng
  if (bad) {
    if (badPostureStartTime == 0) badPostureStartTime = now;
    if (now - badPostureStartTime >= BAD_BEEP_AFTER_MS && !buzzerAlreadyBeeped) {
      beep(1800, 250);
      buzzerAlreadyBeeped = true;
    }
  } else {
    badPostureStartTime = 0;
    buzzerAlreadyBeeped = false;
  }
  Serial.printf("[Sensor] %s | %.1fcm | %d%% | IR:%c%c | cloud=%s\n", status.c_str(), dist, sc,
                irL ? 'L' : '_', irR ? 'R' : '_', ArduinoCloud.connected() ? "OK" : "chua ket noi");
}
