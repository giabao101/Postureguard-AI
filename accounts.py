"""
accounts.py — Tài khoản người dùng (đăng ký / đăng nhập) cho bản cloud
═══════════════════════════════════════════════════════════════════════════
  • Mỗi tài khoản gắn với MỘT máy (mã máy "may-xxxx" — chính là SECRET_DEVICE_ID của ESP32).
    Dữ liệu cũ (phiên học, báo cáo) vẫn lưu theo mã máy nên không phải chuyển đổi gì.
  • Mật khẩu chỉ lưu dạng băm PBKDF2-HMAC-SHA256 + muối ngẫu nhiên 16 byte; số vòng lưu theo từng
    dòng để sau này tăng được mà không bắt mọi người đặt lại mật khẩu.
  • Bảng nằm cùng CSDL với phần còn lại (Neon Postgres nếu có DATABASE_URL, không thì SQLite)
    → Render khởi động lại không mất tài khoản.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time

import storage

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
PASSWORD_MIN = 8
PASSWORD_MAX = 128
_ready: set = set()


def iterations() -> int:
    return max(1000, int(os.getenv("PG_PW_ITER", "260000")))


def norm_username(raw: str) -> str:
    return (raw or "").strip().lower()


def check_username(username: str) -> str | None:
    """Trả về lỗi (chuỗi) hoặc None nếu tên hợp lệ."""
    if not USERNAME_RE.fullmatch(username):
        return "Tên đăng nhập 3–32 ký tự: chữ thường không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới."
    return None


def check_password(password: str) -> str | None:
    if len(password) < PASSWORD_MIN:
        return f"Mật khẩu cần ít nhất {PASSWORD_MIN} ký tự."
    if len(password) > PASSWORD_MAX:
        return f"Mật khẩu tối đa {PASSWORD_MAX} ký tự."
    if password.isdigit() and len(set(password)) <= 2:
        return "Mật khẩu quá dễ đoán, bạn đặt mật khẩu khác nhé."
    return None


def _hash(password: str, salt: bytes, rounds: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds).hex()


def _ensure():
    key = storage.database_url() or storage.sqlite_path()
    if key in _ready:
        return
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS accounts(
            username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, salt TEXT NOT NULL, rounds INTEGER NOT NULL,
            device_id TEXT NOT NULL, created REAL NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS accounts(
            username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, salt TEXT NOT NULL, rounds INTEGER NOT NULL,
            device_id TEXT NOT NULL, created DOUBLE PRECISION NOT NULL)""")
    storage.execute("CREATE INDEX IF NOT EXISTS idx_acc_device ON accounts(device_id)")
    _ready.add(key)


def get(username: str) -> dict | None:
    _ensure()
    rows = storage.query("SELECT * FROM accounts WHERE username = ?", (norm_username(username),))
    return rows[0] if rows else None


def by_device(device_id: str) -> dict | None:
    _ensure()
    rows = storage.query("SELECT * FROM accounts WHERE device_id = ? ORDER BY created LIMIT 1", (device_id,))
    return rows[0] if rows else None


def create(username: str, password: str, device_id: str) -> tuple[dict | None, str | None]:
    """Tạo tài khoản. Trả về (tài_khoản, None) hoặc (None, lỗi)."""
    username = norm_username(username)
    err = check_username(username) or check_password(password)
    if err:
        return None, err
    _ensure()
    if get(username):
        return None, "Tên đăng nhập này đã có người dùng, bạn chọn tên khác nhé."
    salt = os.urandom(16)
    rounds = iterations()
    storage.execute(
        "INSERT INTO accounts(username, pw_hash, salt, rounds, device_id, created) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (username) DO NOTHING",
        (username, _hash(password, salt, rounds), salt.hex(), rounds, device_id, time.time()))
    acct = get(username)
    if acct is None or acct["device_id"] != device_id:      # hai người đăng ký cùng tên một lúc
        return None, "Tên đăng nhập này đã có người dùng, bạn chọn tên khác nhé."
    return acct, None


_DUMMY_SALT = os.urandom(16)


def verify(username: str, password: str) -> dict | None:
    """Đúng tên + mật khẩu → tài khoản; sai → None. Tên không tồn tại vẫn băm một lần (không lộ qua thời gian)."""
    acct = get(username) if USERNAME_RE.fullmatch(norm_username(username)) else None
    if acct is None:
        _hash(password, _DUMMY_SALT, iterations())
        return None
    calc = _hash(password, bytes.fromhex(acct["salt"]), int(acct["rounds"]))
    return acct if hmac.compare_digest(calc, acct["pw_hash"]) else None


def set_password(username: str, new_password: str) -> tuple[dict | None, str | None]:
    err = check_password(new_password)
    if err:
        return None, err
    salt = os.urandom(16)
    rounds = iterations()
    storage.execute("UPDATE accounts SET pw_hash = ?, salt = ?, rounds = ? WHERE username = ?",
                    (_hash(new_password, salt, rounds), salt.hex(), rounds, norm_username(username)))
    return get(username), None
