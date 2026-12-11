"""
Posture Guard Server v15 — chạy LOCAL trên PC Mini (webcam + YOLO + Arduino Serial + web)
──────────────────────────────────────────────────────────────────────────────────
CHẾ ĐỘ TỰ ĐỘNG (mặc định): Arduino giám sát 24/7 → báo sai ≥ 3s thì bật camera → AI xác
  nhận → nhắc (buzzer trước, giọng nói sau) → AI thấy tốt liên tục 3s thì tắt camera.
CHẾ ĐỘ THỦ CÔNG: bỏ qua Arduino, camera bật/tắt bằng tay, AI vẫn nhắc khi sai.

Điều khiển camera/cảnh báo nằm trọn trong camera_fsm.CameraFSM (một state machine);
thuật toán tư thế nằm trong posture_algorithms.py; giao diện nằm trong dashboard_html.py.
Muốn chạy 24/7 qua Internet: dùng cloud_server.py (Render) + edge_client.py (PC Mini).
"""

import asyncio
import os
import queue
import threading
import time
from datetime import datetime, timedelta

import cv2
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from config import Config
from pose_detector import PostureDetector
from camera_fsm import Action, CameraFSM
from hardware_mode import HARDWARE, MODES, SOFTWARE, HardwareMonitor
from posture_messages import WARNING_DEFAULTS
from dashboard_html import DASHBOARD_HTML
from api_common import create_common_router, sse_response
import hardware
import learning
import posture_memory
from notifications import start_notifier

try:
    import pyttsx3
    _TTS_OK = True
except ImportError:
    _TTS_OK = False
    print("[WARN] pyttsx3 chưa cài. Chạy: pip install pyttsx3")

app = FastAPI(title="Posture Guard", version="15.0.0")
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")),
          name="static")
detector = PostureDetector()

# ── Locks (chỉ giữ rất ngắn, KHÔNG làm I/O hay sleep trong lock) ─────────────
data_lock = threading.Lock()
frame_lock = threading.Lock()
sensor_lock = threading.Lock()

# ── Cài đặt người dùng (FSM và detector đọc trực tiếp dict này) ──────────────
user_settings = {
    "required_duration": float(Config.REQUIRED_BAD_POSTURE_DURATION_SECONDS),
    "cooldown_sec": float(Config.ALERT_COOLDOWN_SECONDS),
    "good_posture_duration": 3.0,
    "head_tilt": float(Config.HEAD_TILT_THRESHOLD_DEG),
    "hunch_angle": float(Config.HUNCHOVER_ANGLE_THRESHOLD_DEG),
    "slouch_drop": 0.25,
    "shoulder_tilt": 8.0,
    "trunk_lean": 10.0,
    "hip_tilt": 10.0,
    "elbow_max": 145.0,
    "elbow_min": 60.0,
    "too_close_ratio": float(Config.TOO_CLOSE_SHOULDER_RATIO),
    "too_close_factor": 1.30,
    "timer_duration": 45,
    **WARNING_DEFAULTS,          # cảnh báo theo điểm: ngưỡng, giữ bao lâu, động viên, nhắc lại
}
fsm = CameraFSM(settings=user_settings)
hw_monitor = HardwareMonitor(user_settings)
system_mode = None            # None (chưa chọn) | "hardware" | "software" — xem _set_mode()

stats = {
    "total_frames": 0,
    "total_bad_postures": 0,
    "total_alerts": 0,
    "last_status": "WAITING",
    "last_reason": "Đang khởi động...",
    "bad_duration_sec": 0.0,
    "voice_enabled": True,
    "timer_remaining": 0,
    "last_metrics": {
        "head_tilt_deg": 0.0, "neck_angle_deg": 0.0, "shoulder_tilt_deg": 0.0,
        "trunk_lean_deg": 0.0, "hip_tilt_deg": 0.0,
        "elbow_angle_l_deg": 0.0, "elbow_angle_r_deg": 0.0, "posture_score": 100,
        "head_tilt_signed_deg": 0.0, "shoulder_tilt_signed_deg": 0.0,
        "trunk_lean_signed_deg": 0.0, "hip_tilt_signed_deg": 0.0,
        "head_rise_ratio": 0.42,
    },
}
_METRIC_KEYS = list(stats["last_metrics"].keys())

