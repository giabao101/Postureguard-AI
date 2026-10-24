"""
cloud_server.py — PostureGuard chạy 24/7 trên Render (web + chat + trạng thái + video)
═══════════════════════════════════════════════════════════════════════════
KHÔNG import cv2 / ultralytics / torch / pyserial → build nhẹ, chạy được gói Free.

Thiết bị chỉ GỬI RA (không cần mở cổng router):
  • PC Mini (edge_client.py) → POST /api/edge/state (trạng thái + cảnh báo, ~2 lần/giây)
                              → POST /api/edge/frame (ảnh JPEG, CHỈ khi có người đang xem)
    Phản hồi chứa: số người xem, lệnh chờ (bật cam, hẹn giờ...), dữ liệu cảm biến ESP32.
  • ESP32 → POST /api/sensor (mỗi giây). Phản hồi: chế độ auto/manual, có cần bíp không.
  Cả hai phải gửi header  X-Device-Token: <DEVICE_TOKEN>.

Mất PC Mini → web vẫn chạy, chat vẫn chạy, video hiện "CAMERA STANDBY" (không báo lỗi đỏ).
Lưu ý gói Free: ổ đĩa không bền → posture_memory.db mất khi Render khởi động lại.
"""

import asyncio
import hmac
import os
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

for _stream in (sys.stdout, sys.stderr):   # Windows chuyển hướng log → cp1258 không in được emoji
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

import posture_memory
from api_common import create_common_router, sse_response
from dashboard_html import DASHBOARD_HTML

BASE = os.path.dirname(os.path.abspath(__file__))
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
EDGE_TIMEOUT = 8.0      # không nghe PC Mini bao lâu thì coi là offline
SENSOR_TIMEOUT = 10.0
FRAME_TIMEOUT = 3.0
STREAM_FPS = float(os.getenv("STREAM_FPS", "10"))

app = FastAPI(title="PostureGuard Cloud", version="15.0.0")
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")

with open(os.path.join(BASE, "static", "standby.jpg"), "rb") as f:
    STANDBY_JPEG = f.read()

lock = threading.Lock()
edge = {"stats": None, "last_seen": 0.0}
sensor = {"data": None, "last_seen": 0.0, "source": None}
frame = {"jpeg": STANDBY_JPEG, "ts": 0.0, "id": 0}
viewers = {"mjpeg": 0, "snapshot_at": 0.0}
commands: deque = deque(maxlen=50)
esp32 = {"buzz_pending": False, "last_alerts": None, "reset_pending": False}
voice_enabled = {"on": True}
timer = {"target": None}
settings_cache: dict = {}

DEFAULT_STATS = {
    "total_frames": 0, "total_bad_postures": 0, "total_alerts": 0,
    "last_status": "WAITING", "last_reason": "PC Mini đang tắt — camera chờ",
    "bad_duration_sec": 0.0, "camera_active": False, "manual_mode": False,
    "last_metrics": {"posture_score": 100, "head_tilt_deg": 0.0, "neck_angle_deg": 0.0,
                     "shoulder_tilt_deg": 0.0, "trunk_lean_deg": 0.0, "hip_tilt_deg": 0.0,
                     "elbow_angle_l_deg": 0.0, "elbow_angle_r_deg": 0.0},
    "settings": {}, "cooldown_remaining": 0.0,
    "camera_state": {"state": "IDLE", "since": 0, "reason": "PC Mini đang tắt", "manual": False,
                     "camera_active": False},
    "calibration": {"calibrated": False},
}


# ── Bảo mật thiết bị ─────────────────────────────────────────────────────────
def _check_token(req: Request):
    if not DEVICE_TOKEN:
        raise HTTPException(503, "Server chưa cấu hình DEVICE_TOKEN")
    got = req.headers.get("x-device-token", "")
    if not hmac.compare_digest(got.encode(), DEVICE_TOKEN.encode()):
        raise HTTPException(401, "Sai DEVICE_TOKEN")


def _queue(cmd: str, **data):
    with lock:
        commands.append({"cmd": cmd, **data, "ts": time.time()})


def _edge_online(now=None) -> bool:
    return (now or time.time()) - edge["last_seen"] < EDGE_TIMEOUT


def _viewer_count() -> int:
    return viewers["mjpeg"] + (1 if time.time() - viewers["snapshot_at"] < 3.0 else 0)


# ── Hẹn giờ (cloud giữ đồng hồ để vẫn đếm khi PC Mini tắt) ────────────────────
def _timer_loop():
    while True:
        with lock:
            target = timer["target"]
            expired = target is not None and datetime.now() >= target
            if expired:
                timer["target"] = None
        if expired:
            print("[Timer] ⏰ Hết giờ → báo PC Mini kiểm tra còn người không")
            _queue("timer_expired")
        time.sleep(1.0)


