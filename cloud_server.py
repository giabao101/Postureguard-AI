"""
cloud_server.py — PostureGuard chạy 24/7 trên Render (web + chat + trạng thái + video)
═══════════════════════════════════════════════════════════════════════════
KHÔNG import cv2 / ultralytics / torch / pyserial → build nhẹ, chạy được gói Free.

NHIỀU MÁY + ĐĂNG NHẬP
  • Mỗi PC Mini có MÃ MÁY (DEVICE_ID, mặc định = tên máy) và PIN (DEVICE_PIN) trong .env của nó.
    PC Mini chỉ gửi BẢN BĂM của PIN lên cloud, không gửi PIN gốc.
  • Trang web mở ra màn hình đăng nhập: nhập mã máy / tên máy / IP mạng nhà của PC Mini + PIN.
    Đăng nhập xong, mọi thao tác (bật cam, video, cảm biến, chat, hẹn giờ) chỉ áp dụng cho máy đó.
  • Phiên đăng nhập = cookie ký HMAC (30 ngày). Đổi PIN → mọi phiên cũ hết hiệu lực.
  • Chống dò PIN: một IP sai quá 8 lần / 10 phút, hoặc một máy bị sai quá 20 lần / 10 phút → khoá tạm.
  • Tuỳ chọn DEVICE_PINS trên Render ("phong-khach:123456,phong-ngu:654321") → vẫn đăng nhập được
    khi Render vừa khởi động lại mà PC Mini đang tắt.

THIẾT BỊ CHỈ GỬI RA (header X-Device-Token + X-Device-Id):
  • PC Mini → POST /api/edge/state (~2 lần/giây), POST /api/edge/frame (chỉ khi có người xem)
  • ESP32   → POST /api/sensor (mỗi giây)
"""

import asyncio
import hashlib
import hmac
import os
import re
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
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
from arduino_cloud import ArduinoBridge
from dashboard_html import DASHBOARD_HTML, LOGIN_HTML

BASE = os.path.dirname(os.path.abspath(__file__))
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
# Khoá ký cookie phải ỔN ĐỊNH qua các lần khởi động lại → lấy từ SESSION_SECRET hoặc suy ra từ DEVICE_TOKEN
SESSION_SECRET = (os.getenv("SESSION_SECRET", "").strip()
                  or hmac.new(DEVICE_TOKEN.encode() or os.urandom(32), b"pg-session", hashlib.sha256).hexdigest())
COOKIE = "pg_session"
SESSION_SECONDS = 30 * 86400
EDGE_TIMEOUT = 8.0
SENSOR_TIMEOUT = 10.0
ARDUINO_SENSOR_TIMEOUT = 30.0   # Arduino Cloud chỉ gửi khi giá trị đổi → cho phép "im lặng" lâu hơn
ARDUINO_WEBHOOK_TOKEN = os.getenv("ARDUINO_WEBHOOK_TOKEN", "").strip()
FRAME_TIMEOUT = 3.0
STREAM_FPS = float(os.getenv("STREAM_FPS", "10"))
LOGIN_WINDOW = 600.0
MAX_FAIL_PER_IP = 8
MAX_FAIL_PER_DEVICE = 20

app = FastAPI(title="PostureGuard Cloud", version="15.1.0")
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")

with open(os.path.join(BASE, "static", "standby.jpg"), "rb") as f:
    STANDBY_JPEG = f.read()


# ═════════════════════════════════════════════════════════════════════════════
#  MÁY (DEVICE)
# ═════════════════════════════════════════════════════════════════════════════
def norm_id(raw: str) -> str:
    """Mã máy: chữ thường, chỉ a-z 0-9 . _ - (tối đa 40 ký tự)."""
    s = re.sub(r"[^a-z0-9._-]", "", (raw or "").strip().lower().replace(" ", "-"))[:40]
    return s or "default"


def pin_hash(device_id: str, pin: str) -> str:
    """PHẢI giống hệt hàm cùng tên trong edge_client.py."""
    return hashlib.sha256(f"postureguard:{norm_id(device_id)}:{pin}".encode()).hexdigest()