sensor_data = {
    "connected": False, "port": None, "status": "DISCONNECTED", "distance_cm": -1,
    "score": 100, "ir_left": 0, "ir_right": 0, "last_update": 0.0,
}

# ── Hẹn giờ làm việc ─────────────────────────────────────────────────────────
timer_lock = threading.Lock()
timer_target_time = None   # datetime khi đang chạy, None khi tắt

# ── Lời nhắc ─────────────────────────────────────────────────────────────────
_ALERT_MESSAGES_VI = {
    "HEAD_TILT": "Bạn ơi, đầu đang nghiêng rồi, giữ đầu thẳng lại nhé.",
    "HUNCHED_BACK": "Bạn đang gù lưng đấy, ngồi thẳng lưng lên một chút nhé.",
    "SHOULDER_TILT": "Hai vai đang lệch, thả lỏng và cân lại hai vai nhé.",
    "TOO_CLOSE": "Bạn đang ngồi sát màn hình quá, lùi ra xa một chút nhé.",
    "LYING_ON_DESK": "Đừng gục xuống bàn nhé, ngồi dậy và vươn vai một chút.",
    "TRUNK_LEAN": "Người bạn đang nghiêng sang một bên, ngồi thẳng lại nhé.",
    "HIP_TILT": "Hông đang lệch, ngồi dồn đều hai bên mông nhé.",
    "ARM_OVEREXTEND": "Tay đang với xa quá, kéo bàn phím hoặc chuột lại gần hơn nhé.",
    "ARM_OVERBENT": "Tay đang gập quá nhiều, hạ bàn phím hoặc nâng ghế lên một chút nhé.",
    "DEFAULT": "Bạn đang ngồi sai tư thế, chỉnh lại dáng ngồi nhé.",
    "TIMER_END": "Hết giờ làm việc rồi, đứng dậy đi lại và nghỉ ngơi một chút nhé.",
}
_ALERT_MESSAGES_EN = {
    "HEAD_TILT": "Your head is tilted. Please keep it straight.",
    "HUNCHED_BACK": "You are slouching. Please sit up straight.",
    "SHOULDER_TILT": "Your shoulders are uneven. Please level them.",
    "TOO_CLOSE": "You are too close to the screen. Please move back.",
    "LYING_ON_DESK": "Please don't lie on the desk. Sit up and stretch.",
    "TRUNK_LEAN": "You are leaning to one side. Please sit straight.",
    "HIP_TILT": "Your hips are uneven. Please sit balanced.",
    "ARM_OVEREXTEND": "Your arm is reaching too far. Bring your keyboard closer.",
    "ARM_OVERBENT": "Your arm is bent too much. Lower the keyboard a little.",
    "DEFAULT": "Your posture is incorrect. Please adjust it.",
    "TIMER_END": "Work time is over. Please stand up and take a break.",
}


# ═════════════════════════════════════════════════════════════════════════════
#  GIỌNG NÓI CẢNH BÁO (pyttsx3) — thread riêng
# ═════════════════════════════════════════════════════════════════════════════
_voice_queue: queue.Queue = queue.Queue(maxsize=3)


def _voice_worker():
    if not _TTS_OK:
        return
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", 150)
        engine.setProperty("volume", 1.0)
        selected = None
        for v in engine.getProperty("voices"):
            vid, vname = (v.id or "").lower(), (v.name or "").lower()
            if "vi" in vid or "viet" in vname or "linh" in vname:
                selected = v
                break
        if selected:
            engine.setProperty("voice", selected.id)
            print(f"[TTS] Giọng đọc: {selected.name}")
        else:
            print("[TTS] Không có giọng tiếng Việt, dùng giọng mặc định")
        while True:
            text = _voice_queue.get()
            if text is None:
                break
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception as e:
                print(f"[TTS] Lỗi đọc: {e}")
    except Exception as e:
        print(f"[TTS] Không khởi động được pyttsx3: {e}")


