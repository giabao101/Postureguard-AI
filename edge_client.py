"""
edge_client.py — Chạy trên PC Mini: webcam + YOLO + (tuỳ chọn) Arduino Uno qua USB → đẩy lên cloud
═══════════════════════════════════════════════════════════════════════════
Chỉ GỬI RA Internet (không mở cổng, không cần ngrok):
  • POST {CLOUD_URL}/api/edge/state  ~2 lần/giây: trạng thái + cảnh báo mới
    ← nhận về: số người xem, lệnh từ web (bật cam, hẹn giờ...), dữ liệu cảm biến ESP32
  • POST {CLOUD_URL}/api/edge/frame  ảnh JPEG — CHỈ khi có người đang xem (tiết kiệm băng thông)

Cảm biến: có Uno cắm USB thì đọc Serial; không thì dùng dữ liệu ESP32 mà cloud chuyển xuống.
Mất mạng: tiếp tục giám sát + nhắc bằng loa PC Mini, tự kết nối lại với backoff tới 30s.

PC Mini GIỮ WEBCAM: báo cloud device.camera_host = true → điện thoại / máy khác chỉ XEM webcam này,
không mở camera riêng. Chạy nền bằng pythonw (tools/edge_autostart.ps1): đóng web/app trên PC Mini
không làm mất dữ liệu; log ghi ra edge.log. Chỉ một bản chạy cùng lúc (khoá cổng 127.0.0.1:EDGE_LOCK_PORT).

Cấu hình .env: CLOUD_URL, DEVICE_TOKEN, CAMERA_INDEX, EDGE_FPS, JPEG_QUALITY, STREAM_WIDTH, ARDUINO_PORT,
EDGE_CAMERA_HOST (mặc định 1)
"""

import hashlib
import os
import queue
import re
import socket
import sys
import threading
import time

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "edge.log")
if sys.stdout is None or sys.stderr is None:       # pythonw (chạy nền, không cửa sổ) → log ra file
    try:
        if os.path.getsize(LOG_PATH) > 5_000_000:  # giữ log gọn: quá 5 MB thì ghi lại từ đầu
            os.remove(LOG_PATH)
    except OSError:
        pass
    _log = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

from config import Config  # noqa: E402  (import đầu tiên: ép stdout UTF-8 + nạp .env)

import cv2
import requests

import hardware  # noqa: E402
from camera_fsm import CameraFSM  # noqa: E402
from pose_detector import PostureDetector  # noqa: E402
from posture_messages import WARNING_DEFAULTS  # noqa: E402

CLOUD_URL = os.getenv("CLOUD_URL", "").rstrip("/")
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
HOSTNAME = socket.gethostname()
DEVICE_ID = re.sub(r"[^a-z0-9._-]", "", (os.getenv("DEVICE_ID") or HOSTNAME).strip().lower().replace(" ", "-"))[:40] or "default"
DEVICE_PIN = os.getenv("DEVICE_PIN", "").strip()


def pin_hash(device_id: str, pin: str) -> str:
    """PHẢI giống hệt hàm cùng tên trong cloud_server.py — cloud chỉ nhận bản băm, không nhận PIN gốc."""
    return hashlib.sha256(f"postureguard:{device_id}:{pin}".encode()).hexdigest()