class Device:
    def __init__(self, did: str):
        self.id = did
        self.hostname = ""
        self.lan_ip = ""
        self.pin_hash = None          # do PC Mini báo lên
        self.fixed_pin_hash = None    # từ DEVICE_PINS trên Render (ưu tiên)
        self.stats = None
        self.last_seen = 0.0
        self.sensor = None
        self.sensor_seen = 0.0
        self.sensor_source = "ESP32-WiFi"   # hoặc "Arduino Cloud"
        self.frame = STANDBY_JPEG
        self.frame_ts = 0.0
        self.frame_id = 0
        self.commands: deque = deque(maxlen=50)
        self.buzz_pending = False
        self.reset_pending = False
        self.last_alerts = None
        self.timer = None
        self.settings: dict = {}
        self.voice_on = True
        self.mjpeg_viewers = 0
        self.snapshot_at = 0.0

    @property
    def effective_pin_hash(self):
        return self.fixed_pin_hash or self.pin_hash

    def online(self, now=None) -> bool:
        return (now or time.time()) - self.last_seen < EDGE_TIMEOUT

    def sensor_fresh(self, now=None) -> bool:
        limit = ARDUINO_SENSOR_TIMEOUT if self.sensor_source == "Arduino Cloud" else SENSOR_TIMEOUT
        return bool(self.sensor_seen) and (now or time.time()) - self.sensor_seen < limit

    def viewers(self) -> int:
        return self.mjpeg_viewers + (1 if time.time() - self.snapshot_at < 3.0 else 0)


lock = threading.Lock()
devices: dict[str, Device] = {}


def get_device(did: str) -> Device:
    did = norm_id(did)
    with lock:
        dev = devices.get(did)
        if dev is None:
            dev = devices[did] = Device(did)
        return dev


def _load_fixed_pins():
    for item in os.getenv("DEVICE_PINS", "").split(","):
        if ":" in item:
            did, pin = item.split(":", 1)
            if pin.strip():
                dev = get_device(did)
                dev.fixed_pin_hash = pin_hash(dev.id, pin.strip())


_load_fixed_pins()


def find_device(machine: str):
    """Tìm máy theo mã máy, tên máy (hostname) hoặc IP mạng nhà mà PC Mini báo lên."""
    raw = (machine or "").strip()
    if not raw:
        return None
    key = norm_id(raw)
    with lock:
        if key in devices:
            return devices[key]
        for dev in devices.values():
            if raw == dev.lan_ip or raw.lower() == dev.hostname.lower():
                return dev
    return None


# ═════════════════════════════════════════════════════════════════════════════
#  PHIÊN ĐĂNG NHẬP
# ═════════════════════════════════════════════════════════════════════════════
def _sign(did: str, exp: int, ph: str) -> str:
    return hmac.new(SESSION_SECRET.encode(), f"{did}|{exp}|{ph}".encode(), hashlib.sha256).hexdigest()


def make_session(dev: Device) -> str:
    exp = int(time.time()) + SESSION_SECONDS
    return f"{dev.id}|{exp}|{_sign(dev.id, exp, dev.effective_pin_hash)}"


def device_from_session(request: Request):
    raw = request.cookies.get(COOKIE, "")
    parts = raw.split("|")
    if len(parts) != 3 or not parts[1].isdigit():
        return None
    did, exp, sig = parts[0], int(parts[1]), parts[2]
    if exp < time.time():
        return None
    with lock:
        dev = devices.get(did)
    if dev is None or not dev.effective_pin_hash:
        return None
    if not hmac.compare_digest(sig, _sign(did, exp, dev.effective_pin_hash)):
        return None
    return dev


def require_device(request: Request) -> Device:
    dev = device_from_session(request)
    if dev is None:
        raise HTTPException(401, "Chưa đăng nhập hoặc phiên đã hết hạn")
    request.state.device = dev
    return dev


_fails_ip: dict[str, deque] = {}
_fails_dev: dict[str, deque] = {}


def _recent(store: dict, key: str) -> deque:
    q = store.setdefault(key, deque())
    cutoff = time.time() - LOGIN_WINDOW
    while q and q[0] < cutoff:
        q.popleft()
    return q


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


# ═════════════════════════════════════════════════════════════════════════════
#  BẢO MẬT THIẾT BỊ
# ═════════════════════════════════════════════════════════════════════════════
def device_auth(req: Request) -> Device:
    if not DEVICE_TOKEN:
        raise HTTPException(503, "Server chưa cấu hình DEVICE_TOKEN")
    got = req.headers.get("x-device-token", "")
    if not hmac.compare_digest(got.encode(), DEVICE_TOKEN.encode()):
        raise HTTPException(401, "Sai DEVICE_TOKEN")
    return get_device(req.headers.get("x-device-id", "default"))


