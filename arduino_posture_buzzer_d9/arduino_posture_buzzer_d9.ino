// ==============================================================================
//  POSTURE GUARD ARDUINO CONTROLLER v14.1 (BUZZER CHÂN D9)
// ==============================================================================
//  Phần cứng:
//    - Cảm biến siêu âm HC-SR04: TRIG = A0, ECHO = A1
//    - Cảm biến hồng ngoại IR:   IR_LEFT = A4, IR_RIGHT = A5
//    - Còi Buzzer cảnh báo:      BUZZER = D9 (Chân Digital 9)
//    - LED chỉ thị:              LED_BUILTIN (Chân 13)
//
//  Logic cảnh báo:
//    1. Khi chạy độc lập (không mở web) hoặc có kết nối Mini PC:
//       - Buzzer D9 chỉ kêu DUY NHẤT 1 LẦN khi phát hiện tư thế sai (bíp 250ms).
//       - Kêu trước khi Web phát giọng nói cảnh báo.
//       - Chỉ kêu lại khi người dùng đã ngồi đúng rồi sau đó lại bị sai tư thế.
//    2. Khi chuyển sang Chế độ Thủ Công (Manual Mode):
//       - Arduino nhận lệnh "MODE_MANUAL" -> Vô hiệu hóa cảm biến & TẮT BUZZER hoàn toàn.
//       - Nhận lệnh "MODE_AUTO" -> Kích hoạt lại bình thường.
// ==============================================================================

#define TRIG_PIN      A0
#define ECHO_PIN      A1
#define IR_LEFT_PIN   A4
#define IR_RIGHT_PIN  A5
#define BUZZER_PIN    9   // Chân Buzzer D9
#define LED_PIN       13

// Ngưỡng khoảng cách (cm)
#define DIST_MIN_GOOD 18.0
#define DIST_MAX_GOOD 25.0
#define DIST_TOO_CLOSE 10.0
#define DIST_TOO_FAR   40.0
#define DIST_NO_PERSON 80.0

// Ngưỡng cảm biến IR
#define IR_THRESHOLD_LEFT  450
#define IR_THRESHOLD_RIGHT 400

// Biến trạng thái
bool isManualMode = false;        // true = Chế độ thủ công (Buzzer & cảnh báo bị tắt)
bool buzzerAlreadyBeeped = false; // Cờ đảm bảo buzzer CHỈ kêu DUY NHẤT 1 LẦN cho 1 đợt sai
unsigned long badPostureStartTime = 0;
bool isBadPosture = false;
unsigned long lastSerialSendTime = 0;
unsigned long ledBlinkTimer = 0;
bool ledState = false;

// ── Hàm đo khoảng cách siêu âm (Lọc trung bình) ──────────────────────────────
float readDistanceCm() {
  float total = 0;
  int validCount = 0;
  for (int i = 0; i < 3; i++) {
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);
    
    long duration = pulseIn(ECHO_PIN, HIGH, 25000); // timeout 25ms (~4m)
    if (duration > 0) {
      float d = (duration * 0.0343) / 2.0;
      if (d >= 2.0 && d <= 400.0) {
        total += d;
        validCount++;
      }
    }
    delay(15);
  }
  if (validCount == 0) return 400.0;
  return total / validCount;
}

// ── Hàm đọc cảm biến hồng ngoại IR ──────────────────────────────────────────
bool readIr(int pin, int threshold) {
  int count = 0;
  for (int i = 0; i < 3; i++) {
    if (analogRead(pin) < threshold) count++;
    delay(5);
  }
  return count >= 2;
}

// ── Hàm phát tiếng Buzzer DUY NHẤT 1 LẦN ────────────────────────────────────
void beepOnce() {
  if (isManualMode) return; // Chế độ thủ công -> Tuyệt đối không kêu
  
  // Phát 1 tiếng bíp dứt khoát 1800Hz trong 250ms
  tone(BUZZER_PIN, 1800, 250);
  digitalWrite(LED_PIN, HIGH);
  delay(250);
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);
  digitalWrite(LED_PIN, LOW);
}

void setup() {
  Serial.begin(9600);
  
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(IR_LEFT_PIN, INPUT);
  pinMode(IR_RIGHT_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LED_PIN, OUTPUT);
  
  digitalWrite(TRIG_PIN, LOW);
  digitalWrite(BUZZER_PIN, LOW);
  digitalWrite(LED_PIN, LOW);
  
  // Tiếng bíp khởi động nhẹ nhàng khi cấp nguồn
  tone(BUZZER_PIN, 2000, 100);
  delay(120);
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);

  Serial.println(F("ARDUINO_READY"));
  Serial.println(F("PostureGuard Hardware v14.1 (Buzzer Pin D9) Initialized."));
}

