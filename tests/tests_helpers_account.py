"""
Đăng nhập cho test (đã bỏ PIN + mã liên kết): mỗi mã máy một tài khoản cố định "tk-<mã máy>", cùng một mật khẩu.
Gọi login(client, mã_máy) = mở trang /login và đăng nhập tài khoản của máy đó. Offline, CSDL tạm của test.
"""

import os

os.environ.setdefault("PG_PW_ITER", "2000")          # băm nhanh cho test (thật: 260.000 vòng)

import accounts  # noqa: E402

PW = "mat-khau-test-1"


def account_for(did: str) -> str:
    """Tên tài khoản của máy (tạo nếu CSDL test chưa có)."""
    user = accounts.norm_username(("tk-" + did)[:32])
    if accounts.get(user) is None:
        acct, err = accounts.create(user, PW, did)
        if acct is None:
            raise AssertionError(f"Không tạo được tài khoản test cho {did}: {err}")
    return user


def login(client, did: str, password: str = PW):
    return client.post("/api/account/login", json={"username": account_for(did), "password": password})
