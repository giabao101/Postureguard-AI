import os
import sys

# Windows: khi log bị chuyển hướng (shortcut Startup, Task Scheduler, pipe) Python dùng cp1258
# và sập ngay ở dòng print có emoji → ép UTF-8. config được app_hybrid & edge_client import đầu tiên.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Nạp .env TRƯỚC khi đọc biến môi trường (trước đây Config được tạo trước khi
# groq_chatbot gọi load_dotenv nên luôn rơi vào giá trị mặc định).
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass


class Config:
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8080"))

    # Camera
    CAMERA_SOURCE = os.getenv("CAMERA_SOURCE", "0")
    USE_LAPTOP_WEBCAM = True
    CAPTURE_FPS = float(os.getenv("CAPTURE_FPS", "12"))   # tốc độ xử lý AI
    STREAM_FPS = float(os.getenv("STREAM_FPS", "12"))     # tốc độ đẩy MJPEG cho trình duyệt
    JPEG_QUALITY = int(os.getenv("JPEG_QUALITY", "70"))

    # YOLO
    MODEL_PATH = os.getenv("MODEL_PATH", "exp.pt")
    FALLBACK_MODEL_PATH = "yolov8n-pose.pt"
    CONFIDENCE_THRESHOLD = 0.45

    # Ngưỡng tư thế (giá trị mặc định; người dùng chỉnh được trên dashboard)
    HEAD_TILT_THRESHOLD_DEG = 10.0
    HUNCHOVER_ANGLE_THRESHOLD_DEG = 25.0
    # Bề rộng vai / CHIỀU CAO khung hình khi chưa hiệu chuẩn (trước đây là / chiều rộng = 0,52).
    # Sau 3 giây ngồi đúng đầu tiên, hệ thống dùng baseline × 1,3 thay cho hằng số này.
    TOO_CLOSE_SHOULDER_RATIO = 0.70

    REQUIRED_BAD_POSTURE_DURATION_SECONDS = 15.0
    ALERT_COOLDOWN_SECONDS = 10.0

    # Cảnh báo theo điểm (posture_messages.WarningTracker) — giá trị mặc định, chỉnh trên dashboard
    ALERT_SCORE_THRESHOLD = float(os.getenv("ALERT_SCORE_THRESHOLD", "80"))         # điểm < mức này là chưa tốt
    ATTENTION_SEC = float(os.getenv("ATTENTION_SEC", "5"))                         # sai ≥ 5 s → "cần chú ý"
    ALERT_HOLD_SEC = float(os.getenv("ALERT_HOLD_SEC", "15"))                      # sai > 15 s → cảnh báo
    GOOD_CONFIRM_SEC = float(os.getenv("GOOD_CONFIRM_SEC", "3"))                   # tốt bao lâu thì động viên
    ALERT_REPEAT_COOLDOWN_SEC = float(os.getenv("ALERT_REPEAT_COOLDOWN_SEC", "30"))  # vẫn sai → nhắc lại sau
    # 1 = nhắc cả khi thủ công (mặc định: bấm "Bật Camera" tự chuyển sang thủ công, tắt nhắc là mất cảnh báo)
    ALERT_IN_MANUAL = float(os.getenv("ALERT_IN_MANUAL", "1"))

    XIAOZHI_WEBHOOK_URL = os.getenv("XIAOZHI_WEBHOOK_URL", "")
    ENABLE_BROWSER_AUDIO_TTS = True
    DEFAULT_ALERT_MESSAGE = "Bạn đang ngồi sai tư thế, chỉnh lại dáng ngồi thẳng lưng nhé."

    # Groq — CHỈ đọc từ biến môi trường, không bao giờ ghi key vào code
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

    # Bộ nhớ dài hạn & báo cáo sức khỏe
    POSTURE_DB_PATH = os.getenv("POSTURE_DB_PATH", "posture_memory.db")

    # Nhắc nhở chủ động qua Telegram
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
    NOTIFY_HOUR = int(os.getenv("NOTIFY_HOUR", "7"))
