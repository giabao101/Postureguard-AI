"""
deeptutor_client.py — Gọi DeepTutor (https://github.com/HKUDS/DeepTutor) làm trợ lý gia sư
═══════════════════════════════════════════════════════════════════════════
DeepTutor là ứng dụng riêng (Docker, cổng backend 8001), KHÔNG chạy trên Render gói Free. Module này
nói chuyện với backend của nó qua WebSocket "turn protocol" 2.0 (deeptutor/api/routers/unified_ws.py):

  → {"type": "start_turn", "protocol_version": "2.0", "content": "...", "capability": "chat",
     "language": "vi", "session_id": "<phiên DeepTutor, bỏ trống ở câu đầu>"}
  ← các sự kiện {"type": "session" | "content" | "thinking" | "tool_call" | ... | "result" |
     "wait_for_input" | "done" | "error", "content": "...", "session_id": "...", ...}
  ← {"type": "protocol_error", "error_code": "...", "message": "..."} khi lệnh bị từ chối

Câu trả lời = nội dung sự kiện "result" (nếu có), nếu không thì nối các đoạn "content".
Mỗi phiên chat của web (session_id của PostureGuard) gắn với MỘT phiên DeepTutor → hỏi tiếp vẫn nhớ.

Cấu hình (.env / biến môi trường Render, KHÔNG hardcode):
  DEEPTUTOR_URL       https://<máy chủ>/pg (bộ cài deploy/deeptutor: Caddy mở /pg/ws khi có khoá)
                      hoặc http://127.0.0.1:8001 (cùng máy) — trống = tắt, chỉ dùng Groq
  DEEPTUTOR_KEY       khoá bí mật gửi trong header X-PostureGuard-Key (Caddy chặn nếu sai/thiếu)
  DEEPTUTOR_TOKEN     tuỳ chọn: token đăng nhập khi DeepTutor bật xác thực (gửi ?token=)
  DEEPTUTOR_WEB_URL   địa chỉ giao diện DeepTutor đầy đủ (nút "Gia sư DeepTutor" trên dashboard)
  DEEPTUTOR_VOICE     1 = giọng nói cũng hỏi DeepTutor (mặc định 0: giọng nói dùng Groq cho nhanh)
  DEEPTUTOR_TIMEOUT   giây chờ câu trả lời chat (mặc định 60); giọng nói dùng DEEPTUTOR_VOICE_TIMEOUT (25)
  DEEPTUTOR_CAPABILITY mặc định "chat"
Không log nội dung câu hỏi / câu trả lời ở mức INFO.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections import OrderedDict
from urllib.parse import urlencode, urlsplit, urlunsplit

PROTOCOL_VERSION = "2.0"


class DeepTutorError(RuntimeError):
    """DeepTutor không trả lời được (tắt, sai địa chỉ, quá thời gian, lỗi model…)."""


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def config() -> dict:
    """Đọc cấu hình mỗi lần gọi (đổi biến môi trường không cần khởi động lại khi test)."""
    def num(name, default):
        try:
            return max(3.0, float(_env(name, str(default))))
        except ValueError:
            return float(default)
    return {
        "url": _env("DEEPTUTOR_URL").rstrip("/"),
        "token": _env("DEEPTUTOR_TOKEN"),
        "key": _env("DEEPTUTOR_KEY"),
        "web_url": _env("DEEPTUTOR_WEB_URL").rstrip("/"),
        "voice": _env("DEEPTUTOR_VOICE", "0") in ("1", "true", "yes", "on"),
        "timeout": num("DEEPTUTOR_TIMEOUT", 60),
        "voice_timeout": num("DEEPTUTOR_VOICE_TIMEOUT", 25),
        "capability": _env("DEEPTUTOR_CAPABILITY", "chat") or "chat",
    }


def enabled() -> bool:
    return bool(config()["url"])


def voice_enabled() -> bool:
    """Giọng nói có hỏi DeepTutor không (mặc định KHÔNG: Groq trả lời nhanh hơn nhiều)."""
    cfg = config()
    return bool(cfg["url"]) and cfg["voice"]


def web_url() -> str:
    return config()["web_url"]


def ws_url(base: str, token: str = "") -> str:
    """http(s)://host:8001[/prefix] → ws(s)://host:8001[/prefix]/ws[?token=…]"""
    parts = urlsplit(base if "://" in base else "http://" + base)
    scheme = {"https": "wss", "wss": "wss"}.get(parts.scheme, "ws")
    path = parts.path.rstrip("/")
    if not path.endswith("/ws"):
        path += "/ws"
    query = urlencode({"token": token}) if token else ""
    return urlunsplit((scheme, parts.netloc, path, query, ""))


class _SessionMap:
    """session_id của web → session_id của DeepTutor (LRU 200, hết hạn sau 30 phút không dùng)."""

    def __init__(self, max_items: int = 200, ttl: float = 1800.0):
        self.max_items, self.ttl = max_items, ttl
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            v = self._d.get(key)
            if not v:
                return None
            sid, at = v
            if time.time() - at > self.ttl:
                self._d.pop(key, None)
                return None
            self._d.move_to_end(key)
            return sid

    def set(self, key: str, sid: str):
        with self._lock:
            self._d[key] = (sid, time.time())
            self._d.move_to_end(key)
            while len(self._d) > self.max_items:
                self._d.popitem(last=False)

    def reset(self, key: str):
        with self._lock:
            self._d.pop(key, None)