def _queue(dev: Device, cmd: str, **data):
    with lock:
        dev.commands.append({"cmd": cmd, **data, "ts": time.time()})


# ── Hẹn giờ (cloud giữ đồng hồ để vẫn đếm khi PC Mini tắt) ────────────────────
def _timer_loop():
    while True:
        now = datetime.now()
        expired = []
        with lock:
            for dev in devices.values():
                if dev.timer is not None and now >= dev.timer:
                    dev.timer = None
                    expired.append(dev)
        for dev in expired:
            print(f"[Timer] ⏰ Máy {dev.id}: hết giờ → báo PC Mini kiểm tra còn người không")
            _queue(dev, "timer_expired")
        time.sleep(1.0)


@app.on_event("startup")
def _startup():
    posture_memory.init_db()
    threading.Thread(target=_timer_loop, daemon=True, name="timer").start()
    threading.Thread(target=arduino.run_forever, daemon=True, name="arduino-cloud").start()
    if not DEVICE_TOKEN:
        print("⚠️  Chưa đặt DEVICE_TOKEN — PC Mini và ESP32 sẽ bị từ chối.")
    print("☁️  PostureGuard CLOUD SERVER đã khởi động")


# ── Trạng thái của một máy ───────────────────────────────────────────────────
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


def snapshot(dev: Device) -> dict:
    now = time.time()
    with lock:
        online = dev.online(now)
        s = dict(dev.stats) if (online and dev.stats) else dict(DEFAULT_STATS)
        if not online:
            s["settings"] = dict(dev.settings)
        s["edge_online"] = online
        s["timer_active"] = dev.timer is not None
        s["timer_remaining"] = max(0, int((dev.timer - datetime.now()).total_seconds())) if dev.timer else 0
        s["voice_enabled"] = dev.voice_on
        s["device"] = {"id": dev.id, "hostname": dev.hostname, "lan_ip": dev.lan_ip}
        sd, fresh, source = dev.sensor, dev.sensor_fresh(now), dev.sensor_source
    if sd and fresh:
        s["sensor"] = {"connected": True, "port": source, "status": sd.get("status", "UNKNOWN"),
                       "distance_cm": int(sd.get("distance_cm", -1)), "score": int(sd.get("score", 100)),
                       "ir_left": int(sd.get("ir_left", 0)), "ir_right": int(sd.get("ir_right", 0)),
                       "stale": False}
    elif not (online and s.get("sensor", {}).get("connected")):
        s["sensor"] = {"connected": False, "port": None, "status": "DISCONNECTED", "distance_cm": -1,
                       "score": 100, "ir_left": 0, "ir_right": 0, "stale": True}
    return s


def _dev(req: Request) -> Device:
    return getattr(req.state, "device", None) or require_device(req)


def _chat_context(req: Request) -> dict:
    s = snapshot(_dev(req))
    return {"posture_score": s["last_metrics"].get("posture_score", 100), "status": s["last_status"],
            "reason": s["last_reason"], "camera_active": s["camera_active"], "manual_mode": s["manual_mode"]}


def _start_timer(dev: Device, minutes: int) -> datetime:
    minutes = max(1, min(1440, int(minutes)))
    with lock:
        dev.timer = datetime.now() + timedelta(minutes=minutes)
        return dev.timer


def _apply_voice_action(req: Request, action: str, data: dict):
    dev = _dev(req)
    if action in ("camera_on", "camera_off", "set_manual", "set_auto", "reset_arduino"):
        _queue(dev, action)
        if action == "reset_arduino":
            dev.reset_pending = True
    elif action == "start_timer":
        _start_timer(dev, int(data.get("minutes", 30)))
    elif action == "stop_timer":
        with lock:
            dev.timer = None


app.include_router(create_common_router(_chat_context, _apply_voice_action,
                                        user_of=lambda req: _dev(req).id,
                                        dependencies=[Depends(require_device)]))