def _speak(text: str):
    if not _TTS_OK:
        return
    try:
        _voice_queue.put_nowait(text)
    except queue.Full:
        pass


# ═════════════════════════════════════════════════════════════════════════════
#  THỰC THI ACTION TỪ FSM — luôn gọi NGOÀI mọi lock
# ═════════════════════════════════════════════════════════════════════════════
_alert_queue: queue.Queue = queue.Queue(maxsize=8)


def _alert_worker():
    """Ghi SQLite + chờ buzzer + đọc lời nhắc. Chạy thread riêng nên không chặn camera/API."""
    while True:
        kind, alert_types, reason, score, message = _alert_queue.get()
        try:
            if kind in ("alert", "warning"):
                try:
                    posture_memory.log_posture_errors(list(alert_types or ["DEFAULT"]), score,
                                                      advice=(message or {}).get("text") or reason)
                except Exception as e:
                    print(f"[Memory] ⚠️ Lỗi ghi log: {e}")
            if stats.get("voice_enabled", True) and _TTS_OK:
                time.sleep(0.35)  # để buzzer Arduino (D9) kêu trước, rồi mới nói
                key = "TIMER_END" if kind == "timer_alert" else (alert_types[0] if alert_types else "DEFAULT")
                if message and message.get("speech"):
                    _speak(message["speech"])                # câu có hướng trái/phải / câu động viên
                else:
                    _speak(_ALERT_MESSAGES_VI.get(key, _ALERT_MESSAGES_VI["DEFAULT"]))
                    _speak(_ALERT_MESSAGES_EN.get(key, _ALERT_MESSAGES_EN["DEFAULT"]))
        except Exception as e:
            print(f"[Alert] ⚠️ {e}")


def _execute(actions):
    """
    alert / timer_alert / warning: đếm + ghi lỗi + đọc; encourage: chỉ đọc.
    alert quiet (đợt đã được "warning" nhắc) → bỏ qua, mỗi đợt sai chỉ nhắc một lần.
    """
    for a in actions or []:
        if a.kind in ("alert", "timer_alert", "warning", "encourage") and not a.quiet:
            with data_lock:
                if a.kind != "encourage":
                    stats["total_alerts"] += 1
                score = int(stats["last_metrics"].get("posture_score", 100))
            print(f"🔔 Nhắc nhở ({a.kind}): {a.reason}")
            try:
                _alert_queue.put_nowait((a.kind, a.alerts, a.reason, score, a.message))
            except queue.Full:
                print("[Alert] ⚠️ Hàng đợi cảnh báo đầy, bỏ qua một lần nhắc")
        elif a.kind == "camera_off":
            _publish_frame(_STANDBY_BYTES)


# ═════════════════════════════════════════════════════════════════════════════
#  KHUNG HÌNH & MJPEG
# ═════════════════════════════════════════════════════════════════════════════
_STANDBY_BYTES = hardware.make_standby_jpeg()
latest_frame_bytes: bytes = _STANDBY_BYTES
global_frame_id = 0
_viewers = 0
_last_snapshot_request = 0.0


def _publish_frame(jpeg: bytes):
    global latest_frame_bytes, global_frame_id
    with frame_lock:
        latest_frame_bytes = jpeg
        global_frame_id += 1


def _has_viewers() -> bool:
    return _viewers > 0 or (time.time() - _last_snapshot_request) < 3.0


