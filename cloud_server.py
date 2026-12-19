"""
cloud_server.py — PostureGuard chạy 24/7 trên Render (web + chat + trạng thái + video)
═══════════════════════════════════════════════════════════════════════════
KHÔNG import cv2 / ultralytics / torch / pyserial → build nhẹ, chạy được gói Free.

CAMERA CỦA TRÌNH DUYỆT (mặc định, v15.3)
  • Đăng nhập bằng TÊN MÁY tự đặt + PIN (lần đầu = tạo máy). Trình duyệt vừa đăng nhập là
    "máy giữ camera"; máy khác bấm "Dùng camera máy này" để chuyển.
  • Trình duyệt chạy MediaPipe Pose, gửi 17 điểm khớp lên /api/browser/pose (~5 lần/giây).
    Render chấm điểm bằng posture_algorithms + CameraFSM (browser_engine.py) — không gửi video.
  • HAI CHẾ ĐỘ tách rời (Device.mode, đổi bằng POST /api/mode):
      1 "hardware" — chỉ ESP32 + cảm biến (pin dự phòng); server KHÔNG BAO GIỜ mở camera.
      2 "software" — camera + AI; ESP32 im lặng. Chưa chọn (None): ESP32 vẫn chấm + bíp.
  • PC Mini chạy edge_client.py vẫn được hỗ trợ (cách cũ), dùng khi trình duyệt không giữ camera.
  • PC MINI GIỮ WEBCAM (edge_client mới gửi device.camera_host = true): mọi trình duyệt của máy đó
    (điện thoại, máy tính) CHỈ XEM webcam PC Mini, không mở camera riêng; tắt web trên PC Mini không ảnh
    hưởng vì edge_client chạy nền. PC Mini tắt hẳn → web báo "PC Mini đang tắt" (EDGE_CAMERA_STICKY_SEC).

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
  • ESP32   → POST /api/sensor (mỗi giây), HOẶC MQTT <prefix>/<id>/sensor qua broker (mqtt_bridge.py)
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

import accounts
import hardware_mode
import learning
import mqtt_bridge
import posture_memory
import sessions
from api_common import create_common_router, sse_response
from browser_engine import BrowserEngine, validate_keypoints
from camera_fsm import Action
from dashboard_html import DASHBOARD_HTML, LOGIN_HTML
from hardware_mode import HARDWARE, SOFTWARE, HardwareMonitor

BASE = os.path.dirname(os.path.abspath(__file__))
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "").strip()
# Khoá ký cookie phải ỔN ĐỊNH qua các lần khởi động lại → lấy từ SESSION_SECRET hoặc suy ra từ DEVICE_TOKEN
SESSION_SECRET = (os.getenv("SESSION_SECRET", "").strip()
                  or hmac.new(DEVICE_TOKEN.encode() or os.urandom(32), b"pg-session", hashlib.sha256).hexdigest())
COOKIE = "pg_session"
SESSION_SECONDS = 30 * 86400
EDGE_TIMEOUT = 8.0
# PC Mini đã báo giữ webcam trong khoảng này → trình duyệt không được dùng camera riêng, kể cả lúc PC Mini
# mất mạng / khởi động lại (tránh điện thoại tự mở camera của nó). Mặc định 6 giờ.
OWNER_LIVE_SEC = 6.0          # máy giữ camera gửi tư thế trong khoảng này → đang chạy, không bị giành
EDGE_CAMERA_STICKY = float(os.getenv("EDGE_CAMERA_STICKY_SEC", str(6 * 3600)))
SENSOR_TIMEOUT = 10.0
FRAME_TIMEOUT = 3.0
STREAM_FPS = float(os.getenv("STREAM_FPS", "10"))
LOGIN_WINDOW = 600.0
AUTO_SESSION_SECONDS = 365 * 86400   # máy tự nhận: nhớ 1 năm
LINK_TTL = 300.0                     # mã liên kết 6 số sống 5 phút
MAX_AUTO_PER_IP_HOUR = 30            # chống tạo máy ảo hàng loạt
AUTO_IDLE_PURGE = 3600.0             # máy tự nhận không hoạt động 1 giờ → xoá khỏi RAM (cookie khôi phục lại)
MAX_FAIL_PER_IP = 8
MAX_FAIL_PER_DEVICE = 20

class HeadAsGetMiddleware:
    """
    Trả lời HEAD như GET nhưng không gửi thân. FastAPI không tự hỗ trợ HEAD → trước đây mọi trang
    trả 405, nên UptimeRobot / dịch vụ ping giữ Render khỏi ngủ (mặc định dùng HEAD) báo "lỗi".
    Gửi xong phần đầu là kết thúc phản hồi; luồng SSE (không bao giờ hết) nhận "ngắt kết nối" và dừng.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "HEAD":
            await self.app(scope, receive, send)
            return
        done = False

        async def head_receive():
            if done:
                return {"type": "http.disconnect"}
            return await receive()

        async def head_send(message):
            nonlocal done
            if done:
                return
            if message["type"] == "http.response.body":
                done = True
                await send({"type": "http.response.body", "body": b"", "more_body": False})
            else:
                await send(message)

        await self.app(dict(scope, method="GET"), head_receive, head_send)


app = FastAPI(title="PostureGuard Cloud", version="15.1.0")
app.add_middleware(HeadAsGetMiddleware)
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
        self.sensor_source = "ESP32-WiFi"
        self.frame = STANDBY_JPEG
        self.frame_ts = 0.0
        self.frame_id = 0
        self.commands: deque = deque(maxlen=50)
        self.buzz_pending = False
        self.reset_pending = False
        self.last_alerts = None
        self.timer = None
        self.session = None               # sessions.SessionTracker của lần hẹn giờ đang chạy
        self.last_session_id = None       # phiên vừa lưu → trang web biết để tải kết quả
        self.break_check = None           # sessions.BreakCheck: hết giờ, đang xem còn ngồi không
        self.break_cam = False            # camera do bước kiểm tra này tự mở → xong thì tự tắt
        self.seen_at = 0.0                # lần cuối thấy người (camera hoặc cảm biến)
        self.observed_at = 0.0            # lần cuối có số liệu, kể cả không thấy người
        self.settings: dict = {}
        self.voice_on = True
        self.watchers: dict[str, float] = {}   # client_id → lần cuối lấy video
        self.frame_from = None                 # "browser" | "pc-mini"
        self.engine = BrowserEngine()     # chấm điểm cho camera của trình duyệt
        self.engine.fsm.manual = True     # camera chỉ do người dùng bật/tắt, cảm biến không mở được
        self.mode = None                  # None (chưa chọn) | "hardware" | "software"
        self.hw = HardwareMonitor(self.engine.settings)   # chế độ 1: đếm thời gian sai từ cảm biến
        self.cam_owner = None             # client_id của trình duyệt đang giữ camera
        self.edge_camera_at = 0.0         # lần cuối PC Mini (edge_client) báo "tôi giữ webcam"
        self.last_pose_post = 0.0
        self.alert_seq = 0                # tăng mỗi lần nhắc → mọi trình duyệt đang mở cùng nghe thấy
        self.last_alert = None
        self.auto = False                 # máy tự nhận (mở trang là có), chưa đặt PIN
        self.account = None               # tên tài khoản sở hữu máy (đăng ký / đăng nhập bằng mật khẩu)
        self.acct_hash = None             # "băm PIN" của tài khoản — đổi mật khẩu là đổi → phiên cũ hết hạn
        self.created_at = time.time()

    @property
    def has_pin(self) -> bool:
        return bool(self.fixed_pin_hash or self.pin_hash)

    @property
    def secured(self) -> bool:
        """Máy có bảo vệ (tài khoản hoặc PIN) → mới được vào trang chính."""
        return bool(self.account or self.has_pin)

    @property
    def effective_pin_hash(self):
        """
        Băm PIN mà cookie phải khớp. Máy có tài khoản dùng dấu của tài khoản (không đăng nhập được bằng PIN);
        máy tự nhận chưa có PIN dùng 'dấu' riêng (không đoán được, không đăng nhập được bằng PIN).
        """
        return (self.acct_hash or self.fixed_pin_hash or self.pin_hash
                or (auto_marker(self.id) if self.auto else None))

    def online(self, now=None) -> bool:
        return (now or time.time()) - self.last_seen < EDGE_TIMEOUT

    def pc_mini_camera(self, now=None) -> bool:
        """PC Mini đã nhận giữ webcam (gần đây) → trình duyệt chỉ xem, không mở camera riêng."""
        return bool(self.edge_camera_at) and (now or time.time()) - self.edge_camera_at < EDGE_CAMERA_STICKY

    def uses_browser(self, now=None) -> bool:
        """
        Nguồn camera: PC Mini giữ webcam → PC Mini. Không thì: đã có trình duyệt giữ camera, hoặc PC Mini
        (đời cũ) không chạy → camera trình duyệt; còn lại → PC Mini (cách cũ).
        """
        if self.pc_mini_camera(now):
            return False
        return self.cam_owner is not None or not self.online(now)

    def owner_live(self, now=None) -> bool:
        """Máy giữ camera đang thật sự gửi tư thế (6 giây gần nhất) — vd. web đang mở trên PC Mini."""
        return self.cam_owner is not None and (now or time.time()) - self.last_pose_post < OWNER_LIVE_SEC

    def take_camera_if_free(self, cid) -> bool:
        """
        Đăng nhập / bấm "Bật camera": chỉ nhận camera khi chưa máy nào đang gửi hình. Máy giữ camera đang chạy
        (PC Mini mở web) → máy mới chỉ xem, không giành camera. Muốn chuyển hẳn: nút "Dùng camera máy này".
        """
        if self.owner_live() and self.cam_owner != cid:
            return False
        self.cam_owner = cid
        return True

    def sensor_fresh(self, now=None) -> bool:
        return bool(self.sensor_seen) and (now or time.time()) - self.sensor_seen < SENSOR_TIMEOUT

    def watch(self, cid):
        """Ghi nhận một trình duyệt đang xem video (gọi khi nó lấy ảnh / giữ luồng MJPEG)."""
        self.watchers[cid or "?"] = time.time()

    def viewers(self) -> int:
        """
        Số trình duyệt đang xem video trong 4 giây gần nhất → không ai xem thì không gửi ảnh.
        Camera trình duyệt: máy giữ camera tự thấy video của nó nên không tính. Camera PC Mini: trình
        duyệt nào cũng là người xem (kể cả máy vừa đăng nhập, vẫn mang cam_owner).
        """
        now = time.time()
        for c in [c for c, t in self.watchers.items() if now - t > 4.0]:
            del self.watchers[c]
        skip = self.cam_owner if self.uses_browser(now) else None
        return sum(1 for c in self.watchers if c != skip)


