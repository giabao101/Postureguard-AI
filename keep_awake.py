"""
Tự giữ web thức trên Render (gói Free ngủ sau 15 phút không có ai truy cập).

Máy chủ tự mở địa chỉ công khai của chính nó mỗi 10 phút, chạy ngầm, không hiện trên giao diện. Yêu cầu đi vòng qua
Internet nên Render tính là một lượt truy cập. Không cần tài khoản: /api/health là trang công khai, chỉ trả trạng thái.

Tự bật khi chạy trên Render (Render đặt sẵn RENDER_EXTERNAL_URL). Chạy ở máy cá nhân thì không làm gì.
  KEEP_AWAKE_MIN  số phút giữa hai lần (mặc định 10, tối đa 14; 0 = tắt)
  KEEP_AWAKE_URL  địa chỉ khác nếu không dùng RENDER_EXTERNAL_URL

Chạy 24/7 tốn tối đa 744 giờ/tháng, gói Free cho 750 giờ cho CẢ workspace → chỉ giữ thức một web.
"""

import os
import threading
import urllib.request
from datetime import datetime

DEFAULT_MIN = 10
MAX_MIN = 14                 # Render ngủ sau 15 phút
FIRST_SEC = 60               # lần đầu sau khi khởi động, để biết ngay là chạy được
RETRY_SEC = 60               # lỗi mạng → thử lại sớm, không đợi hết chu kỳ

state = {"on": False, "every_min": 0, "last_ok": None}
_stop = threading.Event()


def target_url(env=os.environ) -> str:
    base = (env.get("KEEP_AWAKE_URL") or env.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    return base + "/api/health" if base.startswith(("http://", "https://")) else ""


def every_minutes(env=os.environ) -> float:
    try:
        n = float(env.get("KEEP_AWAKE_MIN") or DEFAULT_MIN)
    except ValueError:
        n = DEFAULT_MIN
    return 0 if n <= 0 else min(MAX_MIN, max(1, n))


def ping(url: str, opener=urllib.request.urlopen) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": "PostureGuard-KeepAwake/1.0"})
    try:
        with opener(req, timeout=30) as r:
            r.read()
            ok = r.status == 200
    except (OSError, ValueError):          # URLError, HTTPError, hết giờ đều là OSError
        ok = False
    if ok:
        state["last_ok"] = datetime.now().isoformat(timespec="seconds")
    return ok


def _loop(url: str, minutes: float, stop: threading.Event, opener=urllib.request.urlopen):
    wait, failed = FIRST_SEC, False
    while not stop.wait(wait):
        ok = ping(url, opener)
        if ok == failed:                   # chỉ in khi đổi trạng thái, không làm đầy log
            print("⏰ Tự giữ web thức: đã gọi lại được" if ok else "⏰ Tự giữ web thức: gọi không được, 1 phút nữa thử lại")
        failed = not ok
        wait = minutes * 60 if ok else RETRY_SEC


def start(env=os.environ) -> bool:
    """Gọi khi máy chủ khởi động. Trả về có bật hay không."""
    url, minutes = target_url(env), every_minutes(env)
    state.update(on=bool(url and minutes), every_min=minutes if url else 0, last_ok=None)
    if not state["on"]:
        return False
    _stop.clear()
    threading.Thread(target=_loop, args=(url, minutes, _stop), daemon=True, name="keep-awake").start()
    print(f"⏰ Tự giữ web thức: mỗi {minutes:g} phút")
    return True


def stop():
    _stop.set()
    state["on"] = False