def _draw_overlay(img, manual: bool, sensor: dict, ai_score: int, label: str, color):
    """Chữ trên khung hình dùng ASCII không dấu (cv2.putText không vẽ được tiếng Việt/emoji)."""
    if manual:
        cv2.putText(img, "CHE DO THU CONG", (10, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    cv2.putText(img, f"KC: {sensor['distance_cm']}cm | CB: {sensor['status']} ({sensor['score']}%)",
                (10, 140), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 0), 2)
    cv2.putText(img, f"AI: {ai_score}%", (10, 168), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
    with timer_lock:
        target = timer_target_time
    if target:
        rem = max(0, int((target - datetime.now()).total_seconds()))
        cv2.putText(img, f"{rem // 3600:02d}:{rem % 3600 // 60:02d}:{rem % 60:02d}",
                    (img.shape[1] - 170, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 229, 0), 2)
    h = img.shape[0]
    cv2.rectangle(img, (10, h - 70), (430, h - 20), (0, 0, 0), -1)
    cv2.putText(img, f"KET LUAN: {label}", (20, h - 36), cv2.FONT_HERSHEY_SIMPLEX, 0.75, color, 2)


_LABEL_ASCII = {"TỐT": ("TOT", (0, 255, 0)), "CẦN ĐIỀU CHỈNH": ("CAN DIEU CHINH", (0, 255, 255)),
                "TƯ THẾ XẤU": ("TU THE XAU", (0, 0, 255))}


def webcam_loop():
    from posture_algorithms import score_label

    cap = None
    read_errors = 0
    reopen_failures = 0
    bad_since = None
    frame_interval = 1.0 / max(1.0, Config.CAPTURE_FPS)

    while True:
        if not fsm.camera_active:
            if cap is not None:
                cap.release()
                cap = None
                bad_since = None
                print("[Camera] 🔴 Đã tắt camera.")
                _publish_frame(_STANDBY_BYTES)
            time.sleep(0.05)
            continue

        if cap is None:
            cap = hardware.open_camera_with_retry()
            if cap is None:
                print("[Camera] ❌ Không mở được camera.")
                _execute(fsm.on_camera_failed())
                continue
            read_errors = 0

        t0 = time.time()
        ok, frame = cap.read()
        if not ok or frame is None or frame.size == 0:
            read_errors += 1
            if read_errors >= 15:
                print("[Camera] 🔄 Lỗi đọc khung liên tục, mở lại camera...")
                cap.release()
                cap = None
                reopen_failures += 1
                if reopen_failures >= 3:
                    reopen_failures = 0
                    _execute(fsm.on_camera_failed())
            time.sleep(0.05)
            continue
        read_errors = 0
        reopen_failures = 0

        try:
            is_bad, alert_types, reason, annotated, metrics = detector.analyze_image(frame, user_settings)
        except Exception as e:
            print(f"[Camera] ❌ Lỗi AI: {e}")
            annotated, is_bad, alert_types, reason = frame, False, [], "AI đang xử lý..."
            metrics = {"posture_score": 100, "person_detected": False}

        now = time.time()
        person = bool(metrics.get("person_detected", False))
        ai_score = int(metrics.get("posture_score", 100))
        if is_bad:
            bad_since = bad_since or now
        else:
            bad_since = None

        actions = fsm.on_frame(is_bad, person, alert_types, reason, now=now,
                               score=ai_score, metrics=metrics)   # + cảnh báo theo điểm

        with data_lock:
            stats["total_frames"] += 1
            if is_bad:
                stats["total_bad_postures"] += 1
            stats["last_status"] = "BAD_POSTURE" if is_bad else ("GOOD_POSTURE" if person else "NO_PERSON")
            stats["last_reason"] = str(reason)
            stats["bad_duration_sec"] = round(now - bad_since, 1) if bad_since else 0.0
            stats["last_metrics"] = {k: (int(ai_score) if k == "posture_score"
                                         else round(float(metrics.get(k, 0.0)), 3 if k == "head_rise_ratio" else 1))
                                     for k in _METRIC_KEYS}
        _execute(actions)

        if _has_viewers():
            with sensor_lock:
                sensor = dict(sensor_data)
            label, color = _LABEL_ASCII[score_label(ai_score, is_bad)]
            _draw_overlay(annotated, fsm.manual, sensor, ai_score, label, color)
            ok, enc = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), Config.JPEG_QUALITY])
            if ok:
                _publish_frame(enc.tobytes())

        spent = time.time() - t0
        if spent < frame_interval:
            time.sleep(frame_interval - spent)


# ═════════════════════════════════════════════════════════════════════════════
#  ARDUINO SERIAL
# ═════════════════════════════════════════════════════════════════════════════
parse_arduino_line = hardware.parse_arduino_line   # giữ tên cũ