# ═════════════════════════════════════════════════════════════════════════════
#  THIẾT BỊ → CLOUD
# ═════════════════════════════════════════════════════════════════════════════
@app.post("/api/edge/state")
async def edge_state(req: Request, dev: Device = Depends(device_auth)):
    body = await req.json()
    now = time.time()
    stats = body.get("stats") or {}
    info = body.get("device") or {}
    with lock:
        dev.stats = stats
        dev.last_seen = now
        dev.hostname = str(info.get("hostname") or dev.hostname)[:64]
        dev.lan_ip = str(info.get("lan_ip") or dev.lan_ip)[:45]
        ph = info.get("pin_hash")
        if isinstance(ph, str) and re.fullmatch(r"[0-9a-f]{64}", ph):
            dev.pin_hash = ph
        if stats.get("settings"):
            dev.settings.update(stats["settings"])
        total = stats.get("total_alerts")
        if dev.last_alerts is not None and total is not None and total > dev.last_alerts:
            dev.buzz_pending = True          # cảnh báo mới từ AI → ESP32 bíp một lần
        dev.last_alerts = total
        cmds = list(dev.commands)
        dev.commands.clear()
        sd = dev.sensor if dev.sensor_fresh(now) else None
        sensor_ts = dev.sensor_seen if sd else None
    for a in body.get("alerts") or []:
        try:
            await asyncio.to_thread(posture_memory.log_posture_errors,
                                    list(a.get("types") or ["DEFAULT"]), int(a.get("score", 100)),
                                    a.get("reason"), dev.id)
        except Exception as e:
            print(f"[Memory] ⚠️ {e}")
    return {"ok": True, "device_id": dev.id, "viewers": dev.viewers(), "commands": cmds,
            "sensor": sd, "sensor_ts": sensor_ts, "has_pin": bool(dev.effective_pin_hash)}


@app.post("/api/edge/frame")
async def edge_frame(req: Request, dev: Device = Depends(device_auth)):
    jpeg = await req.body()
    if not jpeg.startswith(b"\xff\xd8"):
        raise HTTPException(400, "Không phải ảnh JPEG")
    if len(jpeg) > 600_000:
        raise HTTPException(413, "Ảnh quá lớn")
    with lock:
        dev.frame, dev.frame_ts, dev.frame_id = jpeg, time.time(), dev.frame_id + 1
    return {"ok": True, "viewers": dev.viewers()}


@app.post("/api/sensor")
async def sensor_push(req: Request, dev: Device = Depends(device_auth)):
    """ESP32 gửi: {"status","score","distance_cm","ir_left","ir_right"}."""
    data = await req.json()
    with lock:
        dev.sensor, dev.sensor_seen, dev.sensor_source = data, time.time(), "ESP32-WiFi"
        manual = bool(dev.stats and dev.stats.get("manual_mode")) and dev.online()
        buzz, dev.buzz_pending = dev.buzz_pending, False
        reset, dev.reset_pending = dev.reset_pending, False
    return {"ok": True, "mode": "manual" if manual else "auto", "buzz": buzz, "reset": reset}


# ── ESP32 qua ARDUINO CLOUD ──────────────────────────────────────────────────
def _arduino_sensor(did: str, sensor: dict):
    dev = get_device(did)
    with lock:
        merged = dict(dev.sensor or {}) if dev.sensor_source == "Arduino Cloud" else {}
        merged.update(sensor)
        dev.sensor, dev.sensor_seen, dev.sensor_source = merged, time.time(), "Arduino Cloud"


def _arduino_desired(did: str):
    dev = get_device(did)
    with lock:
        manual = bool(dev.stats and dev.stats.get("manual_mode")) and dev.online()
        return manual, dev.buzz_pending, dev.reset_pending


def _arduino_ack(did: str, buzz: bool, reset: bool):
    dev = get_device(did)
    with lock:
        if buzz:
            dev.buzz_pending = False
        if reset:
            dev.reset_pending = False


arduino = ArduinoBridge(_arduino_sensor, _arduino_desired, _arduino_ack)


@app.post("/api/arduino/webhook")
async def arduino_webhook(req: Request, token: str = ""):
    """
    Webhook của Thing trên Arduino Cloud. Đặt URL:
      https://<render>/api/arduino/webhook?token=<ARDUINO_WEBHOOK_TOKEN hoặc DEVICE_TOKEN>
    (Arduino không ký webhook → bí mật nằm trong URL, được TLS bảo vệ.)
    """
    expected = ARDUINO_WEBHOOK_TOKEN or DEVICE_TOKEN
    if not expected:
        raise HTTPException(503, "Server chưa cấu hình DEVICE_TOKEN")
    if not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "Sai token webhook")
    try:
        body = await req.json()
    except Exception:
        raise HTTPException(400, "Payload không phải JSON")
    thing_id = str(body.get("thing_id") or "")
    did = arduino.handle_values(thing_id, body.get("values") or [], str(body.get("event_id") or ""))
    if did and thing_id not in arduino.thing_map:
        print(f"[Arduino Cloud] ⚠️ Thing {thing_id} chưa khai báo trong ARDUINO_THINGS → tạm gán máy '{did}'")
    return {"ok": True, "device_id": did or arduino.device_for(thing_id) if thing_id else None}