@app.on_event("startup")
def _startup():
    posture_memory.init_db()
    threading.Thread(target=_timer_loop, daemon=True, name="timer").start()
    if not DEVICE_TOKEN:
        print("⚠️  Chưa đặt DEVICE_TOKEN — PC Mini và ESP32 sẽ bị từ chối.")
    print("☁️  PostureGuard CLOUD SERVER đã khởi động")


# ── Trạng thái hợp nhất ──────────────────────────────────────────────────────
def _snapshot() -> dict:
    now = time.time()
    with lock:
        online = _edge_online(now)
        s = dict(edge["stats"]) if (online and edge["stats"]) else dict(DEFAULT_STATS)
        if not online:
            s["settings"] = dict(settings_cache)
        s["edge_online"] = online
        target = timer["target"]
        s["timer_active"] = target is not None
        s["timer_remaining"] = max(0, int((target - datetime.now()).total_seconds())) if target else 0
        s["voice_enabled"] = voice_enabled["on"]
        sd, seen, src = sensor["data"], sensor["last_seen"], sensor["source"]
    stale = (now - seen) > SENSOR_TIMEOUT if seen else True
    if sd and not stale:
        s["sensor"] = {"connected": True, "port": src, "status": sd.get("status", "UNKNOWN"),
                       "distance_cm": int(sd.get("distance_cm", -1)), "score": int(sd.get("score", 100)),
                       "ir_left": int(sd.get("ir_left", 0)), "ir_right": int(sd.get("ir_right", 0)),
                       "stale": False}
    elif not (online and s.get("sensor", {}).get("connected")):
        s["sensor"] = {"connected": False, "port": None, "status": "DISCONNECTED", "distance_cm": -1,
                       "score": 100, "ir_left": 0, "ir_right": 0, "stale": True}
    return s


def _chat_context() -> dict:
    s = _snapshot()
    return {"posture_score": s["last_metrics"].get("posture_score", 100), "status": s["last_status"],
            "reason": s["last_reason"], "camera_active": s["camera_active"], "manual_mode": s["manual_mode"]}


def _apply_voice_action(action: str, data: dict):
    if action in ("camera_on", "camera_off", "set_manual", "set_auto", "reset_arduino"):
        _queue(action)
        if action == "reset_arduino":
            esp32["reset_pending"] = True
    elif action == "start_timer":
        _start_timer(int(data.get("minutes", 30)))
    elif action == "stop_timer":
        with lock:
            timer["target"] = None


def _start_timer(minutes: int) -> datetime:
    minutes = max(1, min(1440, int(minutes)))
    with lock:
        timer["target"] = datetime.now() + timedelta(minutes=minutes)
        return timer["target"]


app.include_router(create_common_router(_chat_context, _apply_voice_action))


# ═════════════════════════════════════════════════════════════════════════════
#  THIẾT BỊ → CLOUD
# ═════════════════════════════════════════════════════════════════════════════
@app.post("/api/edge/state")
async def edge_state(req: Request):
    _check_token(req)
    body = await req.json()
    now = time.time()
    stats = body.get("stats") or {}
    with lock:
        edge["stats"] = stats
        edge["last_seen"] = now
        if stats.get("settings"):
            settings_cache.update(stats["settings"])
        # Cảnh báo mới từ PC Mini → ESP32 bíp một lần
        total = stats.get("total_alerts")
        if esp32["last_alerts"] is not None and total is not None and total > esp32["last_alerts"]:
            esp32["buzz_pending"] = True
        esp32["last_alerts"] = total
        cmds = list(commands)
        commands.clear()
        sd = sensor["data"] if (now - sensor["last_seen"] < SENSOR_TIMEOUT and sensor["source"] == "ESP32-WiFi") else None
    for a in body.get("alerts") or []:
        try:
            await asyncio.to_thread(posture_memory.log_posture_errors,
                                    list(a.get("types") or ["DEFAULT"]), int(a.get("score", 100)),
                                    a.get("reason"))
        except Exception as e:
            print(f"[Memory] ⚠️ {e}")
    return {"ok": True, "viewers": _viewer_count(), "commands": cmds,
            "sensor": sd, "sensor_ts": sensor["last_seen"] if sd else None}


@app.post("/api/edge/frame")
async def edge_frame(req: Request):
    _check_token(req)
    jpeg = await req.body()
    if not jpeg.startswith(b"\xff\xd8"):
        raise HTTPException(400, "Không phải ảnh JPEG")
    if len(jpeg) > 600_000:
        raise HTTPException(413, "Ảnh quá lớn")
    with lock:
        frame.update(jpeg=jpeg, ts=time.time(), id=frame["id"] + 1)
    return {"ok": True, "viewers": _viewer_count()}