def _on_sensor_data(parsed: dict, ts: float):
    if fsm.manual:
        return
    with sensor_lock:
        sensor_data.update(parsed, last_update=ts, connected=True)
    if system_mode != HARDWARE:
        _execute(fsm.on_sensor(parsed["score"], now=ts))
        return
    ev = hw_monitor.update(parsed.get("status"), parsed["score"], ts)      # chế độ 1: không đụng tới camera
    if ev:
        _execute([Action(ev["kind"], alerts=ev["types"], reason=ev["text"],
                         message={"code": "", "text": ev["text"], "speech": ev["text"]})])


def _on_sensor_state(connected: bool, port):
    with sensor_lock:
        if connected:
            sensor_data.update(connected=True, port=port, status="CONNECTED", last_update=time.time())
        else:
            sensor_data.update(connected=False, port=None, status="DISCONNECTED",
                               score=100, distance_cm=-1, last_update=0)


serial_link = hardware.SerialLink(_on_sensor_data, _on_sensor_state,
                                  initial_command=lambda: "MODE_MANUAL" if fsm.manual else "MODE_AUTO")
_send_arduino_command = serial_link.send
arduino_serial_loop = serial_link.run_forever


# ═════════════════════════════════════════════════════════════════════════════
#  HẸN GIỜ
# ═════════════════════════════════════════════════════════════════════════════
def _start_timer(total_minutes: int) -> datetime:
    global timer_target_time
    total_minutes = max(1, min(1440, int(total_minutes)))
    with timer_lock:
        timer_target_time = datetime.now() + timedelta(minutes=total_minutes)
        target = timer_target_time
    with data_lock:
        stats["timer_remaining"] = total_minutes * 60
    print(f"[Timer] ⏰ Bắt đầu đếm {total_minutes} phút")
    return target


def _stop_timer():
    global timer_target_time
    with timer_lock:
        timer_target_time = None
    with data_lock:
        stats["timer_remaining"] = 0


def timer_check_loop():
    global timer_target_time
    while True:
        expired = False
        with timer_lock:
            target = timer_target_time
            if target is not None and datetime.now() >= target:
                timer_target_time = None
                expired = True
        remaining = max(0, int((target - datetime.now()).total_seconds())) if target and not expired else 0
        with data_lock:
            stats["timer_remaining"] = remaining
        if expired:
            print("[Timer] ⏰ Hết giờ làm việc → kiểm tra còn người không")
            _execute([Action("timer_alert", reason="Hết giờ làm việc")] if system_mode == HARDWARE
                     else fsm.on_timer_expired())
        time.sleep(1.0)


# ═════════════════════════════════════════════════════════════════════════════
#  TRẠNG THÁI DÙNG CHUNG
# ═════════════════════════════════════════════════════════════════════════════
def _stats_snapshot() -> dict:
    with timer_lock:
        timer_on = timer_target_time is not None
    fs = fsm.snapshot()
    with data_lock:
        cooldown = float(user_settings.get("cooldown_sec", 10.0))
        s = {
            "total_frames": int(stats["total_frames"]),
            "total_bad_postures": int(stats["total_bad_postures"]),
            "total_alerts": int(stats["total_alerts"]),
            "last_status": str(stats["last_status"]) if fs["camera_active"] else "WAITING",
            "last_reason": str(stats["last_reason"]),
            "bad_duration_sec": float(stats["bad_duration_sec"]) if fs["camera_active"] else 0.0,
            "camera_active": fs["camera_active"],
            "manual_mode": fs["manual"],
            "system_mode": system_mode,
            "hardware": hw_monitor.snapshot(),
            "timer_active": timer_on,
            "timer_remaining": int(stats.get("timer_remaining", 0)),
            "last_metrics": dict(stats["last_metrics"]),
            "settings": dict(user_settings),
            "voice_enabled": bool(stats.get("voice_enabled", True)),
            "cooldown_remaining": float(round(max(0.0, cooldown - (time.time() - fsm.last_alert_time)), 0)),
            "camera_state": fs,
            "calibration": detector.calibration_status(),
            "edge_online": True,
        }
    s.update(fsm.warnings.snapshot())       # khoá mới: alert_text, alert_code, warning_active
    with sensor_lock:
        s["sensor"] = {
            "connected": bool(sensor_data["connected"]),
            "port": sensor_data["port"],
            "status": str(sensor_data["status"]),
            "distance_cm": int(sensor_data["distance_cm"]),
            "score": int(sensor_data["score"]),
            "ir_left": int(sensor_data["ir_left"]),
            "ir_right": int(sensor_data["ir_right"]),
            "stale": (time.time() - sensor_data["last_update"]) > 10.0 if sensor_data["last_update"] > 0 else True,
        }
    return s


