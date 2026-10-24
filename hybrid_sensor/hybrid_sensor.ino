#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET    -1
#define SCREEN_ADDRESS 0x3C

// Khai báo chân I2C
#define SDA_PIN 16
#define SCL_PIN 17

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);

void setup() {
  Serial.begin(115200);
  
  // Khởi tạo I2C với chân tùy chỉnh
  Wire.begin(SDA_PIN, SCL_PIN);
  
  // Khởi tạo OLED
  if(!display.begin(SSD1306_SWITCHCAPVCC, SCREEN_ADDRESS)) {
    Serial.println(F("SSD1306 allocation failed"));
    for(;;);
  }
  
  Serial.println("OLED initialized!");
  
  // Xóa buffer
  display.clearDisplay();
  
  // Test 1: Hiển thị text
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.println("Hello ESP32!");
  display.println("OLED Test");
  display.println("SDA:16 SCL:17");
  display.display();
  delay(2000);
  
  // Test 2: Vẽ hình
  display.clearDisplay();
  display.drawRect(0, 0, 128, 64, SSD1306_WHITE);
  display.fillCircle(64, 32, 20, SSD1306_WHITE);
  display.display();
  delay(2000);
  
  // Test 3: Đếm số
  display.clearDisplay();
  display.setTextSize(2);
  display.setCursor(0, 0);
  display.println("Count:");
  display.display();
}

void loop() {
  static int counter = 0;
  
  display.fillRect(0, 30, 128, 30, SSD1306_BLACK);
  display.setTextSize(3);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(20, 30);
  display.println(counter);
  display.display();
  
  counter++;
  if(counter > 999) counter = 0;
  
  delay(500);
}