lock = threading.Lock()
devices: dict[str, Device] = {}
mqtt = None                          # mqtt_bridge.MqttBridge khi có MQTT_HOST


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
def _sign(did: str, cid: str, exp: int, ph: str) -> str:
    msg = f"{did}|{cid}|{exp}|{ph}".encode()
    return hmac.new(SESSION_SECRET.encode(), msg, hashlib.sha256).hexdigest()


def new_client_id() -> str:
    return hashlib.sha256(os.urandom(16)).hexdigest()[:20]


def auto_marker(did: str) -> str:
    """'Băm PIN' giả của máy tự nhận: phụ thuộc SESSION_SECRET nên không ai tự tạo được."""
    return hmac.new(SESSION_SECRET.encode(), f"auto:{did}".encode(), hashlib.sha256).hexdigest()


def acct_marker(did: str, acct: dict) -> str:
    """'Băm PIN' của máy có tài khoản: đổi mật khẩu (băm mới) → dấu mới → mọi phiên cũ hết hiệu lực."""
    msg = f"acct:{did}:{acct['username']}:{acct['pw_hash']}".encode()
    return ACCT_PREFIX + hmac.new(SESSION_SECRET.encode(), msg, hashlib.sha256).hexdigest()[len(ACCT_PREFIX):]


# Dấu phiên của máy có tài khoản bắt đầu bằng ACCT_PREFIX → sau khi Render khởi động lại mà CSDL không còn
# tài khoản đó (SQLite ổ tạm bị xoá / CSDL lỗi), cookie bị từ chối thay vì âm thầm thành "máy có PIN".
ACCT_PREFIX = "acc0"
if os.getenv("RENDER") and accounts.storage.backend_name() == "sqlite":
    print("[Account] ⚠️ CHƯA CÓ DATABASE_URL: tài khoản lưu SQLite trên ổ tạm của Render → mất mỗi lần khởi động lại. "
          "Thêm DATABASE_URL (Neon Postgres) trong Render → Environment.")


def bind_account(dev: "Device", acct: dict):
    """Gắn tài khoản vào máy (gọi khi đang giữ lock hoặc trên máy chưa ai thấy)."""
    dev.account = acct["username"]
    dev.acct_hash = acct_marker(dev.id, acct)
    dev.auto = False


def _account_of(did: str):
    try:
        return accounts.by_device(did)
    except Exception as e:                    # CSDL tạm lỗi → coi như chưa có tài khoản, không làm sập trang
        print(f"[Account] ⚠️ Không đọc được tài khoản: {type(e).__name__}")
        return None


_ID_ALPHABET = "abcdefhjkmnprstuvwxyz23456789"       # bỏ i, l, o, 0, 1, g, q cho dễ đọc (g/q dễ nhầm trên màn hình)


def new_auto_device() -> Device:
    """Máy mới tự nhận: mã dạng 'may-7k3q' (dễ đọc, dễ gõ vào firmware ESP32)."""
    while True:
        did = "may-" + "".join(_ID_ALPHABET[b % len(_ID_ALPHABET)] for b in os.urandom(4))
        with lock:
            if did not in devices:
                dev = devices[did] = Device(did)
                dev.auto = True
                return dev


def make_session(dev: Device, cid: str, seconds: int | None = None) -> str:
    """
    Cookie = mã_máy|client_id|hạn|băm_PIN|chữ_ký. Mang theo băm PIN (đã ký) để sau khi Render
    khởi động lại (mất bộ nhớ) vẫn khôi phục được máy từ trình duyệt đã đăng nhập.
    """
    exp = int(time.time()) + (seconds or SESSION_SECONDS)
    ph = dev.effective_pin_hash
    return f"{dev.id}|{cid}|{exp}|{ph}|{_sign(dev.id, cid, exp, ph)}"


def set_session_cookie(resp, req: Request, dev: Device, cid: str):
    seconds = AUTO_SESSION_SECONDS
    resp.set_cookie(COOKIE, make_session(dev, cid, seconds), max_age=seconds, httponly=True,
                    secure=req.url.scheme == "https" or req.headers.get("x-forwarded-proto") == "https",
                    samesite="lax", path="/")


def session_from_request(request: Request):
    """Trả về (Device, client_id) hoặc (None, None)."""
    parts = request.cookies.get(COOKIE, "").split("|")
    if len(parts) != 5 or not parts[2].isdigit() or not re.fullmatch(r"[0-9a-f]{64}", parts[3]):
        return None, None
    did, cid, exp, ph, sig = parts[0], parts[1], int(parts[2]), parts[3], parts[4]
    if exp < time.time() or not hmac.compare_digest(sig, _sign(did, cid, exp, ph)):
        return None, None
    with lock:
        dev = devices.get(did)
        unclaimed = dev is None or dev.effective_pin_hash is None
    acct = _account_of(did) if unclaimed else None   # chỉ đọc CSDL khi máy vừa được khôi phục (hiếm)
    with lock:
        dev = devices.get(did)
        if dev is None:                      # Render vừa khởi động lại → khôi phục máy từ cookie hợp lệ
            dev = devices[did] = Device(did)
            dev.cam_owner = cid
        if dev.effective_pin_hash is None:
            # Chưa ai nhận máy này: vừa tạo ở trên, HOẶC ESP32 (4 s/tin) đã gửi /api/sensor trước khi trình
            # duyệt quay lại sau khi Render khởi động lại. Cookie đã ký đúng → trả lại quyền cho trình duyệt.
            # Máy có tài khoản: lấy dấu từ CSDL (cookie của mật khẩu cũ không mở được máy).
            if acct is not None:
                bind_account(dev, acct)
            elif ph.startswith(ACCT_PREFIX):
                return None, None            # cookie của tài khoản nhưng CSDL không còn tài khoản → đăng nhập lại
            elif hmac.compare_digest(ph, auto_marker(did)):
                dev.auto = True
            else:
                dev.pin_hash = ph
            if dev.cam_owner is None:
                dev.cam_owner = cid
    if dev.effective_pin_hash != ph:         # PIN đã đổi → phiên cũ hết hiệu lực
        return None, None
    return dev, cid