def _chat_context() -> dict:
    fs = fsm.snapshot()
    with data_lock:
        return {
            "posture_score": stats["last_metrics"].get("posture_score", 100),
            "status": stats["last_status"],
            "reason": stats["last_reason"],
            "camera_active": fs["camera_active"],
            "manual_mode": fs["manual"],
            "system_mode": system_mode,
        }


def _set_manual(on: bool):
    fsm.set_manual(on)
    _send_arduino_command("MODE_MANUAL" if on else "MODE_AUTO")


def _set_mode(mode: str):
    """Chế độ 1 (phần cứng): tắt camera, cảm biến tự nhắc. Chế độ 2 (phần mềm): camera do người dùng bật."""
    global system_mode
    if system_mode == mode:
        return
    system_mode = mode
    hw_monitor.reset()
    if mode == HARDWARE:
        _execute(fsm.camera_off_request())
        _publish_frame(_STANDBY_BYTES)
    _set_manual(mode == SOFTWARE)


def _apply_voice_action(action: str, data: dict):
    if action == "camera_on":
        _set_mode(SOFTWARE)
        _execute(fsm.camera_on_request())
    elif action == "camera_off":
        _execute(fsm.camera_off_request())
    elif action == "set_manual":
        _set_mode(SOFTWARE)
    elif action == "set_auto":
        _set_mode(HARDWARE)
    elif action == "reset_arduino":
        _send_arduino_command("RESET")
    elif action == "start_timer":
        _start_timer(int(data.get("minutes", 30)))
    elif action == "stop_timer":
        _stop_timer()


app.include_router(create_common_router(lambda req: _chat_context(),
                                        lambda req, action, data: _apply_voice_action(action, data)))


# ═════════════════════════════════════════════════════════════════════════════
#  STARTUP
# ═════════════════════════════════════════════════════════════════════════════
@app.on_event("startup")
def startup_event():
    posture_memory.init_db()
    learning.init_db()
    start_notifier()
    for target, name in ((webcam_loop, "webcam"), (arduino_serial_loop, "arduino"),
                         (_voice_worker, "tts"), (_alert_worker, "alert"), (timer_check_loop, "timer")):
        threading.Thread(target=target, daemon=True, name=name).start()
    print(f"[TTS] Giọng nói cảnh báo: {'✅ sẵn sàng' if _TTS_OK else '❌ chưa cài pyttsx3'}")


# ═════════════════════════════════════════════════════════════════════════════
#  VIDEO
# ═════════════════════════════════════════════════════════════════════════════
async def _mjpeg(request: Request):
    global _viewers
    _viewers += 1
    last_fid = -1
    min_gap = 1.0 / max(1.0, Config.STREAM_FPS)
    try:
        while not await request.is_disconnected():
            with frame_lock:
                frame, fid = latest_frame_bytes, global_frame_id
            if fid != last_fid:
                last_fid = fid
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
            await asyncio.sleep(min_gap)
    finally:
        _viewers -= 1


@app.get("/video_feed")
async def video_feed(request: Request):
    return StreamingResponse(
        _mjpeg(request), media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
                 "Pragma": "no-cache", "Expires": "0", "Access-Control-Allow-Origin": "*"})