# ═════════════════════════════════════════════════════════════════════════════
#  ĐĂNG NHẬP
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/login", response_class=HTMLResponse)
def login_page():
    return HTMLResponse(LOGIN_HTML)


@app.post("/api/login")
async def login(req: Request):
    try:
        data = await req.json()
    except Exception:
        data = {}
    machine = str(data.get("machine", ""))[:64]
    pin = str(data.get("pin", ""))[:32]
    ip = _client_ip(req)
    with lock:
        ip_fails = _recent(_fails_ip, ip)
        if len(ip_fails) >= MAX_FAIL_PER_IP:
            wait = int(LOGIN_WINDOW - (time.time() - ip_fails[0]))
            return JSONResponse({"success": False, "error": f"Sai quá nhiều lần. Thử lại sau {wait // 60 + 1} phút."},
                                status_code=429)
    dev = find_device(machine)
    if dev is not None:
        with lock:
            dev_fails = _recent(_fails_dev, dev.id)
            if len(dev_fails) >= MAX_FAIL_PER_DEVICE:
                return JSONResponse({"success": False, "error": "Máy này đang tạm khoá vì bị nhập sai quá nhiều. "
                                                                "Thử lại sau ít phút."}, status_code=429)
    ok = (dev is not None and dev.effective_pin_hash is not None and len(pin) >= 4
          and hmac.compare_digest(pin_hash(dev.id, pin), dev.effective_pin_hash))
    if not ok:
        with lock:
            _recent(_fails_ip, ip).append(time.time())
            if dev is not None:
                _recent(_fails_dev, dev.id).append(time.time())
        await asyncio.sleep(0.4)                     # làm chậm dò PIN
        if dev is None or dev.effective_pin_hash is None:
            msg = "Không tìm thấy máy này. Kiểm tra mã máy / IP, và PC Mini đã chạy edge_client.py chưa."
        else:
            msg = "Sai mã PIN."
        return JSONResponse({"success": False, "error": msg}, status_code=401)
    with lock:
        _fails_ip.pop(ip, None)
    resp = JSONResponse({"success": True, "device": {"id": dev.id, "hostname": dev.hostname}})
    resp.set_cookie(COOKIE, make_session(dev), max_age=SESSION_SECONDS, httponly=True,
                    secure=req.url.scheme == "https" or req.headers.get("x-forwarded-proto") == "https",
                    samesite="lax", path="/")
    print(f"[Login] ✅ Đăng nhập máy {dev.id} từ {ip}")
    return resp