def device_from_session(request: Request):
    return session_from_request(request)[0]


def require_device(request: Request) -> Device:
    dev, cid = session_from_request(request)
    if dev is None:
        raise HTTPException(401, "Chưa đăng nhập hoặc phiên đã hết hạn")
    request.state.device = dev
    request.state.client_id = cid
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


async def _track_presence(user_id: str, person: bool, score, is_bad: bool, now: float):
    """Thời gian ngồi + điểm theo ngày cho báo cáo tuần (gom trong bộ nhớ, ghi CSDL mỗi phút)."""
    try:
        await asyncio.to_thread(learning.presence.add, user_id, person, score, is_bad, now)
    except Exception as e:
        print(f"[Learning] ⚠️ {type(e).__name__}")


# ── Hẹn giờ & xử lý action của FSM ───────────────────────────────────────────
def _log_alert(dev_id: str, types: list, score: int, reason: str):
    try:
        posture_memory.log_posture_errors(list(types or ["DEFAULT"]), int(score), reason, dev_id)
    except Exception as e:
        print(f"[Memory] ⚠️ {e}")


def _handle_actions(dev: Device, actions, score=None, buzz=True):
    """
    Action từ FSM của máy (camera trình duyệt) hoặc từ cảm biến (chế độ 1, buzz=False vì ESP32 tự bíp): ghi nhớ cảnh báo, báo ESP32 bíp, báo trình duyệt đọc.
    warning (điểm thấp 3 giây) đi CÙNG đường với alert; encourage chỉ đọc (không bíp, không ghi lỗi);
    alert quiet (đợt đã được nhắc) chỉ ghi nhớ, không bíp / đọc lại.
    """
    for a in actions or []:
        if a.kind not in ("alert", "timer_alert", "warning", "encourage"):
            continue
        sc = int(dev.engine.stats["last_metrics"].get("posture_score", 100) if score is None else score)
        msg = a.message or {}
        if not a.quiet:
            with lock:
                dev.buzz_pending = dev.buzz_pending or (buzz and a.kind != "encourage")
                dev.alert_seq += 1
                dev.last_alert = {"seq": dev.alert_seq, "kind": a.kind, "types": list(a.alerts or []),
                                  "reason": a.reason, "ts": time.time(), "code": msg.get("code", ""),
                                  "text": msg.get("text", ""), "speech": msg.get("speech", "")}
            print(f"🔔 Máy {dev.id}: {a.kind} {msg.get('code', '')}")
        if a.kind in ("alert", "warning") and not a.quiet:
            if dev.session is not None:
                dev.session.alert(time.time(), msg.get("text") or a.reason)
            threading.Thread(target=_log_alert, args=(dev.id, a.alerts, sc, msg.get("text") or a.reason),
                             daemon=True).start()


def _uses_browser(dev: Device) -> bool:
    """Xem Device.uses_browser: PC Mini giữ webcam → False; trình duyệt giữ camera / không có PC Mini → True."""
    return dev.uses_browser()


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
            print(f"[Timer] ⏰ Máy {dev.id}: hết giờ")
            try:
                _timer_expired(dev)
            except Exception as e:                   # luồng hẹn giờ không được chết vì một máy lỗi
                print(f"[Timer] ⚠️ {type(e).__name__}: {e}")
        with lock:
            checking = [d for d in devices.values() if d.break_check is not None]
        for dev in checking:
            try:
                _break_tick(dev)
            except Exception as e:
                print(f"[Timer] ⚠️ {type(e).__name__}: {e}")
        _purge_idle_auto()
        time.sleep(1.0)


def _say(dev: Device, text: str):
    _handle_actions(dev, [Action("timer_alert", reason=text, message={"code": "BREAK", "text": text, "speech": text})])


def _timer_expired(dev: Device):
    """Hết giờ: chốt kết quả phiên học rồi kiểm tra còn ai ngồi không — còn ngồi thì nhắc nghỉ giải lao."""
    _finish_session(dev)
    if dev.mode != HARDWARE and not _uses_browser(dev):
        _queue(dev, "timer_expired")                 # PC Mini (cách cũ) tự kiểm tra bằng camera của nó
        return
    _say(dev, "Hết giờ làm việc rồi.")
    with lock:
        dev.break_check = sessions.BreakCheck(time.time())
    if dev.mode == SOFTWARE and not dev.engine.fsm.camera_active:
        dev.break_cam = True                         # chế độ 2 mà camera đang tắt → mở tạm để kiểm tra
        _handle_actions(dev, dev.engine.fsm.camera_on_request())


BREAK_LINES = ("Bạn vẫn đang ngồi, đứng dậy nghỉ giải lao vài phút nhé.",
               "Bạn vẫn chưa nghỉ. Đứng lên vươn vai, đi lại một chút nhé.",
               "Mắt và lưng cần nghỉ rồi, bạn rời bàn vài phút nhé.")


def _break_tick(dev: Device, now: float | None = None):
    """Mỗi giây sau khi hết giờ: còn ngồi → nhắc nghỉ (mỗi phút một lần, tối đa 5); đã đứng dậy → thôi."""
    bc = dev.break_check
    if bc is None:
        return
    r = bc.tick(time.time() if now is None else now, dev.seen_at, dev.observed_at)
    if r == "remind":
        _say(dev, BREAK_LINES[(bc.reminders - 1) % len(BREAK_LINES)])
    elif r == "unknown":
        _say(dev, "Nếu bạn vẫn đang ngồi thì đứng dậy nghỉ giải lao nhé.")
    if r in bc.DONE:
        _end_break(dev)


def _end_break(dev: Device):
    with lock:
        dev.break_check, opened, dev.break_cam = None, dev.break_cam, False
    if opened:
        _handle_actions(dev, dev.engine.camera_off())


def _finish_session(dev: Device):
    with lock:
        tracker, dev.session = dev.session, None
    if tracker is None:
        return
    try:
        sid = sessions.save(dev.id, tracker.summary())
        if sid is not None:
            dev.last_session_id = sid
    except Exception as e:
        print(f"[Session] ⚠️ Không lưu được phiên: {type(e).__name__}")


def _observe(dev: Device, now: float, person: bool, score, bad: bool, attention: bool, labels, max_gap: float = 2.0):
    """Một lần quan sát (khung camera / tin cảm biến): cho kiểm tra hết giờ và kết quả phiên học."""
    dev.observed_at = now
    if person:
        dev.seen_at = now
    if dev.session is not None:
        dev.session.add(now, person, score, bad, attention, labels, max_gap)


def _error_labels(codes) -> list[str]:
    return [posture_memory.VIETNAMESE_ERROR_NAMES.get(c, "sai tư thế khác") for c in codes or ()]


def _purge_idle_auto(now: float | None = None):
    """
    Máy tự nhận (chưa PIN) không hoạt động 1 giờ → bỏ khỏi RAM để bot/người qua đường không làm đầy bộ nhớ.
    Không mất gì: trình duyệt của máy đó mở lại là cookie khôi phục máy y nguyên mã cũ.
    """
    now = now or time.time()
    with lock:
        for did in [d.id for d in devices.values()
                    if d.auto and not d.has_pin and d.timer is None and d.break_check is None and not d.engine.fsm.camera_active
                    and now - max(d.created_at, d.last_pose_post, d.sensor_seen, d.last_seen) > AUTO_IDLE_PURGE]:
            del devices[did]


@app.on_event("startup")
def _startup():
    posture_memory.init_db()
    learning.init_db()
    threading.Thread(target=_timer_loop, daemon=True, name="timer").start()
    if not DEVICE_TOKEN:
        print("⚠️  Chưa đặt DEVICE_TOKEN — ESP32 (và PC Mini nếu dùng) sẽ bị từ chối.")
    global mqtt
    mqtt = mqtt_bridge.start_bridge(DEVICE_TOKEN, _mqtt_sensor)
    print("☁️  PostureGuard CLOUD SERVER đã khởi động")