_sessions = _SessionMap()


def reset_session(key: str):
    _sessions.reset(key)


KEY_HEADER = "X-PostureGuard-Key"


def _headers(cfg: dict) -> dict:
    return {KEY_HEADER: cfg["key"]} if cfg.get("key") else {}


def _connect(url: str, timeout: float, headers: dict | None = None):
    from websockets.sync.client import connect          # import muộn: test offline không cần mạng
    return connect(url, open_timeout=min(10.0, timeout), close_timeout=2, max_size=8 * 1024 * 1024,
                   additional_headers=headers or None)


def _run_turn(url: str, payload: dict, timeout: float, connect=None, headers=None) -> tuple[str, str]:
    """Gửi một lượt, chờ tới "done". Trả về (câu trả lời, session_id DeepTutor)."""
    deadline = time.monotonic() + timeout
    connect = connect or _connect
    pieces: list[str] = []
    result_text, session_id = "", payload.get("session_id") or ""
    try:
        conn = connect(url, timeout, headers)
    except Exception as e:                               # tắt máy, sai địa chỉ, tunnel chết…
        raise DeepTutorError(f"Không kết nối được DeepTutor ({type(e).__name__})") from e
    with conn as ws:
        ws.send(json.dumps(payload, ensure_ascii=False))
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise DeepTutorError("DeepTutor trả lời quá lâu")
            try:
                raw = ws.recv(timeout=left)
            except TimeoutError as e:
                raise DeepTutorError("DeepTutor trả lời quá lâu") from e
            except Exception as e:
                raise DeepTutorError(f"Mất kết nối DeepTutor ({type(e).__name__})") from e
            try:
                ev = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(ev, dict):
                continue
            kind = ev.get("type")
            if ev.get("session_id"):
                session_id = str(ev["session_id"])
            if kind == "protocol_error":
                raise DeepTutorError(f"DeepTutor từ chối: {ev.get('error_code') or 'lỗi'}")
            if kind == "error":
                raise DeepTutorError("DeepTutor gặp lỗi khi trả lời")
            if kind == "content":
                pieces.append(str(ev.get("content") or ""))
            elif kind == "result":
                meta = ev.get("metadata") if isinstance(ev.get("metadata"), dict) else {}
                result_text = str(ev.get("content") or meta.get("response") or meta.get("content") or "")
            elif kind == "wait_for_input":                 # DeepTutor hỏi lại người dùng → coi là câu trả lời
                pieces.append(str(ev.get("content") or ""))
                break
            elif kind == "done":
                break
    text = (result_text or "".join(pieces)).strip()
    if not text:
        raise DeepTutorError("DeepTutor không trả về nội dung")
    return text, session_id


def ask(question: str, session_key: str = "default", *, language: str = "vi", voice: bool = False,
        context_hint: str = "", connect=None) -> str:
    """
    Hỏi DeepTutor một câu, giữ phiên theo session_key. Ném DeepTutorError nếu không trả lời được
    (bên gọi tự chuyển sang Groq).
    """
    cfg = config()
    if not cfg["url"]:
        raise DeepTutorError("Chưa cấu hình DEEPTUTOR_URL")
    content = question.strip()
    if context_hint:
        content = f"{context_hint}\n\n{content}"
    if voice:
        content += "\n\n(Trả lời ngắn gọn 1–3 câu để đọc thành tiếng, không dùng bảng hay gạch đầu dòng.)"
    url = ws_url(cfg["url"], cfg["token"])
    timeout = cfg["voice_timeout"] if voice else cfg["timeout"]

    def payload(sid):
        p = {"type": "start_turn", "protocol_version": PROTOCOL_VERSION, "content": content,
             "capability": cfg["capability"], "language": language,
             "client_submission_id": uuid.uuid4().hex}
        if sid:
            p["session_id"] = sid
        return p

    sid = _sessions.get(session_key)
    t0 = time.monotonic()
    try:
        text, new_sid = _run_turn(url, payload(sid), timeout, connect, _headers(cfg))
    except DeepTutorError:
        if not sid:
            raise
        # Phiên DeepTutor cũ có thể đã bị xoá → thử lại một lần với phiên mới (nếu còn thời gian)
        _sessions.reset(session_key)
        left = timeout - (time.monotonic() - t0)
        if left < 3:
            raise
        text, new_sid = _run_turn(url, payload(None), left, connect, _headers(cfg))
    if new_sid:
        _sessions.set(session_key, new_sid)
    return text


def status(connect=None) -> dict:
    """Kiểm tra nhanh DeepTutor có kết nối được không (mở rồi đóng WebSocket, gửi ping)."""
    cfg = config()
    if not cfg["url"]:
        return {"enabled": False, "reachable": False}
    try:
        with (connect or _connect)(ws_url(cfg["url"], cfg["token"]), 6.0, _headers(cfg)) as ws:
            ws.send(json.dumps({"type": "ping", "protocol_version": PROTOCOL_VERSION}))
            ev = json.loads(ws.recv(timeout=6.0))
            ok = isinstance(ev, dict) and ev.get("type") == "pong"
        return {"enabled": True, "reachable": ok}
    except Exception as e:
        return {"enabled": True, "reachable": False, "error": type(e).__name__}