@app.post("/api/sensor")
async def sensor_push(req: Request):
    """ESP32 gửi: {"status","score","distance_cm","ir_left","ir_right"}."""
    _check_token(req)
    data = await req.json()
    with lock:
        sensor.update(data=data, last_seen=time.time(), source="ESP32-WiFi")
        manual = bool(edge["stats"] and edge["stats"].get("manual_mode")) and _edge_online()
        buzz, esp32["buzz_pending"] = esp32["buzz_pending"], False
        reset, esp32["reset_pending"] = esp32["reset_pending"], False
    return {"ok": True, "mode": "manual" if manual else "auto", "buzz": buzz, "reset": reset}


# ═════════════════════════════════════════════════════════════════════════════
#  TRÌNH DUYỆT
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(DASHBOARD_HTML)


@app.get("/api/health")
def health():
    now = time.time()
    return {"status": "ok", "edge_online": _edge_online(now),
            "sensor_online": bool(sensor["last_seen"]) and now - sensor["last_seen"] < SENSOR_TIMEOUT,
            "time": datetime.now().isoformat(timespec="seconds")}


@app.get("/api/stats")
def stats():
    return _snapshot()


@app.get("/api/events")
async def events(request: Request):
    return sse_response(request, _snapshot)


def _current_jpeg() -> tuple[bytes, int]:
    with lock:
        fresh = time.time() - frame["ts"] < FRAME_TIMEOUT and _edge_online()
        return (frame["jpeg"], frame["id"]) if fresh else (STANDBY_JPEG, -1)


async def _mjpeg(request: Request):
    viewers["mjpeg"] += 1
    last = None
    try:
        while not await request.is_disconnected():
            jpeg, fid = _current_jpeg()
            key = (fid, len(jpeg))
            if key != last:
                last = key
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode()
                       + b"\r\n\r\n" + jpeg + b"\r\n")
            await asyncio.sleep(1.0 / STREAM_FPS)
    finally:
        viewers["mjpeg"] -= 1


@app.get("/video_feed")
async def video_feed(request: Request):
    return StreamingResponse(_mjpeg(request), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache"})


@app.get("/api/current_frame")
def current_frame(since: int | None = None):
    """?since=<id khung trước>: khung chưa đổi → 204 (standby luôn có id −1)."""
    viewers["snapshot_at"] = time.time()
    jpeg, fid = _current_jpeg()
    headers = {"Cache-Control": "no-store", "X-Frame-Id": str(fid)}
    if since is not None and since == fid:
        return Response(status_code=204, headers=headers)
    return Response(jpeg, media_type="image/jpeg", headers=headers)


# ── Điều khiển (giữ đường dẫn & JSON y như bản local) ────────────────────────
@app.post("/api/camera/on")
def camera_on():
    _queue("camera_on")
    return {"success": True, "camera_active": True, "manual_mode": True, "queued": True}


@app.post("/api/camera/off")
def camera_off():
    _queue("camera_off")
    return {"success": True, "camera_active": False, "manual_mode": _snapshot()["manual_mode"], "queued": True}


@app.post("/api/camera/manual/toggle")
def toggle_manual():
    manual = not _snapshot()["manual_mode"]
    _queue("set_manual" if manual else "set_auto")
    return {"manual_mode": manual, "camera_active": _snapshot()["camera_active"], "queued": True}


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
@app.post("/api/timer/reset")
def stop_timer():
    with lock:
        timer["target"] = None
    return {"success": True}


@app.get("/api/settings")
def get_settings():
    return {"settings": _snapshot()["settings"], "voice_enabled": voice_enabled["on"]}


@app.post("/api/settings")
async def update_settings(req: Request):
    data = await req.json()
    if "voice_enabled" in data:
        voice_enabled["on"] = bool(data.pop("voice_enabled"))
    clean = {}
    for k, v in data.items():
        try:
            clean[k] = float(v)
        except (TypeError, ValueError):
            pass
    with lock:
        settings_cache.update(clean)
    _queue("settings", settings=clean)
    return {"success": True, "settings": dict(settings_cache)}


@app.post("/api/voice/toggle")
def toggle_voice():
    voice_enabled["on"] = not voice_enabled["on"]
    _queue("voice", enabled=voice_enabled["on"])
    return {"voice_enabled": voice_enabled["on"]}


@app.post("/api/calibrate")
def calibrate():
    _queue("calibrate")
    return {"success": True, "message": "Hãy ngồi đúng tư thế trong 3 giây để hiệu chuẩn lại."}


@app.post("/api/arduino/reset")
def reset_arduino():
    _queue("reset_arduino")
    esp32["reset_pending"] = True
    return {"success": True, "message": "Đã gửi lệnh đặt lại cảm biến"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("cloud_server:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