void loop() {
  unsigned long now = millis();

  // ── 1. ĐỌC LỆNH TỪ PC (app_hybrid.py) ──────────────────────────────────────
  if (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    cmd.toUpperCase();
    
    if (cmd == "MODE_MANUAL" || cmd == "MANUAL_ON") {
      isManualMode = true;
      noTone(BUZZER_PIN);
      digitalWrite(BUZZER_PIN, LOW);
      digitalWrite(LED_PIN, LOW);
      buzzerAlreadyBeeped = false;
      Serial.println(F("ACK:MODE_MANUAL_ENABLED"));
    }
    else if (cmd == "MODE_AUTO" || cmd == "MANUAL_OFF" || cmd == "AUTO_ON") {
      isManualMode = false;
      buzzerAlreadyBeeped = false;
      badPostureStartTime = 0;
      Serial.println(F("ACK:MODE_AUTO_ENABLED"));
    }
    else if (cmd == "BUZZ_ONCE") {
      if (!isManualMode) {
        beepOnce();
        Serial.println(F("ACK:BEEP_EXECUTED"));
      }
    }
    else if (cmd == "RESET") {
      buzzerAlreadyBeeped = false;
      badPostureStartTime = 0;
      noTone(BUZZER_PIN);
      digitalWrite(BUZZER_PIN, LOW);
      Serial.println(F("ACK:RESET_OK"));
    }
  }

  // Nếu ở chế độ Manual (Thủ công) -> Không đọc cảm biến, không kêu buzzer
  if (isManualMode) {
    digitalWrite(LED_PIN, LOW);
    delay(100);
    return;
  }

  // ── 2. ĐỌC CẢM BIẾN & PHÂN TÍCH TƯ THẾ ────────────────────────────────────
  float dist = readDistanceCm();
  bool irL = readIr(IR_LEFT_PIN, IR_THRESHOLD_LEFT);
  bool irR = readIr(IR_RIGHT_PIN, IR_THRESHOLD_RIGHT);

  String status = "GOOD_POSTURE";
  int score = 100;
  bool currentIsBad = false;

  if (dist >= DIST_NO_PERSON || dist <= 0.5) {
    status = "KHONG_NGUOI";
    score = 100;
    currentIsBad = false;
  }
  else if (irL && irR) {
    status = "VAT_CAN";
    score = 20;
    currentIsBad = true;
  }
  else if (irL) {
    status = "NGHIENG_TRAI";
    score = 40;
    currentIsBad = true;
  }
  else if (irR) {
    status = "NGHIENG_PHAI";
    score = 40;
    currentIsBad = true;
  }
  else if (dist < DIST_TOO_CLOSE) {
    status = "CUI_GAP";
    score = 30;
    currentIsBad = true;
  }
  else if (dist >= DIST_TOO_FAR) {
    status = "NGOI_XA";
    score = 45;
    currentIsBad = true;
  }
  else if (dist >= DIST_MIN_GOOD && dist <= DIST_MAX_GOOD) {
    status = "GOOD_POSTURE";
    score = 100;
    currentIsBad = false;
  }
  else {
    status = "BINH_THUONG";
    score = 80;
    currentIsBad = false;
  }

  // ── 3. LOGIC BUZZER KÊU DUY NHẤT 1 LẦN TRƯỚC KHI WEB CẢNH BÁO ──────────────
  if (currentIsBad) {
    if (badPostureStartTime == 0) {
      badPostureStartTime = now;
    }
    
    // Nếu sai tư thế duy trì > 1.2 giây
    if (now - badPostureStartTime >= 1200) {
      // Chỉ kêu DUY NHẤT 1 LẦN cho cả đợt sai này
      if (!buzzerAlreadyBeeped) {
        beepOnce();
        buzzerAlreadyBeeped = true; // Đánh dấu đã kêu, không kêu thêm lần nào nữa
      }
    }

    // Nhấp nháy LED cảnh báo
    if (now - ledBlinkTimer >= 400) {
      ledBlinkTimer = now;
      ledState = !ledState;
      digitalWrite(LED_PIN, ledState);
    }
  } else {
    // Khi người dùng đã ngồi thẳng / đúng tư thế trở lại
    badPostureStartTime = 0;
    buzzerAlreadyBeeped = false; // Reset cờ để sẵn sàng cho lần sai tiếp theo
    digitalWrite(LED_PIN, LOW);
  }

  // ── 4. GỬI DỮ LIỆU ĐỊNH KỲ LÊN MINI PC (app_hybrid.py) ────────────────────
  if (now - lastSerialSendTime >= 150) {
    lastSerialSendTime = now;
    
    // Format gửi: 📌 STATUS | Điểm: XX% | YY.Ycm | IR: L_ | BZ: 0/1
    Serial.print(F("📌 "));
    Serial.print(status);
    Serial.print(F(" | Điểm: "));
    Serial.print(score);
    Serial.print(F("% | "));
    Serial.print(dist, 1);
    Serial.print(F("cm | IR: "));
    Serial.print(irL ? "L" : "_");
    Serial.print(irR ? "R" : "_");
    Serial.print(F(" | BZ: "));
    Serial.println(buzzerAlreadyBeeped ? "1" : "0");
  }

  delay(40);
}