@app.get("/api/current_frame")
def get_current_frame(since: int | None = None):
    """
    Ảnh JPEG đơn lẻ (dự phòng cho trình duyệt không hiển thị được MJPEG).
    ?since=<id khung trước>: khung chưa đổi → 204, không gửi lại ảnh (tránh tải lại & chớp khung).
    """
    global _last_snapshot_request
    _last_snapshot_request = time.time()
    with frame_lock:
        frame, fid = latest_frame_bytes, global_frame_id
    headers = {"Cache-Control": "no-store", "X-Frame-Id": str(fid)}
    if since is not None and since == fid:
        return Response(status_code=204, headers=headers)
    return Response(content=frame, media_type="image/jpeg", headers=headers)


# ═════════════════════════════════════════════════════════════════════════════
#  API
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/api/health")
def health():
    s = _stats_snapshot()
    return {"status": "ok", "edge_online": True, "sensor_online": not s["sensor"]["stale"],
            "camera_state": s["camera_state"]["state"], "time": datetime.now().isoformat(timespec="seconds")}


@app.get("/api/events")
async def events(request: Request):
    return sse_response(request, _stats_snapshot)


@app.get("/api/stats")
def get_stats():
    return _stats_snapshot()


@app.post("/api/settings")
async def update_settings(req: Request):
    data = await req.json()
    with data_lock:
        for k, v in data.items():
            if k == "voice_enabled":
                stats["voice_enabled"] = bool(v)
            elif k in user_settings:
                try:
                    user_settings[k] = float(v)
                except (TypeError, ValueError):
                    pass
        snapshot = dict(user_settings)
    detector.update_thresholds(snapshot)
    return {"success": True, "settings": snapshot}


@app.get("/api/settings")
def get_settings():
    with data_lock:
        return {"settings": dict(user_settings), "voice_enabled": stats.get("voice_enabled", True)}


@app.post("/api/voice/toggle")
def toggle_voice():
    with data_lock:
        stats["voice_enabled"] = not stats.get("voice_enabled", True)
        return {"voice_enabled": stats["voice_enabled"]}


@app.post("/api/calibrate")
def calibrate():
    """Hiệu chuẩn lại: ngồi đúng tư thế 3 giây sau khi gọi."""
    detector.recalibrate()
    return {"success": True, "message": "Hãy ngồi đúng tư thế trong 3 giây để hiệu chuẩn lại."}


@app.post("/api/camera/on")
def camera_on():
    _set_mode(SOFTWARE)
    _execute(fsm.camera_on_request())
    return {"success": True, "camera_active": True, "manual_mode": True}


@app.post("/api/camera/off")
def camera_off():
    _execute(fsm.camera_off_request())
    _publish_frame(_STANDBY_BYTES)
    return {"success": True, "camera_active": False, "manual_mode": fsm.manual}


@app.post("/api/mode")
async def set_mode(req: Request):
    try:
        mode = (await req.json()).get("mode")
    except Exception:
        mode = None
    if mode not in MODES:
        raise HTTPException(400, "Chế độ phải là hardware hoặc software")
    _set_mode(mode)
    return {"success": True, "mode": system_mode, "camera_active": fsm.camera_active}


@app.post("/api/camera/manual/toggle")
def toggle_manual():
    _set_mode(HARDWARE if system_mode == SOFTWARE else SOFTWARE)
    return {"manual_mode": fsm.manual, "camera_active": fsm.camera_active}


@app.post("/api/timer/start")
async def start_timer(req: Request):
    try:
        data = await req.json()
        total = int(data.get("hours", 0)) * 60 + int(data.get("minutes", 45))
    except Exception:
        total = 45
    target = _start_timer(total)
    return {"success": True, "minutes": max(1, min(1440, total)), "end_time": target.isoformat()}


@app.post("/api/timer/stop")
def stop_timer():
    _stop_timer()
    return {"success": True}


@app.post("/api/timer/reset")
def reset_timer():
    _stop_timer()
    return {"success": True}


@app.post("/api/arduino/reset")
def reset_arduino():
    _send_arduino_command("RESET")
    return {"success": True, "message": "Đã gửi lệnh đặt lại cảm biến"}


@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    return HTMLResponse(content=DASHBOARD_HTML)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app_hybrid:app", host=Config.HOST, port=Config.PORT, reload=False)