@app.post("/api/logout")
def logout():
    resp = JSONResponse({"success": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


# ═════════════════════════════════════════════════════════════════════════════
#  TRÌNH DUYỆT (cần đăng nhập)
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/", response_class=HTMLResponse)
def dashboard(req: Request):
    if device_from_session(req) is None:
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(DASHBOARD_HTML)


@app.get("/api/health")
def health():
    """Công khai cho UptimeRobot — không lộ danh sách máy."""
    now = time.time()
    with lock:
        online = sum(d.online(now) for d in devices.values())
        sensors = sum(d.sensor_fresh(now) for d in devices.values())
    return {"status": "ok", "edge_online": online > 0, "sensor_online": sensors > 0,
            "devices_online": online, "arduino_cloud": arduino.status(),
            "time": datetime.now().isoformat(timespec="seconds")}


@app.get("/api/me")
def me(dev: Device = Depends(require_device)):
    return {"id": dev.id, "hostname": dev.hostname, "lan_ip": dev.lan_ip, "online": dev.online()}


@app.get("/api/stats")
def stats(dev: Device = Depends(require_device)):
    return snapshot(dev)


@app.get("/api/events")
async def events(request: Request, dev: Device = Depends(require_device)):
    return sse_response(request, lambda: snapshot(dev))


def _current_jpeg(dev: Device) -> tuple[bytes, int]:
    with lock:
        fresh = time.time() - dev.frame_ts < FRAME_TIMEOUT and dev.online()
        return (dev.frame, dev.frame_id) if fresh else (STANDBY_JPEG, -1)


async def _mjpeg(request: Request, dev: Device):
    dev.mjpeg_viewers += 1
    last = None
    try:
        while not await request.is_disconnected():
            jpeg, fid = _current_jpeg(dev)
            key = (fid, len(jpeg))
            if key != last:
                last = key
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode()
                       + b"\r\n\r\n" + jpeg + b"\r\n")
            await asyncio.sleep(1.0 / STREAM_FPS)
    finally:
        dev.mjpeg_viewers -= 1


@app.get("/video_feed")
async def video_feed(request: Request, dev: Device = Depends(require_device)):
    return StreamingResponse(_mjpeg(request, dev), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache"})


@app.get("/api/current_frame")
def current_frame(since: int | None = None, dev: Device = Depends(require_device)):
    """?since=<id khung trước>: khung chưa đổi → 204 (standby luôn có id −1)."""
    dev.snapshot_at = time.time()
    jpeg, fid = _current_jpeg(dev)
    headers = {"Cache-Control": "no-store", "X-Frame-Id": str(fid)}
    if since is not None and since == fid:
        return Response(status_code=204, headers=headers)
    return Response(jpeg, media_type="image/jpeg", headers=headers)


# ── Điều khiển (giữ đường dẫn & JSON y như bản local) ────────────────────────
@app.post("/api/camera/on")
def camera_on(dev: Device = Depends(require_device)):
    _queue(dev, "camera_on")
    return {"success": True, "camera_active": True, "manual_mode": True, "queued": True,
            "edge_online": dev.online()}


@app.post("/api/camera/off")
def camera_off(dev: Device = Depends(require_device)):
    _queue(dev, "camera_off")
    return {"success": True, "camera_active": False, "manual_mode": snapshot(dev)["manual_mode"], "queued": True}


@app.post("/api/camera/manual/toggle")
def toggle_manual(dev: Device = Depends(require_device)):
    manual = not snapshot(dev)["manual_mode"]
    _queue(dev, "set_manual" if manual else "set_auto")
    return {"manual_mode": manual, "camera_active": snapshot(dev)["camera_active"], "queued": True}


@app.post("/api/timer/start")
async def start_timer(req: Request, dev: Device = Depends(require_device)):
    try:
        data = await req.json()
        total = int(data.get("hours", 0)) * 60 + int(data.get("minutes", 45))
    except Exception:
        total = 45
    target = _start_timer(dev, total)
    return {"success": True, "minutes": max(1, min(1440, total)), "end_time": target.isoformat()}


@app.post("/api/timer/stop")
@app.post("/api/timer/reset")
def stop_timer(dev: Device = Depends(require_device)):
    with lock:
        dev.timer = None
    return {"success": True}


@app.get("/api/settings")
def get_settings(dev: Device = Depends(require_device)):
    return {"settings": snapshot(dev)["settings"], "voice_enabled": dev.voice_on}


@app.post("/api/settings")
async def update_settings(req: Request, dev: Device = Depends(require_device)):
    data = await req.json()
    if "voice_enabled" in data:
        dev.voice_on = bool(data.pop("voice_enabled"))
    clean = {}
    for k, v in data.items():
        try:
            clean[k] = float(v)
        except (TypeError, ValueError):
            pass
    with lock:
        dev.settings.update(clean)
    _queue(dev, "settings", settings=clean)
    return {"success": True, "settings": dict(dev.settings)}


@app.post("/api/voice/toggle")
def toggle_voice(dev: Device = Depends(require_device)):
    dev.voice_on = not dev.voice_on
    _queue(dev, "voice", enabled=dev.voice_on)
    return {"voice_enabled": dev.voice_on}


@app.post("/api/calibrate")
def calibrate(dev: Device = Depends(require_device)):
    _queue(dev, "calibrate")
    return {"success": True, "message": "Hãy ngồi đúng tư thế trong 3 giây để hiệu chuẩn lại."}


@app.post("/api/arduino/reset")
def reset_arduino(dev: Device = Depends(require_device)):
    _queue(dev, "reset_arduino")
    dev.reset_pending = True
    return {"success": True, "message": "Đã gửi lệnh đặt lại cảm biến"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("cloud_server:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
