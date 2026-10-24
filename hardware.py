"""
hardware.py — Camera & Arduino Serial dùng chung cho app_hybrid.py (local) và edge_client.py (PC Mini)
"""

import os
import platform
import re
import time

import cv2
import numpy as np

try:
    import serial
    import serial.tools.list_ports
    SERIAL_OK = True
except ImportError:
    serial = None
    SERIAL_OK = False


# ── Camera ───────────────────────────────────────────────────────────────────
def open_camera(index: int | None = None):
    idx = int(os.getenv("CAMERA_INDEX", "0")) if index is None else index
    print(f"[Camera] 📷 Đang mở camera index {idx}...")
    try:
        cap = (cv2.VideoCapture(idx, cv2.CAP_DSHOW) if platform.system() == "Windows"
               else cv2.VideoCapture(idx))
        if cap is None or not cap.isOpened():
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        try:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass
        time.sleep(0.3)
        ok, frame = cap.read()
        if not ok or frame is None or frame.size == 0:
            cap.release()
            return None
        print(f"[Camera] ✅ {cap.get(cv2.CAP_PROP_FRAME_WIDTH):.0f}x{cap.get(cv2.CAP_PROP_FRAME_HEIGHT):.0f}")
        return cap
    except Exception as e:
        print(f"[Camera] ❌ Lỗi mở camera: {e}")
        return None


def open_camera_with_retry(attempts: int = 3):
    for i in range(attempts):
        cap = open_camera()
        if cap is not None:
            return cap
        if i < attempts - 1:
            time.sleep(1.0)
    return None


def make_standby_jpeg(quality: int = 80) -> bytes:
    h, w = 720, 1280
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = (42, 23, 15)
    cx, cy = w // 2, 290
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.circle(img, (cx, cy), 95, (65, 40, 25), -1, cv2.LINE_AA)
    cv2.circle(img, (cx, cy), 95, (85, 65, 51), 2, cv2.LINE_AA)
    cv2.circle(img, (cx, cy), 102, (255, 229, 0), 1, cv2.LINE_AA)

    def centered(text, y, scale, color, thick):
        (tw, _), _ = cv2.getTextSize(text, font, scale, thick)
        cv2.putText(img, text, (cx - tw // 2, y), font, scale, color, thick, cv2.LINE_AA)

    centered("CAM", cy - 10, 1.0, (184, 163, 148), 2)
    centered("OFF", cy + 35, 1.0, (184, 163, 148), 2)
    centered("CAMERA STANDBY", 440, 1.15, (240, 232, 226), 2)
    centered("Arduino dang giam sat... Camera se bat khi phat hien tu the xau.", 490, 0.65, (139, 116, 100), 1)
    _, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return enc.tobytes()


# ── Arduino Serial ───────────────────────────────────────────────────────────
def find_arduino_port():
    """Ưu tiên ARDUINO_PORT trong .env → thiết bị CH340/CP210x/Arduino → COM3–6."""
    if not SERIAL_OK:
        return None
    forced = os.getenv("ARDUINO_PORT", "").strip()
    if forced:
        return forced
    ports = list(serial.tools.list_ports.comports())
    keywords = ("arduino", "ch340", "ch341", "cp210", "ftdi", "usb serial", "usb-serial")
    for p in ports:
        text = f"{p.description or ''} {p.manufacturer or ''}".lower()
        if any(k in text for k in keywords):
            return p.device
    for pref in ("COM3", "COM4", "COM5", "COM6"):
        if any(p.device.upper() == pref for p in ports):
            return pref
    return None


def parse_arduino_line(line: str):
    """
    Hai định dạng được hỗ trợ:
      "📌 STATUS | Điểm: XX% | YY.Ycm | IR: L_ | BZ: 0"   (firmware v14.1)
      "DATA|STATUS|dist|score|irL|irR"
    Trả về dict hoặc None.
    """
    if "Điểm:" in line:
        out = {"score": 100, "distance_cm": -1.0, "ir_left": 0, "ir_right": 0, "status": "UNKNOWN"}
        m = re.search(r"Điểm:\s*([\d.]+)%", line)
        if m:
            out["score"] = int(float(m.group(1)))
        m = re.search(r"([\d.]+)\s*cm", line)
        if m:
            out["distance_cm"] = float(m.group(1))
        m = re.search(r"IR:\s*([LR_]{1,2})", line)
        if m:
            out["ir_left"] = int("L" in m.group(1))
            out["ir_right"] = int("R" in m.group(1))
        m = re.search(r"📌\s*([A-Z_]+)", line)
        if m:
            out["status"] = m.group(1)
        return out
    parts = [p.strip() for p in line.split("|")]
    if len(parts) >= 6:
        try:
            return {"status": parts[1], "distance_cm": float(parts[2]), "score": int(float(parts[3])),
                    "ir_left": int(parts[4]), "ir_right": int(parts[5])}
        except ValueError:
            return None
    return None


class SerialLink:
    """
    Kết nối Arduino tự nối lại. on_data(dict) được gọi cho mỗi dòng dữ liệu hợp lệ,
    on_state(connected: bool, port) khi trạng thái kết nối đổi, initial_command() trả về lệnh
    gửi ngay sau khi kết nối (ví dụ MODE_AUTO).
    """

    def __init__(self, on_data, on_state=None, initial_command=None, baud: int = 9600):
        self.on_data = on_data
        self.on_state = on_state or (lambda c, p: None)
        self.initial_command = initial_command or (lambda: None)
        self.baud = baud
        self.handle = None

    def send(self, cmd: str):
        ser = self.handle
        if ser is not None and getattr(ser, "is_open", False):
            try:
                ser.write((cmd.strip() + "\n").encode("utf-8"))
                ser.flush()
                print(f"[Arduino] 📤 {cmd}")
            except Exception as e:
                print(f"[Arduino] ⚠️ Lỗi gửi lệnh '{cmd}': {e}")

    def run_forever(self):
        if not SERIAL_OK:
            print("[Arduino] pyserial không khả dụng — bỏ qua Serial.")
            return
        while True:
            port = find_arduino_port()
            if not port:
                time.sleep(3.0)
                continue
            ser = None
            try:
                print(f"[Arduino] Đang kết nối {port} @ {self.baud}...")
                ser = serial.Serial(port, self.baud, timeout=1.0)
                time.sleep(2.0)                     # Uno tự reset khi mở cổng
                ser.reset_input_buffer()
                self.handle = ser
                cmd = self.initial_command()
                if cmd:
                    self.send(cmd)
                self.on_state(True, port)
                print(f"[Arduino] ✅ Đã kết nối {port}")
                last_rx = time.time()
                while True:
                    raw = ser.readline()
                    if not raw:
                        if time.time() - last_rx > 10.0:
                            raise serial.SerialException("Không nhận được dữ liệu 10 giây")
                        continue
                    last_rx = time.time()
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if not line or line.startswith(("ARDUINO_READY", "ACK:", "PostureGuard")):
                        continue
                    parsed = parse_arduino_line(line)
                    if parsed is not None:
                        self.on_data(parsed, last_rx)
            except Exception as e:
                print(f"[Arduino] ❌ {e}")
            finally:
                self.handle = None
                try:
                    if ser is not None and ser.is_open:
                        ser.close()
                except Exception:
                    pass
                self.on_state(False, None)
            time.sleep(3.0)