def lan_ip() -> str:
    """IP của PC Mini trong mạng nhà (không gửi gói tin nào, chỉ hỏi hệ điều hành chọn card mạng)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return ""


def env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    return default if not raw else raw not in ("0", "false", "no", "off", "khong")


CAMERA_HOST = env_flag("EDGE_CAMERA_HOST", True)
DEVICE_INFO = {"hostname": HOSTNAME, "lan_ip": lan_ip(),
               "pin_hash": pin_hash(DEVICE_ID, DEVICE_PIN) if len(DEVICE_PIN) >= 4 else None,
               "camera_host": CAMERA_HOST}
EDGE_FPS = float(os.getenv("EDGE_FPS", "8"))
JPEG_QUALITY = int(os.getenv("JPEG_QUALITY", "60"))
STREAM_WIDTH = int(os.getenv("STREAM_WIDTH", "480"))   # ảnh gửi cho người xem: ~480 px ≈ 20–35 KB → ít trễ
LOCK_PORT = int(os.getenv("EDGE_LOCK_PORT", "47321"))
STATE_INTERVAL = 0.5

try:
    import pyttsx3
    _TTS_OK = True
except ImportError:
    _TTS_OK = False

ALERT_VI = {
    "HEAD_TILT": "Bạn ơi, đầu đang nghiêng rồi, giữ đầu thẳng lại nhé.",
    "HUNCHED_BACK": "Bạn đang gù lưng đấy, ngồi thẳng lưng lên một chút nhé.",
    "SHOULDER_TILT": "Hai vai đang lệch, thả lỏng và cân lại hai vai nhé.",
    "TOO_CLOSE": "Bạn đang ngồi sát màn hình quá, lùi ra xa một chút nhé.",
    "LYING_ON_DESK": "Đừng gục xuống bàn nhé, ngồi dậy và vươn vai một chút.",
    "TRUNK_LEAN": "Người bạn đang nghiêng sang một bên, ngồi thẳng lại nhé.",
    "HIP_TILT": "Hông đang lệch, ngồi dồn đều hai bên nhé.",
    "ARM_OVEREXTEND": "Tay đang với xa quá, kéo bàn phím lại gần hơn nhé.",
    "ARM_OVERBENT": "Tay đang gập quá nhiều, hạ bàn phím xuống một chút nhé.",
    "DEFAULT": "Bạn đang ngồi sai tư thế, chỉnh lại dáng ngồi nhé.",
    "TIMER_END": "Hết giờ làm việc rồi, đứng dậy nghỉ ngơi một chút nhé.",
}

settings = {
    "required_duration": float(Config.REQUIRED_BAD_POSTURE_DURATION_SECONDS),
    "cooldown_sec": float(Config.ALERT_COOLDOWN_SECONDS),
    "good_posture_duration": 3.0,
    "head_tilt": float(Config.HEAD_TILT_THRESHOLD_DEG),
    "hunch_angle": float(Config.HUNCHOVER_ANGLE_THRESHOLD_DEG),
    "slouch_drop": 0.25, "shoulder_tilt": 8.0, "trunk_lean": 10.0, "hip_tilt": 10.0,
    "elbow_max": 145.0, "elbow_min": 60.0,
    "too_close_ratio": float(Config.TOO_CLOSE_SHOULDER_RATIO), "too_close_factor": 1.30,
    **WARNING_DEFAULTS,
}
fsm = CameraFSM(settings=settings)
detector = PostureDetector()

lock = threading.Lock()
state = {
    "total_frames": 0, "total_bad_postures": 0, "total_alerts": 0,
    "last_status": "WAITING", "last_reason": "Đang khởi động...", "bad_duration_sec": 0.0,
    "last_metrics": {"posture_score": 100}, "voice_enabled": True,
}
sensor = {"connected": False, "port": None, "status": "DISCONNECTED", "distance_cm": -1, "score": 100,
          "ir_left": 0, "ir_right": 0, "last_update": 0.0}
pending_alerts: list = []
viewers = {"n": 0}
frame_slot: "queue.Queue[bytes]" = queue.Queue(maxsize=1)
voice_q: "queue.Queue[str]" = queue.Queue(maxsize=3)
http = requests.Session()
http.headers.update({"X-Device-Token": DEVICE_TOKEN, "X-Device-Id": DEVICE_ID,
                     "User-Agent": "PostureGuard-Edge/15.1"})


# ── Giọng nói tại chỗ ────────────────────────────────────────────────────────
def voice_worker():
    if not _TTS_OK:
        return
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", 150)
        for v in engine.getProperty("voices"):
            if "vi" in (v.id or "").lower() or "viet" in (v.name or "").lower():
                engine.setProperty("voice", v.id)
                break
        while True:
            engine.say(voice_q.get())
            engine.runAndWait()
    except Exception as e:
        print(f"[TTS] Không dùng được pyttsx3: {e}")


def execute(actions):
    """
    alert / timer_alert / warning: đếm (cloud thấy tổng tăng → ESP32 bíp), ghi lỗi, đọc câu có hướng.
    encourage: chỉ đọc. alert quiet: đợt đã được "warning" nhắc → không đếm / đọc lại.
    """
    for a in actions or []:
        if a.kind not in ("alert", "timer_alert", "warning", "encourage") or a.quiet:
            continue
        msg = a.message or {}
        with lock:
            if a.kind != "encourage":
                state["total_alerts"] += 1
            score = int(state["last_metrics"].get("posture_score", 100))
            # Gửi lên cloud MỌI lần nhắc (kể cả hết giờ / động viên) kèm câu đọc → điện thoại đang xem đọc cùng lúc
            pending_alerts.append({"kind": a.kind, "types": list(a.alerts or []), "reason": a.reason,
                                   "score": score, "ts": time.time(), "code": msg.get("code", ""),
                                   "text": msg.get("text", ""), "speech": msg.get("speech", "")})
            voice_on = state["voice_enabled"]
        print(f"🔔 {a.kind}: {a.reason}")
        if voice_on and _TTS_OK:
            key = "TIMER_END" if a.kind == "timer_alert" else (a.alerts[0] if a.alerts else "DEFAULT")
            text = (a.message or {}).get("speech") or ALERT_VI.get(key, ALERT_VI["DEFAULT"])
            try:
                voice_q.put_nowait(text)
            except queue.Full:
                pass


# ── Cảm biến ─────────────────────────────────────────────────────────────────
hardware_only = False        # chế độ 1 (phần cứng): cảm biến không được mở camera


def on_serial(parsed, ts):
    if fsm.manual:
        return
    with lock:
        sensor.update(parsed, last_update=ts, connected=True, port="USB")
    if not hardware_only:
        execute(fsm.on_sensor(parsed["score"], now=ts))


def on_serial_state(connected, port):
    with lock:
        sensor.update(connected=connected, port="USB" if connected else None,
                      status="CONNECTED" if connected else "DISCONNECTED")


serial_link = hardware.SerialLink(on_serial, on_serial_state,
                                  initial_command=lambda: "MODE_MANUAL" if fsm.manual else "MODE_AUTO")


# ── Camera + AI ──────────────────────────────────────────────────────────────
def camera_loop():
    cap, errors, bad_since = None, 0, None
    interval = 1.0 / max(1.0, EDGE_FPS)
    while True:
        if not fsm.camera_active:
            if cap is not None:
                cap.release()
                cap = None
                bad_since = None
                print("[Camera] 🔴 Đã tắt camera.")
            time.sleep(0.05)
            continue
        if cap is None:
            cap = hardware.open_camera_with_retry()
            if cap is None:
                execute(fsm.on_camera_failed())
                continue
        t0 = time.time()
        ok, img = cap.read()
        if not ok or img is None or img.size == 0:
            errors += 1
            if errors >= 15:
                cap.release()
                cap, errors = None, 0
            time.sleep(0.05)
            continue
        errors = 0
        try:
            is_bad, alerts, reason, annotated, metrics = detector.analyze_image(img, settings)
        except Exception as e:
            print(f"[AI] ❌ {e}")
            continue
        now = time.time()
        bad_since = (bad_since or now) if is_bad else None
        person = bool(metrics.get("person_detected"))
        acts = fsm.on_frame(is_bad, person, alerts, reason, now=now,
                            score=metrics.get("posture_score"), metrics=metrics)   # + cảnh báo theo điểm
        with lock:
            state["total_frames"] += 1
            state["total_bad_postures"] += int(is_bad)
            state["last_status"] = "BAD_POSTURE" if is_bad else ("GOOD_POSTURE" if person else "NO_PERSON")
            state["last_reason"] = reason
            state["bad_duration_sec"] = round(now - bad_since, 1) if bad_since else 0.0
            state["last_metrics"] = {k: (round(float(v), 3) if isinstance(v, float) else v)
                                     for k, v in metrics.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
            want_frame = viewers["n"] > 0
        execute(acts)
        if want_frame:
            ok, enc = cv2.imencode(".jpg", shrink(annotated), [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
            if ok:
                try:
                    frame_slot.get_nowait()          # bỏ khung cũ chưa gửi → luôn gửi khung mới nhất
                except queue.Empty:
                    pass
                frame_slot.put_nowait(enc.tobytes())
        spent = time.time() - t0
        if spent < interval:
            time.sleep(interval - spent)


def shrink(img, width: int = None):
    """Thu nhỏ ảnh gửi lên web (giữ tỉ lệ). Ảnh đã nhỏ hơn thì để nguyên."""
    width = width or STREAM_WIDTH
    h, w = img.shape[:2]
    if width <= 0 or w <= width:
        return img
    return cv2.resize(img, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)


def frame_sender():
    while True:
        jpeg = frame_slot.get()
        try:
            r = http.post(f"{CLOUD_URL}/api/edge/frame", data=jpeg,
                          headers={"Content-Type": "image/jpeg"}, timeout=5)
            if r.ok:
                viewers["n"] = int(r.json().get("viewers", 0))
        except requests.RequestException:
            time.sleep(1.0)


# ── Lệnh từ web ──────────────────────────────────────────────────────────────
def apply_command(c: dict):
    cmd = c.get("cmd")
    global hardware_only
    print(f"[Cloud] ⬇️  Lệnh: {cmd}")
    if cmd in ("camera_on", "set_manual", "set_auto"):
        hardware_only = False
    if cmd == "camera_on":
        execute(fsm.camera_on_request())
        serial_link.send("MODE_MANUAL")
    elif cmd == "camera_off":
        execute(fsm.camera_off_request())
    elif cmd == "set_manual":
        fsm.set_manual(True)
        serial_link.send("MODE_MANUAL")
    elif cmd == "set_hardware":
        hardware_only = True
        execute(fsm.camera_off_request())
        fsm.set_manual(False)
        serial_link.send("MODE_AUTO")
    elif cmd == "set_auto":
        fsm.set_manual(False)
        serial_link.send("MODE_AUTO")
    elif cmd == "timer_expired":
        execute(fsm.on_timer_expired())
    elif cmd == "settings":
        for k, v in (c.get("settings") or {}).items():
            if k in settings:
                settings[k] = float(v)
        detector.update_thresholds(settings)
    elif cmd == "voice":
        with lock:
            state["voice_enabled"] = bool(c.get("enabled", True))
    elif cmd == "calibrate":
        detector.recalibrate()
    elif cmd == "reset_arduino":
        serial_link.send("RESET")


def snapshot() -> dict:
    fs = fsm.snapshot()
    with lock:
        s = dict(state)
        s["last_metrics"] = dict(state["last_metrics"])
        sens = dict(sensor)
    s.update(camera_active=fs["camera_active"], hardware_only=hardware_only, manual_mode=fs["manual"], camera_state=fs,
             settings=dict(settings), calibration=detector.calibration_status(),
             cooldown_remaining=round(max(0.0, settings["cooldown_sec"] - (time.time() - fsm.last_alert_time)), 0))
    s.update(fsm.warnings.snapshot())                  # khoá mới: alert_text, alert_code, warning_active
    if not s["camera_active"]:
        s["last_status"] = "WAITING"
        s["bad_duration_sec"] = 0.0
    sens["stale"] = (time.time() - sens.pop("last_update", 0)) > 10
    s["sensor"] = sens
    return s


def sync_loop():
    backoff, online, last_sensor_ts = 1.0, None, 0.0
    while True:
        with lock:
            alerts = list(pending_alerts)
        try:
            if online is not True:
                DEVICE_INFO["lan_ip"] = lan_ip() or DEVICE_INFO["lan_ip"]   # đổi mạng/Wi-Fi → cập nhật IP
            r = http.post(f"{CLOUD_URL}/api/edge/state",
                          json={"stats": snapshot(), "alerts": alerts, "device": DEVICE_INFO}, timeout=6)
            if r.status_code == 401:
                print("[Cloud] ❌ SAI DEVICE_TOKEN — kiểm tra .env cho khớp với Render")
                time.sleep(15)
                continue
            r.raise_for_status()
            data = r.json()
            with lock:
                del pending_alerts[:len(alerts)]
            viewers["n"] = int(data.get("viewers", 0))
            for c in data.get("commands") or []:
                apply_command(c)
            sd, ts = data.get("sensor"), data.get("sensor_ts")
            if sd and ts and ts != last_sensor_ts and serial_link.handle is None:
                last_sensor_ts = ts
                with lock:
                    sensor.update(sd, connected=True, port="ESP32-WiFi", last_update=time.time())
                if not fsm.manual and not hardware_only:
                    execute(fsm.on_sensor(float(sd.get("score", 100))))
            if online is not True:
                print(f"[Cloud] ✅ Đã kết nối {CLOUD_URL}")
            online, backoff = True, 1.0
            time.sleep(STATE_INTERVAL)
        except (requests.RequestException, ValueError) as e:
            if online is not False:
                print(f"[Cloud] ⚠️ Mất kết nối ({type(e).__name__}) — vẫn giám sát tại chỗ, thử lại sau {backoff:.0f}s")
            online = False
            time.sleep(backoff)
            backoff = min(30.0, backoff * 2)


def single_instance():
    """Giữ cổng 127.0.0.1:LOCK_PORT suốt lúc chạy. Bản thứ hai (vd. vừa tự chạy nền vừa bấm run_edge.bat)
    không giành được cổng → thoát, tránh hai bản tranh nhau webcam."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        s.close()
        raise SystemExit(f"Edge client đã chạy rồi (cổng {LOCK_PORT} đang bận) — không mở thêm bản thứ hai.")
    return s