# ── Trạng thái của một máy ───────────────────────────────────────────────────
def snapshot(dev: Device) -> dict:
    now = time.time()
    browser = _uses_browser(dev)
    if browser:
        s = dev.engine.snapshot()
    with lock:
        online = dev.online(now)
        if not browser:
            s = dict(dev.stats or {})
            if not online:                         # PC Mini tắt → không hiện số liệu cũ như đang chạy
                s.update(camera_active=False, last_status="WAITING", last_reason="PC Mini đang tắt",
                         bad_duration_sec=0.0, warning_active=False, posture_stage=None)
        s["edge_online"] = online
        s["pc_mini_camera"] = dev.pc_mini_camera(now)
        s["camera_source"] = "browser" if browser else "pc-mini"
        s["camera_owner"] = dev.cam_owner
        s["camera_owner_live"] = dev.owner_live(now)
        s["alert"] = dev.last_alert
        s["timer_active"] = dev.timer is not None
        s["session"] = {"active": dev.session is not None, "last_id": dev.last_session_id}
        s["break_check"] = None if dev.break_check is None else {"reminders": dev.break_check.reminders}
        s["timer_remaining"] = max(0, int((dev.timer - datetime.now()).total_seconds())) if dev.timer else 0
        s["voice_enabled"] = dev.voice_on
        s["device"] = {"id": dev.id, "hostname": dev.hostname, "lan_ip": dev.lan_ip}
        sd, fresh, source = dev.sensor, dev.sensor_fresh(now), dev.sensor_source
        s["system_mode"] = dev.mode                    # khoá mới: None = chưa chọn
        s["manual_mode"] = dev.mode == SOFTWARE        # khoá cũ: "thủ công" = camera do người dùng bật
    s["hardware"] = dev.hw.snapshot(now)
    if dev.session is not None:
        s["session"].update(dev.session.summary(now))
    if sd and fresh:
        s["sensor"] = {"connected": True, "port": source, "status": sd.get("status", "UNKNOWN"),
                       "distance_cm": int(sd.get("distance_cm", -1)), "score": int(sd.get("score", 100)),
                       "ir_left": int(sd.get("ir_left", 0)), "ir_right": int(sd.get("ir_right", 0)),
                       "stale": False}
    elif not (not browser and online and s.get("sensor", {}).get("connected")):
        s["sensor"] = {"connected": False, "port": None, "status": "DISCONNECTED", "distance_cm": -1,
                       "score": 100, "ir_left": 0, "ir_right": 0, "stale": True}
    return s


def _dev(req: Request) -> Device:
    return getattr(req.state, "device", None) or require_device(req)


def _chat_context(req: Request) -> dict:
    s = snapshot(_dev(req))
    if s["system_mode"] == HARDWARE:             # chế độ 1: trợ lý nói theo cảm biến, không theo camera
        hw, sd = s["hardware"], s["sensor"]
        return {"posture_score": sd["score"], "status": "BAD_POSTURE" if hw["bad_hold_sec"] > 0 else
                ("GOOD_POSTURE" if sd["connected"] else "WAITING"), "reason": hw["text"],
                "camera_active": False, "manual_mode": False, "system_mode": HARDWARE}
    return {"posture_score": s["last_metrics"].get("posture_score", 100), "status": s["last_status"],
            "reason": s["last_reason"], "camera_active": s["camera_active"], "manual_mode": s["manual_mode"],
            "system_mode": s["system_mode"]}


def _start_timer(dev: Device, minutes: int) -> datetime:
    minutes = max(1, min(1440, int(minutes)))
    _stop_timer(dev)                                 # đang chạy phiên khác → chốt phiên đó trước
    with lock:
        dev.timer = datetime.now() + timedelta(minutes=minutes)
        dev.session = sessions.SessionTracker(minutes)
        return dev.timer


def _stop_timer(dev: Device):
    """Dừng hẹn giờ / dừng nhắc nghỉ, chốt kết quả phiên học đang chạy."""
    with lock:
        dev.timer = None
    _end_break(dev)
    _finish_session(dev)


def _camera_cmd(dev: Device, cmd: str):
    """Bật/tắt cam: camera trình duyệt → FSM trên Render; PC Mini (cách cũ) → hàng lệnh."""
    if cmd == "camera_on":
        _set_mode(dev, SOFTWARE)                 # bật camera = dùng chế độ 2
        dev.break_cam = False                    # người dùng tự bật → kiểm tra hết giờ không được tắt hộ
    if not _uses_browser(dev):
        _queue(dev, cmd)
    elif cmd == "camera_on":
        _handle_actions(dev, dev.engine.camera_on())
    else:
        _handle_actions(dev, dev.engine.camera_off())


def _set_mode(dev: Device, mode: str):
    """Đổi chế độ 1 (phần cứng) / 2 (phần mềm). Vào chế độ 1 là tắt hẳn camera; báo ESP32 ngay nếu đang nối."""
    with lock:
        if dev.mode == mode:
            return
        dev.mode = mode
    dev.hw.reset()
    if mode == HARDWARE:
        _handle_actions(dev, dev.engine.camera_off())
    if dev.online() and (mode == HARDWARE or not _uses_browser(dev)):   # PC Mini (cách cũ) đang chạy
        _queue(dev, "set_hardware" if mode == HARDWARE else "set_manual")
    if mqtt is not None and dev.sensor_fresh():
        mqtt.push_mode(dev.id, "manual" if _is_manual(dev) else "auto")
    print(f"[Mode] Máy {dev.id}: chế độ {'1 phần cứng' if mode == HARDWARE else '2 phần mềm'}")


def _apply_voice_action(req: Request, action: str, data: dict):
    dev = _dev(req)
    if action in ("camera_on", "camera_off", "set_manual", "set_auto"):
        if action == "camera_on" and _uses_browser(dev):
            dev.cam_owner = getattr(req.state, "client_id", None) or dev.cam_owner   # nói ở máy nào, bật cam máy đó
        if action in ("set_manual", "set_auto"):
            _set_mode(dev, SOFTWARE if action == "set_manual" else HARDWARE)
        else:
            _camera_cmd(dev, action)
    elif action == "reset_arduino":
        _queue(dev, action)
        dev.reset_pending = True
    elif action == "start_timer":
        _start_timer(dev, int(data.get("minutes", 30)))
    elif action == "stop_timer":
        _stop_timer(dev)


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
        if info.get("camera_host") is True:
            dev.edge_camera_at = now          # PC Mini giữ webcam → trình duyệt chỉ xem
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
    if (dev.mode == HARDWARE or (dev.mode == SOFTWARE and not _uses_browser(dev))) \
            and stats.get("manual_mode") is False and not stats.get("hardware_only"):
        # PC Mini vừa khởi động lại, còn ở chế độ tự động kiểu cũ → nhắc lại chế độ đã chọn
        cmds.append({"cmd": "set_hardware" if dev.mode == HARDWARE else "set_manual", "ts": now})
    edge_sensor = stats.get("sensor") or {}
    if dev.mode == HARDWARE:
        if edge_sensor.get("connected") and not sd:
            await asyncio.to_thread(_feed_sensor, dev, edge_sensor)
    else:
        st = str(stats.get("last_status") or "")
        _observe(dev, now, st in ("GOOD_POSTURE", "BAD_POSTURE"), (stats.get("last_metrics") or {}).get("posture_score"),
                 st == "BAD_POSTURE", stats.get("posture_stage") in ("attention", "alert"), [])
        await _track_presence(dev.id, st in ("GOOD_POSTURE", "BAD_POSTURE"),
                              (stats.get("last_metrics") or {}).get("posture_score"), st == "BAD_POSTURE", now)
    for a in body.get("alerts") or []:
        if not isinstance(a, dict):
            continue
        kind = a.get("kind") or "alert"               # edge_client cũ không gửi kind → coi là cảnh báo
        _announce_edge_alert(dev, a, kind)
        if kind not in ("alert", "warning"):
            continue                                  # hết giờ / động viên: chỉ đọc, không ghi lỗi tư thế
        try:
            await asyncio.to_thread(posture_memory.log_posture_errors,
                                    list(a.get("types") or ["DEFAULT"]), int(a.get("score", 100)),
                                    a.get("reason"), dev.id)
        except Exception as e:
            print(f"[Memory] ⚠️ {e}")
    return {"ok": True, "device_id": dev.id, "viewers": dev.viewers(), "commands": cmds,
            "sensor": sd, "sensor_ts": sensor_ts, "has_pin": bool(dev.effective_pin_hash)}


