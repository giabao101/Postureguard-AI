// thingProperties.h — PHẢI KHỚP với 5 biến của Thing trên Arduino Cloud (tên + kiểu + quyền).
// Nếu Arduino Cloud tự sinh file này cho bạn, chỉ cần kiểm tra tên/kiểu giống bảng dưới.
//
//   Tên biến         Kiểu     Quyền        Cập nhật
//   score            Integer  Read Only    On change
//   distance_cm      Float    Read Only    On change (ngưỡng 0,5)
//   posture_status   String   Read Only    On change
//   ir_flags         Integer  Read Only    On change   (bit0 = IR trái, bit1 = IR phải)
//   cloud_cmd        Integer  Read & Write On change   (lệnh từ Render: chế độ thủ công / bíp / reset)

#include <ArduinoIoTCloud.h>
#include <Arduino_ConnectionHandler.h>
#include "arduino_secrets.h"

const char DEVICE_LOGIN_NAME[] = SECRET_DEVICE_ID;   // "Device ID" khi thêm thiết bị ESP32 trên Arduino Cloud
const char SSID[]              = SECRET_SSID;
const char PASS[]              = SECRET_OPTIONAL_PASS;
const char DEVICE_KEY[]        = SECRET_DEVICE_KEY;  // "Secret Key" — chỉ hiện MỘT lần khi thêm thiết bị

void onCloudCmdChange();

int score;
float distance_cm;
String posture_status;
int ir_flags;
int cloud_cmd;

void initProperties() {
  ArduinoCloud.setBoardId(DEVICE_LOGIN_NAME);
  ArduinoCloud.setSecretDeviceKey(DEVICE_KEY);
  ArduinoCloud.addProperty(score, READ, ON_CHANGE, NULL);
  ArduinoCloud.addProperty(distance_cm, READ, ON_CHANGE, NULL, 0.5);
  ArduinoCloud.addProperty(posture_status, READ, ON_CHANGE, NULL);
  ArduinoCloud.addProperty(ir_flags, READ, ON_CHANGE, NULL);
  ArduinoCloud.addProperty(cloud_cmd, READWRITE, ON_CHANGE, onCloudCmdChange);
}

WiFiConnectionHandler ArduinoIoTPreferredConnection(SSID, PASS);