def main():
    _lock = single_instance()  # noqa: F841  (giữ biến để cổng không bị đóng)
    print("═" * 60)
    print("🖥️  PostureGuard EDGE CLIENT (PC Mini)")
    print(f"☁️  Cloud     : {CLOUD_URL or '(chưa đặt CLOUD_URL!)'}")
    print(f"🔐 Token     : {'đã đặt ✅' if DEVICE_TOKEN else 'CHƯA ĐẶT ❌'}")
    print(f"🖥️  Mã máy    : {DEVICE_ID}   (IP mạng nhà: {DEVICE_INFO['lan_ip'] or 'không rõ'})")
    print(f"🔑 PIN web   : {'đã đặt ✅' if DEVICE_INFO['pin_hash'] else 'CHƯA ĐẶT ❌ — thêm DEVICE_PIN (≥ 4 ký tự) vào .env'}")
    print("   → Mở link web, đăng nhập bằng 'Mã máy' (hoặc IP ở trên) + PIN để điều khiển máy này.")
    print(f"🎥 Camera    : index {os.getenv('CAMERA_INDEX', '0')} @ {EDGE_FPS:g} FPS, "
          f"gửi web {STREAM_WIDTH}px JPEG {JPEG_QUALITY}")
    print(f"📱 Điện thoại: {'chỉ xem webcam PC Mini ✅' if CAMERA_HOST else 'được dùng camera riêng (EDGE_CAMERA_HOST=0)'}")
    print("═" * 60)
    if not CLOUD_URL or not DEVICE_TOKEN:
        raise SystemExit("Thiếu CLOUD_URL hoặc DEVICE_TOKEN trong .env")
    for target, name in ((voice_worker, "tts"), (serial_link.run_forever, "serial"),
                         (camera_loop, "camera"), (frame_sender, "frames")):
        threading.Thread(target=target, daemon=True, name=name).start()
    sync_loop()


if __name__ == "__main__":
    main()
