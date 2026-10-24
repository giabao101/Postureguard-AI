"""
notifications.py — Proactive Notifications (Priority #6)
═══════════════════════════════════════════════════════════════════════════
GROQ không đợi user gửi ảnh nữa: mỗi sáng (mặc định 7h) server TỰ ĐỘNG nhắn
tin Telegram nhắc user tập/sửa tư thế, dựa trên lỗi hay gặp nhất trong tuần.

Cấu hình .env:
    TELEGRAM_BOT_TOKEN=...    (tạo bot qua @BotFather)
    TELEGRAM_CHAT_ID=...      (lấy qua @userinfobot)
    NOTIFY_HOUR=7             (giờ gửi hàng ngày)

Gửi thử ngay:  python notifications.py --test
"""

import os
import json
import random
import threading
import time
import urllib.request
import urllib.parse
from datetime import datetime

_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env_path):
    from dotenv import load_dotenv
    load_dotenv(_env_path, override=True)

NOTIFY_HOUR = int(os.getenv("NOTIFY_HOUR", "7"))

DEFAULT_MESSAGES = [
    "Chào bạn! ☀️ Hôm nay hãy chú ý giữ lưng thẳng khi làm việc nhé. "
    "Nhớ bật PostureGuard và quay lại xem báo cáo cuối buổi!",
    "Chào buổi sáng! 🌅 Đừng quên khởi động nhẹ vai - cổ - lưng trước khi ngồi làm việc nhé.",
    "Hey! 👋 Ngày mới bắt đầu. Hãy đặt màn hình ngang tầm mắt và hai chân bám đất nhé!",
    "Chào bạn! ⏰ Đã đến giờ chăm sóc dáng ngồi. Mỗi 30 phút hãy đứng dậy giãn cơ 2 phút nhé!",
]


def _read_env(key: str) -> str:
    return (os.getenv(key) or "").strip()


def send_telegram(message: str) -> bool:
    """Gửi tin nhắn qua Telegram Bot API (không cần thư viện ngoài)."""
    token, chat_id = _read_env("TELEGRAM_BOT_TOKEN"), _read_env("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("[Notify] ⚠️ Thiếu TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID trong .env")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id, "text": message, "parse_mode": "HTML"
    }).encode()
    try:
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception as e:
        print(f"[Notify] ❌ Gửi Telegram thất bại: {e}")
        return False


def _build_smart_message() -> str:
    """Ưu tiên nhắc đúng lỗi user hay mắc nhất trong 7 ngày qua (nếu có dữ liệu)."""
    try:
        import posture_memory
        stats = posture_memory.get_weekly_stats(days=7)
        if stats.get("top_error"):
            name = posture_memory.VIETNAMESE_ERROR_NAMES.get(
                stats["top_error"], stats["top_error"])
            return (f"Chào bạn! ☀️ Tuần qua bạn hay bị nhắc về lỗi <b>{name}</b>. "
                    f"Hôm nay hãy đặc biệt chú ý khắc phục lỗi này nhé! "
                    f"Xem báo cáo chi tiết trong dashboard → chip '📈 Báo cáo sức khỏe'. 💪")
    except Exception:
        pass
    return random.choice(DEFAULT_MESSAGES)


def _daily_loop():
    sent_today = None
    print(f"[Notify] ⏰ Đã kích hoạt nhắc nhở chủ động lúc {NOTIFY_HOUR:02d}:00 hàng ngày")
    while True:
        try:
            now = datetime.now()
            if now.hour == NOTIFY_HOUR and sent_today != now.date():
                if send_telegram(_build_smart_message()):
                    print(f"[Notify] ✅ Đã gửi nhắc nhở {now.date()}")
                    sent_today = now.date()
            time.sleep(30)
        except Exception as e:
            print(f"[Notify] ⚠️ Lỗi vòng lặp: {e}")
            time.sleep(60)


def start_notifier():
    """Gọi 1 lần từ startup của FastAPI. Không có token Telegram thì bỏ qua êm."""
    if not _read_env("TELEGRAM_BOT_TOKEN"):
        print("[Notify] ℹ️ Chưa cấu hình Telegram → tắt proactive notifications "
              "(điền TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID vào .env để bật)")
        return
    threading.Thread(target=_daily_loop, daemon=True, name="telegram-notify").start()


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        ok = send_telegram(_build_smart_message())
        print("✅ Gửi thử thành công!" if ok else "❌ Gửi thử thất bại — kiểm tra .env")
    else:
        print("Chạy: python notifications.py --test  (gửi tin nhắn thử ngay)")