EDGE_ALERT_KINDS = ("alert", "warning", "timer_alert", "encourage")


def _announce_edge_alert(dev: Device, a: dict, kind: str):
    """
    Lần nhắc từ PC Mini → dev.last_alert (seq mới) để MỌI trình duyệt đang mở đọc giọng nói, y như camera
    trình duyệt (_handle_actions). Không bíp thêm: ESP32 đã bíp theo total_alerts tăng.
    """
    if kind not in EDGE_ALERT_KINDS:
        return
    text = str(a.get("text") or "")[:300]
    with lock:
        dev.alert_seq += 1
        dev.last_alert = {"seq": dev.alert_seq, "kind": kind, "types": [str(t)[:40] for t in (a.get("types") or [])][:10],
                          "reason": str(a.get("reason") or "")[:300], "ts": time.time(),
                          "code": str(a.get("code") or "")[:60], "text": text, "speech": str(a.get("speech") or "")[:400]}
    if kind in ("alert", "warning") and dev.session is not None:
        dev.session.alert(time.time(), text or a.get("reason") or "")
    print(f"🔔 Máy {dev.id} (PC Mini): {kind} {a.get('code') or ''}")


@app.post("/api/edge/frame")
async def edge_frame(req: Request, dev: Device = Depends(device_auth)):
    jpeg = await req.body()
    if not jpeg.startswith(b"\xff\xd8"):
        raise HTTPException(400, "Không phải ảnh JPEG")
    if len(jpeg) > 600_000:
        raise HTTPException(413, "Ảnh quá lớn")
    with lock:
        dev.frame, dev.frame_ts, dev.frame_id, dev.frame_from = jpeg, time.time(), dev.frame_id + 1, "pc-mini"
    return {"ok": True, "viewers": dev.viewers()}


@app.post("/api/sensor")
async def sensor_push(req: Request, dev: Device = Depends(device_auth)):
    """ESP32 gửi: {"status","score","distance_cm","ir_left","ir_right"}."""
    data = await req.json()
    return {"ok": True, **await asyncio.to_thread(_ingest_sensor, dev, data, "ESP32-WiFi")}


def _ingest_sensor(dev: Device, data: dict, source: str) -> dict:
    """Dùng chung cho HTTP (/api/sensor) và MQTT: lưu số liệu, đếm thời gian sai, lấy lệnh trả về ESP32."""
    with lock:
        dev.sensor, dev.sensor_seen, dev.sensor_source = data, time.time(), source
    _feed_sensor(dev, data)
    manual = _is_manual(dev)
    with lock:
        buzz, dev.buzz_pending = dev.buzz_pending, False
        reset, dev.reset_pending = dev.reset_pending, False
    return {"mode": "manual" if manual else "auto", "buzz": buzz, "reset": reset}


def _mqtt_sensor(device_id: str, data: dict) -> dict:
    """ESP32 gửi qua MQTT (mqtt_bridge.py) — token đã được kiểm tra trong bridge."""
    return _ingest_sensor(get_device(device_id), data, "ESP32-MQTT")


def _is_manual(dev: Device) -> bool:
    """ESP32 có phải im lặng không: chỉ khi đang ở chế độ 2 (camera lo phần nhắc)."""
    return dev.mode == SOFTWARE


SENSOR_MAX_GAP = 6.0          # ESP32 tiết kiệm pin: không đổi trạng thái thì ~5 giây mới gửi một tin


def _feed_sensor(dev: Device, data: dict):
    """
    Chế độ 1 (hoặc chưa chọn): đếm thời gian ngồi sai từ cảm biến, nhắc trên web + ghi nhật ký, cộng vào
    báo cáo tuần. KHÔNG đụng tới camera. Chế độ 2: bỏ qua, camera lo hết.
    """
    if dev.mode == SOFTWARE or (dev.mode is None and dev.online()):
        return
    status = data.get("status")
    try:
        score = float(data["score"])
    except (KeyError, TypeError, ValueError):
        return
    now = time.time()
    ev = dev.hw.update(status, score, now)
    bad = hardware_mode.is_bad(status, score)
    _observe(dev, now, hardware_mode.is_person(status), score, bad, dev.hw.snapshot(now)["stage"] != "ok",
             [hardware_mode.LABELS.get(status, "sai tư thế khác")] if bad else [], SENSOR_MAX_GAP)
    if ev:
        msg = {"code": str(status or ""), "text": ev["text"], "speech": ev["text"]}
        _handle_actions(dev, [Action(ev["kind"], alerts=ev["types"], reason=ev["text"], message=msg)],
                        score=score, buzz=False)
    try:
        learning.presence.add(dev.id, hardware_mode.is_person(status), score,
                              bad, now, max_gap=SENSOR_MAX_GAP)
    except Exception as e:
        print(f"[Learning] ⚠️ {type(e).__name__}")


# ═════════════════════════════════════════════════════════════════════════════
#  ĐĂNG NHẬP
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/login", response_class=HTMLResponse)
def login_page():
    return HTMLResponse(LOGIN_HTML)


@app.post("/api/login")
async def login(req: Request):
    """
    {"machine": tên máy, "pin": PIN, "create": true/false, "client_id": id ngẫu nhiên của trình duyệt}
    • Tên đã có → kiểm tra PIN.   • Tên chưa có → cần create=true (bấm "Tạo máy mới") để tạo.
    Trình duyệt vừa đăng nhập trở thành MÁY GIỮ CAMERA của tên máy đó.
    """
    try:
        data = await req.json()
    except Exception:
        data = {}
    machine = str(data.get("machine", ""))[:64]
    pin = str(data.get("pin", ""))[:32]
    create = bool(data.get("create"))
    cid = str(data.get("client_id") or "")
    cid = cid if re.fullmatch(r"[A-Za-z0-9_-]{8,40}", cid) else new_client_id()
    ip = _client_ip(req)
    with lock:
        ip_fails = _recent(_fails_ip, ip)
        if len(ip_fails) >= MAX_FAIL_PER_IP:
            wait = int(LOGIN_WINDOW - (time.time() - ip_fails[0]))
            return JSONResponse({"success": False, "error": f"Sai quá nhiều lần. Thử lại sau {wait // 60 + 1} phút."},
                                status_code=429)
    if not machine.strip():
        return JSONResponse({"success": False, "error": "Bạn nhập tên máy nhé."}, status_code=400)
    if len(pin) < 4 or len(pin) > 32:
        return JSONResponse({"success": False, "error": "PIN cần từ 4 ký tự trở lên."}, status_code=400)

    dev = find_device(machine)
    if (dev is None or dev.effective_pin_hash is None) and await asyncio.to_thread(_account_of, norm_id(machine)):
        # Máy của một tài khoản (Render vừa khởi động lại, chưa ai mở) → không cho "tạo lại" bằng PIN để chiếm máy
        return JSONResponse({"success": False, "error": "Máy này thuộc một tài khoản — đăng nhập bằng tên đăng nhập "
                                                        "và mật khẩu."}, status_code=401)
    if dev is None or dev.effective_pin_hash is None:
        if not create:
            return JSONResponse({"success": False, "need_create": True,
                                 "error": f"Chưa có máy tên \"{norm_id(machine)}\". Bấm \"Tạo máy mới\" "
                                          "để tạo với PIN vừa nhập."}, status_code=404)
        dev = get_device(machine)
        with lock:
            if dev.effective_pin_hash is None:
                dev.pin_hash = pin_hash(dev.id, pin)
        print(f"[Login] 🆕 Tạo máy {dev.id} từ {ip}")
    else:
        with lock:
            dev_fails = _recent(_fails_dev, dev.id)
            if len(dev_fails) >= MAX_FAIL_PER_DEVICE:
                return JSONResponse({"success": False, "error": "Máy này đang tạm khoá vì bị nhập sai quá nhiều. "
                                                                "Thử lại sau ít phút."}, status_code=429)
    if dev.auto and not dev.has_pin:
        return JSONResponse({"success": False, "error": f"Máy \"{dev.id}\" chưa đặt PIN. Dùng mã liên kết 6 số "
                                                        "từ máy đó, hoặc đặt PIN trong mục Máy này."},
                            status_code=401)
    if not hmac.compare_digest(pin_hash(dev.id, pin), dev.effective_pin_hash):
        with lock:
            _recent(_fails_ip, ip).append(time.time())
            _recent(_fails_dev, dev.id).append(time.time())
        await asyncio.sleep(0.4)                     # làm chậm dò PIN
        msg = "Tên máy này đã có người dùng — sai PIN." if create else "Sai mã PIN."
        return JSONResponse({"success": False, "error": msg}, status_code=401)
    with lock:
        _fails_ip.pop(ip, None)
        dev.take_camera_if_free(cid)                 # đăng nhập máy nào → camera máy đó, trừ khi máy khác đang gửi hình
    resp = JSONResponse({"success": True, "client_id": cid, "device": {"id": dev.id}})
    set_session_cookie(resp, req, dev, cid)
    print(f"[Login] ✅ Đăng nhập máy {dev.id} từ {ip} (giữ camera)")
    return resp


@app.post("/api/logout")
def logout():
    resp = JSONResponse({"success": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


# ── TÀI KHOẢN: đăng ký / đăng nhập bằng tên + mật khẩu (accounts.py) ──────────
async def _json(req: Request) -> dict:
    try:
        data = await req.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _cid_from(data: dict) -> str:
    cid = str(data.get("client_id") or "")
    return cid if re.fullmatch(r"[A-Za-z0-9_-]{8,40}", cid) else new_client_id()


def _db_down():
    return JSONResponse({"success": False, "error": "Máy chủ chưa kết nối được cơ sở dữ liệu, thử lại sau ít phút."},
                        status_code=503)


@app.post("/api/register")
async def register(req: Request):
    """
    {"username", "password", "client_id"} → tạo tài khoản.
    Trình duyệt đang mở một máy CHƯA có tài khoản (máy tự nhận cũ, máy đặt PIN) → tài khoản nhận luôn máy đó
    (giữ nguyên mã máy nên ESP32 không phải nạp lại). Không có → tạo máy mới "may-xxxx".
    """
    data = await _json(req)
    username = accounts.norm_username(str(data.get("username", ""))[:64])
    password = str(data.get("password", ""))[:200]
    err = accounts.check_username(username) or accounts.check_password(password)
    if err:
        return JSONResponse({"success": False, "error": err}, status_code=400)
    ip = _client_ip(req)
    dev, cid = session_from_request(req)
    claim = dev is not None and not dev.account
    if not claim:
        with lock:
            made = _auto_by_ip.setdefault(ip, deque())
            while made and made[0] < time.time() - 3600:
                made.popleft()
            if len(made) >= MAX_AUTO_PER_IP_HOUR:
                return JSONResponse({"success": False, "error": "Mạng này vừa tạo quá nhiều tài khoản. Thử lại sau 1 giờ."},
                                    status_code=429)
            made.append(time.time())
        for _ in range(5):                              # mã máy mới không được trùng máy của tài khoản khác (CSDL)
            dev = new_auto_device()
            if await asyncio.to_thread(_account_of, dev.id) is None:
                break
            with lock:
                devices.pop(dev.id, None)
        cid = _cid_from(data)
    try:
        acct, err = await asyncio.to_thread(accounts.create, username, password, dev.id)
    except Exception as e:
        print(f"[Account] ⚠️ Lỗi tạo tài khoản: {type(e).__name__}")
        acct, err = None, None
    if acct is None:
        if not claim:
            with lock:
                devices.pop(dev.id, None)
        return JSONResponse({"success": False, "error": err}, status_code=409) if err else _db_down()
    with lock:
        bind_account(dev, acct)
        dev.cam_owner = cid
    resp = JSONResponse({"success": True, "client_id": cid, "account": acct["username"], "device": {"id": dev.id}})
    set_session_cookie(resp, req, dev, cid)
    print(f"[Account] 🆕 Tài khoản mới gắn máy {dev.id} từ {ip}")
    return resp


@app.post("/api/account/login")
async def account_login(req: Request):
    """{"username", "password", "client_id"} → vào máy của tài khoản; trình duyệt này giữ camera."""
    data = await _json(req)
    username = accounts.norm_username(str(data.get("username", ""))[:64])
    password = str(data.get("password", ""))[:200]
    cid = _cid_from(data)
    ip = _client_ip(req)
    if not username or not password:
        return JSONResponse({"success": False, "error": "Bạn nhập tên đăng nhập và mật khẩu nhé."}, status_code=400)
    with lock:
        ip_fails = _recent(_fails_ip, ip)
        user_fails = _recent(_fails_dev, "acct:" + username)
        if len(ip_fails) >= MAX_FAIL_PER_IP or len(user_fails) >= MAX_FAIL_PER_DEVICE:
            return JSONResponse({"success": False, "error": "Sai quá nhiều lần. Thử lại sau ít phút."}, status_code=429)
    try:
        acct = await asyncio.to_thread(accounts.verify, username, password)
    except Exception as e:
        print(f"[Account] ⚠️ Lỗi đăng nhập: {type(e).__name__}")
        return _db_down()
    if acct is None:
        with lock:
            _recent(_fails_ip, ip).append(time.time())
            _recent(_fails_dev, "acct:" + username).append(time.time())
        await asyncio.sleep(0.4)
        return JSONResponse({"success": False, "error": "Sai tên đăng nhập hoặc mật khẩu."}, status_code=401)
    dev = get_device(acct["device_id"])
    with lock:
        _fails_ip.pop(ip, None)
        bind_account(dev, acct)
        dev.take_camera_if_free(cid)
    resp = JSONResponse({"success": True, "client_id": cid, "account": acct["username"], "device": {"id": dev.id}})
    set_session_cookie(resp, req, dev, cid)
    print(f"[Account] ✅ Đăng nhập tài khoản, máy {dev.id} từ {ip}")
    return resp


@app.post("/api/account/password")
async def account_password(req: Request, dev: Device = Depends(require_device)):
    """{"old", "new"} → đổi mật khẩu; trình duyệt này giữ đăng nhập, các trình duyệt khác phải đăng nhập lại."""
    if not dev.account:
        return JSONResponse({"success": False, "error": "Máy này chưa có tài khoản."}, status_code=400)
    data = await _json(req)
    old, new = str(data.get("old", ""))[:200], str(data.get("new", ""))[:200]
    ip = _client_ip(req)
    with lock:
        if len(_recent(_fails_ip, ip)) >= MAX_FAIL_PER_IP:
            return JSONResponse({"success": False, "error": "Sai quá nhiều lần. Thử lại sau ít phút."}, status_code=429)
    err = accounts.check_password(new)
    if err:
        return JSONResponse({"success": False, "error": err}, status_code=400)
    try:
        ok = await asyncio.to_thread(accounts.verify, dev.account, old)
        if ok is None:
            with lock:
                _recent(_fails_ip, ip).append(time.time())
            await asyncio.sleep(0.4)
            return JSONResponse({"success": False, "error": "Mật khẩu hiện tại chưa đúng."}, status_code=401)
        acct, err = await asyncio.to_thread(accounts.set_password, dev.account, new)
    except Exception as e:
        print(f"[Account] ⚠️ Lỗi đổi mật khẩu: {type(e).__name__}")
        return _db_down()
    if acct is None:
        return JSONResponse({"success": False, "error": err or "Không đổi được mật khẩu."}, status_code=400)
    with lock:
        bind_account(dev, acct)
    resp = JSONResponse({"success": True})
    set_session_cookie(resp, req, dev, req.state.client_id)
    return resp


# ── MÃ LIÊN KẾT 6 SỐ (thêm điện thoại / máy khác vào cùng máy, quét QR là xong) ──
_links: dict[str, tuple[str, float]] = {}     # mã → (mã_máy, hết_hạn)
_auto_by_ip: dict[str, deque] = {}


def _use_link(code: str, ip: str):
    """Đổi mã liên kết lấy máy (dùng một lần). Trả về (Device, lỗi)."""
    code = re.sub(r"\D", "", code or "")[:6]
    with lock:
        fails = _recent(_fails_ip, ip)
        if len(fails) >= MAX_FAIL_PER_IP:
            return None, "Sai quá nhiều lần. Thử lại sau ít phút."
        entry = _links.pop(code, None) if len(code) == 6 else None
        if entry is None or entry[1] < time.time():
            fails.append(time.time())
            return None, "Mã liên kết sai hoặc đã hết hạn (mã chỉ dùng được 5 phút, một lần)."
        dev = devices.get(entry[0])
    if dev is None:
        return None, "Máy đã hết phiên, hãy tạo mã mới trên máy đó."
    return dev, None


@app.post("/api/link/create")
def link_create(req: Request, dev: Device = Depends(require_device)):
    now = time.time()
    with lock:
        for c in [c for c, (_, exp) in _links.items() if exp < now or _links[c][0] == dev.id]:
            del _links[c]                                    # mỗi máy chỉ một mã còn hiệu lực
        while True:
            code = f"{int.from_bytes(os.urandom(4), 'big') % 1_000_000:06d}"
            if code not in _links:
                break
        _links[code] = (dev.id, now + LINK_TTL)
    base = str(req.base_url).rstrip("/")
    if req.headers.get("x-forwarded-proto") == "https":
        base = base.replace("http://", "https://", 1)
    return {"success": True, "code": code, "expires_in": int(LINK_TTL), "url": f"{base}/?link={code}"}


@app.post("/api/link/use")
async def link_use(req: Request):
    try:
        data = await req.json()
    except Exception:
        data = {}
    dev, err = _use_link(str(data.get("code", "")), _client_ip(req))
    if dev is None:
        await asyncio.sleep(0.4)
        return JSONResponse({"success": False, "error": err}, status_code=401)
    cid = new_client_id()                       # máy được liên kết chỉ XEM; bấm "Dùng camera máy này" để giữ cam
    resp = JSONResponse({"success": True, "client_id": cid, "device": {"id": dev.id}})
    set_session_cookie(resp, req, dev, cid)
    print(f"[Link] 🔗 Liên kết thêm một trình duyệt vào máy {dev.id}")
    return resp


@app.post("/api/device/setup")
async def device_setup(req: Request, dev: Device = Depends(require_device)):
    """Đặt PIN (và tuỳ chọn đổi tên) để đăng nhập lại được khi trình duyệt bị xoá cookie."""
    try:
        data = await req.json()
    except Exception:
        data = {}
    if dev.account:
        return JSONResponse({"success": False, "error": "Máy này đã gắn tài khoản — đổi mật khẩu trong mục Tài khoản."},
                            status_code=409)
    pin = str(data.get("pin", ""))
    if not 4 <= len(pin) <= 32:
        return JSONResponse({"success": False, "error": "PIN cần từ 4 đến 32 ký tự."}, status_code=400)
    new_name = norm_id(data.get("name") or "") if (data.get("name") or "").strip() else dev.id
    with lock:
        if new_name != dev.id:
            if new_name in devices:
                return JSONResponse({"success": False, "error": f"Tên \"{new_name}\" đã có máy khác dùng."},
                                    status_code=409)
            del devices[dev.id]
            dev.id = new_name
            devices[new_name] = dev
        dev.pin_hash = pin_hash(dev.id, pin)
        dev.auto = False
    cid = req.state.client_id
    resp = JSONResponse({"success": True, "device": {"id": dev.id},
                         "note": "Các trình duyệt khác đang mở máy này cần liên kết/đăng nhập lại."})
    set_session_cookie(resp, req, dev, cid)
    return resp


# ═════════════════════════════════════════════════════════════════════════════
#  TRÌNH DUYỆT — TỰ NHẬN MÁY
# ═════════════════════════════════════════════════════════════════════════════
@app.get("/", response_class=HTMLResponse)
def dashboard(req: Request, link: str = ""):
    """
    Phải đăng nhập (bảo vệ số liệu):
      • Cookie của máy có tài khoản hoặc PIN → vào thẳng trang chính.
      • Cookie của máy tự nhận cũ (chưa có gì bảo vệ) → /login?claim=1: đăng ký để giữ nguyên máy đó.
      • ?link=123456 (quét QR từ máy đã đăng nhập) → vào máy đã tạo mã, rồi bỏ mã khỏi địa chỉ.
      • Chưa có gì → /login.
    """
    ip = _client_ip(req)
    if link:
        dev, err = _use_link(link, ip)
        if dev is None:
            return RedirectResponse("/login?err=link", status_code=303)
        resp = RedirectResponse("/", status_code=303)
        set_session_cookie(resp, req, dev, new_client_id())
        return resp
    dev = device_from_session(req)
    if dev is None:
        return RedirectResponse("/login", status_code=303)
    if not dev.secured:
        return RedirectResponse("/login?claim=1", status_code=303)
    return HTMLResponse(DASHBOARD_HTML, headers={"Cache-Control": "no-store"})


# ── ỨNG DỤNG CÀI ĐẶT (PWA): manifest + service worker ở gốc trang để phạm vi là cả trang ──
MANIFEST = {
    "id": "/", "name": "PostureGuard AI", "short_name": "PostureGuard",
    "description": "Giám sát và nhắc nhở tư thế ngồi học — cảm biến ESP32 hoặc camera AI.",
    "lang": "vi", "start_url": "/", "scope": "/", "display": "standalone", "orientation": "any",
    "background_color": "#040c18", "theme_color": "#040c18", "categories": ["health", "education"],
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    "shortcuts": [
        {"name": "Báo cáo", "url": "/#report", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        {"name": "Hẹn giờ học", "url": "/#timer", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
    ],
}


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(MANIFEST, media_type="application/manifest+json", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/sw.js")
def service_worker():
    with open(os.path.join(BASE, "static", "sw.js"), "rb") as f:
        body = f.read()
    return Response(body, media_type="application/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


# ── ỨNG DỤNG ANDROID (APK, Trusted Web Activity): Android xác minh app ↔ trang qua dấu vân tay chứng chỉ ký.
# Dấu vân tay là thông tin CÔNG KHAI (không phải bí mật). Thêm dấu khác qua biến môi trường, cách nhau dấu phẩy.
ANDROID_PACKAGE = "com.postureguard.ai"
ANDROID_CERT_SHA256 = [
    "C6:11:98:C3:0E:6A:AC:1D:EA:25:F5:8A:B7:51:E3:2E:54:01:FD:32:73:29:9E:63:FB:C7:62:7E:B8:3B:F5:0D",  # khoá chính
    "14:D5:37:D4:F0:E3:D7:A8:11:66:85:91:B6:FF:61:E5:07:09:20:A2:46:9B:86:6B:7C:FF:29:05:C6:AE:B8:FD",  # khoá tạm của v1.0.0
]
ANDROID_CERT_SHA256 += [s.strip().upper() for s in os.getenv("ANDROID_CERT_SHA256", "").split(",") if s.strip()]


@app.get("/.well-known/assetlinks.json")
def asset_links():
    return JSONResponse([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": ANDROID_PACKAGE,
                   "sha256_cert_fingerprints": ANDROID_CERT_SHA256},
    }], headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/health")
def health():
    """Công khai cho UptimeRobot — không lộ danh sách máy."""
    now = time.time()
    with lock:
        online = sum(d.online(now) for d in devices.values())
        sensors = sum(d.sensor_fresh(now) for d in devices.values())
    return {"status": "ok", "edge_online": online > 0, "sensor_online": sensors > 0,
            "devices_online": online, "mqtt_connected": bool(mqtt and mqtt.connected),
            # sqlite trên Render = ổ tạm, tài khoản + lịch sử mất mỗi lần khởi động lại → cần DATABASE_URL (Neon)
            "storage": accounts.storage.backend_name(),
            "time": datetime.now().isoformat(timespec="seconds")}


@app.get("/api/me")
def me(req: Request, dev: Device = Depends(require_device)):
    cid = req.state.client_id
    return {"id": dev.id, "client_id": cid, "camera_owner": dev.cam_owner == cid, "online": dev.online(),
            "auto": dev.auto, "has_pin": dev.has_pin, "account": dev.account}


# ── CAMERA CỦA TRÌNH DUYỆT ───────────────────────────────────────────────────
POSE_MIN_INTERVAL = 0.08      # tối đa ~12 khung/giây mỗi máy


@app.post("/api/browser/pose")
async def browser_pose(req: Request, dev: Device = Depends(require_device)):
    """
    Trình duyệt giữ camera gửi 17 điểm COCO: {"kp": [[x,y,c]×17] hoặc null, "w": rộng, "h": cao}.
    Trả về điểm, lỗi, trạng thái hiệu chuẩn, và camera còn cần bật không (FSM có thể tự tắt).
    """
    cid = req.state.client_id
    if dev.pc_mini_camera():
        return _pc_mini_refusal()
    if dev.cam_owner != cid:
        return JSONResponse({"success": False, "owner": False,
                             "error": "Camera đang được giữ ở máy khác"}, status_code=409)
    now = time.time()
    if now - dev.last_pose_post < POSE_MIN_INTERVAL:
        return JSONResponse({"success": False, "throttled": True}, status_code=429)
    dev.last_pose_post = now
    try:
        body = await req.json()
        kp, w, h = validate_keypoints(body.get("kp"), body.get("w", 640), body.get("h", 480))
    except (ValueError, TypeError, AttributeError) as e:
        raise HTTPException(400, f"Dữ liệu tư thế không hợp lệ: {e}")
    result, actions = dev.engine.process_pose(kp, w, h, now=now)
    _handle_actions(dev, actions)
    if dev.mode != HARDWARE:
        _observe(dev, now, bool(result.get("person")), result.get("score"), bool(result.get("is_bad")),
                 dev.engine.fsm.warnings.stage(now) != "ok", _error_labels(result.get("alerts")))
        await _track_presence(dev.id, bool(result.get("person")), result.get("score"), bool(result.get("is_bad")), now)
    result.update(success=True, owner=True, camera_active=dev.engine.fsm.camera_active, viewers=dev.viewers())
    return result


def _pc_mini_refusal():
    return JSONResponse({"success": False, "owner": False, "source": "pc-mini",
                         "error": "Máy này dùng webcam của PC Mini — thiết bị khác chỉ xem"}, status_code=409)


@app.post("/api/camera/claim")
def camera_claim(req: Request, dev: Device = Depends(require_device)):
    """"Dùng camera máy này": chuyển quyền giữ camera sang trình duyệt đang bấm."""
    if dev.pc_mini_camera():
        return _pc_mini_refusal()
    dev.cam_owner = req.state.client_id
    return {"success": True, "camera_owner": True}


@app.get("/api/stats")
def stats(dev: Device = Depends(require_device)):
    return snapshot(dev)


@app.get("/api/events")
async def events(request: Request, dev: Device = Depends(require_device)):
    return sse_response(request, lambda: snapshot(dev))


def _current_jpeg(dev: Device) -> tuple[bytes, int]:
    """Ảnh mới nhất từ máy giữ camera (trình duyệt) hoặc PC Mini; quá 3 giây không có ảnh → standby."""
    with lock:
        fresh = time.time() - dev.frame_ts < FRAME_TIMEOUT
        return (dev.frame, dev.frame_id) if fresh else (STANDBY_JPEG, -1)


BROWSER_FRAME_MAX = 300_000      # ảnh nhỏ (~480px, JPEG 0,6) thường 20–40 KB
BROWSER_FRAME_MIN_INTERVAL = 0.12


@app.post("/api/browser/frame")
async def browser_frame(req: Request, dev: Device = Depends(require_device)):
    """
    Máy giữ camera gửi ảnh JPEG (đã vẽ skeleton) cho các thiết bị khác đang xem.
    Trình duyệt CHỈ gửi khi phản hồi báo viewers > 0 → không ai xem thì video không rời máy.
    """
    if dev.pc_mini_camera():
        return _pc_mini_refusal()
    if dev.cam_owner != req.state.client_id:
        return JSONResponse({"success": False, "owner": False}, status_code=409)
    now = time.time()
    if now - dev.frame_ts < BROWSER_FRAME_MIN_INTERVAL and dev.frame_from == "browser":
        return JSONResponse({"success": False, "throttled": True, "viewers": dev.viewers()}, status_code=429)
    jpeg = await req.body()
    if not jpeg.startswith(b"\xff\xd8"):
        raise HTTPException(400, "Không phải ảnh JPEG")
    if len(jpeg) > BROWSER_FRAME_MAX:
        raise HTTPException(413, "Ảnh quá lớn")
    with lock:
        dev.frame, dev.frame_ts, dev.frame_id, dev.frame_from = jpeg, now, dev.frame_id + 1, "browser"
    return {"success": True, "viewers": dev.viewers()}


MJPEG_POLL = 0.03               # kiểm tra khung mới mỗi 30 ms → khung vừa tới là gửi ngay (bớt trễ)


async def _mjpeg(request: Request, dev: Device, cid):
    last, sent_at = None, 0.0
    min_gap = 1.0 / max(1.0, STREAM_FPS)        # vẫn giới hạn tối đa STREAM_FPS khung/giây mỗi người xem
    while not await request.is_disconnected():
        dev.watch(cid)
        jpeg, fid = _current_jpeg(dev)
        key = (fid, len(jpeg))
        now = time.time()
        if key != last and now - sent_at >= min_gap:
            last, sent_at = key, now
            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode()
                   + b"\r\n\r\n" + jpeg + b"\r\n")
        await asyncio.sleep(MJPEG_POLL)


@app.get("/video_feed")
async def video_feed(request: Request, dev: Device = Depends(require_device)):
    return StreamingResponse(_mjpeg(request, dev, request.state.client_id),
                             media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache"})


@app.get("/api/current_frame")
def current_frame(req: Request, since: int | None = None, dev: Device = Depends(require_device)):
    """?since=<id khung trước>: khung chưa đổi → 204 (standby luôn có id −1)."""
    dev.watch(req.state.client_id)
    jpeg, fid = _current_jpeg(dev)
    headers = {"Cache-Control": "no-store", "X-Frame-Id": str(fid)}
    if since is not None and since == fid:
        return Response(status_code=204, headers=headers)
    return Response(jpeg, media_type="image/jpeg", headers=headers)


# ── Điều khiển (giữ đường dẫn & JSON y như bản local) ────────────────────────
@app.post("/api/camera/on")
def camera_on(req: Request, dev: Device = Depends(require_device)):
    if _uses_browser(dev):
        dev.take_camera_if_free(req.state.client_id)   # bấm bật cam ở máy nào → camera máy đó (trừ khi máy khác đang gửi hình)
    _camera_cmd(dev, "camera_on")
    return {"success": True, "camera_active": True, "manual_mode": True,
            "camera_source": "browser" if _uses_browser(dev) else "pc-mini"}


@app.post("/api/camera/off")
def camera_off(dev: Device = Depends(require_device)):
    _camera_cmd(dev, "camera_off")
    return {"success": True, "camera_active": False, "manual_mode": snapshot(dev)["manual_mode"]}


@app.post("/api/mode")
async def set_mode(req: Request, dev: Device = Depends(require_device)):
    """{"mode": "hardware" | "software"} — chọn chế độ 1 (ESP32 + cảm biến) hoặc 2 (camera + AI)."""
    try:
        mode = (await req.json()).get("mode")
    except Exception:
        mode = None
    if mode not in hardware_mode.MODES:
        raise HTTPException(400, "Chế độ phải là hardware hoặc software")
    _set_mode(dev, mode)
    return {"success": True, "mode": dev.mode, "camera_active": snapshot(dev).get("camera_active", False)}


@app.post("/api/camera/manual/toggle")
def toggle_manual(dev: Device = Depends(require_device)):
    """Đường dẫn cũ, client cũ còn dùng: "thủ công" = chế độ 2, "tự động" = chế độ 1."""
    manual = dev.mode != SOFTWARE
    _set_mode(dev, SOFTWARE if manual else HARDWARE)
    return {"manual_mode": manual, "camera_active": snapshot(dev)["camera_active"]}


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
    _stop_timer(dev)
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
    dev.engine.update_settings(clean)
    _queue(dev, "settings", settings=clean)
    return {"success": True, "settings": dict(dev.engine.settings if _uses_browser(dev) else dev.settings)}


@app.post("/api/voice/toggle")
def toggle_voice(dev: Device = Depends(require_device)):
    dev.voice_on = not dev.voice_on
    _queue(dev, "voice", enabled=dev.voice_on)
    return {"voice_enabled": dev.voice_on}


@app.post("/api/calibrate")
def calibrate(dev: Device = Depends(require_device)):
    dev.engine.recalibrate()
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
