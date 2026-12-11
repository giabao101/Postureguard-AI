"""
hardware_mode.py — Chế độ 1 "Phần cứng": chỉ ESP32 + cảm biến, KHÔNG dùng camera
═══════════════════════════════════════════════════════════════════════════
ESP32 tự chấm tư thế và tự bíp (chạy pin dự phòng, không cần mạng). Khi có mạng, số liệu về tới
server và module này đếm thời gian sai liên tục theo ĐÚNG mốc của chế độ camera:

    sai < attention_sec (5 s)      → "ok"        tiếp tục theo dõi
    attention_sec … alert_hold_sec → "attention" cần chú ý (chỉ hiện trên màn hình)
    ≥ alert_hold_sec (15 s)        → "alert"     nhắc một lần, vẫn sai thì nhắc lại sau 30 s
    ngồi đúng lại                  → về 0 ngay; tốt đủ 3 s sau khi đã bị nhắc → câu động viên
"""

from __future__ import annotations

import threading
import time

from posture_messages import WARNING_DEFAULTS

HARDWARE, SOFTWARE = "hardware", "software"
MODES = (HARDWARE, SOFTWARE)

BAD_SCORE = 50.0        # điểm cảm biến dưới mức này là ngồi sai (giống CameraFSM.sensor_bad_score)
GAP_RESET_SEC = 10.0    # mất tín hiệu lâu hơn → đếm lại từ đầu
NO_PERSON = frozenset({"KHONG_NGUOI", "NO_PERSON"})

# trạng thái cảm biến → (loại lỗi ghi nhật ký, câu nhắc)
MESSAGES = {
    "CUI_GAP": ("TOO_CLOSE", "Bạn đang cúi quá gần, ngồi thẳng lên nhé."),
    "NGOI_XA": ("DEFAULT", "Bạn đang ngồi quá xa bàn, kéo ghế lại gần một chút nhé."),
    "NGHIENG_TRAI": ("TRUNK_LEAN", "Bạn đang nghiêng sang trái, ngồi cân lại nhé."),
    "NGHIENG_PHAI": ("TRUNK_LEAN", "Bạn đang nghiêng sang phải, ngồi cân lại nhé."),
    "VAT_CAN": ("DEFAULT", "Có vật che cả hai cảm biến, bạn kiểm tra lại giúp mình nhé."),
}
# tên ngắn cho bảng kết quả phiên học ("Tư thế cần cải thiện nhiều nhất")
LABELS = {"CUI_GAP": "cúi quá gần", "NGOI_XA": "ngồi quá xa bàn", "NGHIENG_TRAI": "nghiêng sang trái",
          "NGHIENG_PHAI": "nghiêng sang phải", "VAT_CAN": "vật che cảm biến"}
DEFAULT_MESSAGE = ("DEFAULT", "Tư thế chưa đúng, bạn ngồi thẳng lại nhé.")
ENCOURAGE = "Tốt lắm, bạn ngồi đúng rồi đấy."


def is_person(status) -> bool:
    return str(status or "") not in NO_PERSON


def is_bad(status, score) -> bool:
    return is_person(status) and float(score) < BAD_SCORE


class HardwareMonitor:
    def __init__(self, settings: dict | None = None, clock=time.time):
        self.settings = settings if settings is not None else {}
        self._clock = clock
        self._lock = threading.Lock()
        self.alerts = 0
        self.reset()

    def _cfg(self, key: str) -> float:
        try:
            return float(self.settings.get(key, WARNING_DEFAULTS[key]))
        except (TypeError, ValueError):
            return float(WARNING_DEFAULTS[key])

    def reset(self):
        with self._lock:
            self._bad_since = self._good_since = self._last = None
            self._warned_at = None          # thời điểm nhắc gần nhất của đợt sai này
            self._owe_encourage = False
            self._status = ""

    def update(self, status, score, now: float | None = None) -> dict | None:
        """Mỗi tin cảm biến. Trả về sự kiện cần phát {"kind", "types", "text"} hoặc None."""
        now = self._clock() if now is None else now
        with self._lock:
            if self._last is not None and now - self._last > GAP_RESET_SEC:
                self._bad_since = self._good_since = self._warned_at = None
            self._last = now
            self._status = str(status or "")
            if not is_person(status):
                self._bad_since = self._good_since = self._warned_at = None
                return None
            if is_bad(status, score):
                self._good_since = None
                self._bad_since = now if self._bad_since is None else self._bad_since
                if now - self._bad_since < self._cfg("alert_hold_sec"):
                    return None
                if self._warned_at is not None and now - self._warned_at < self._cfg("alert_repeat_cooldown_sec"):
                    return None
                self._warned_at = now
                self._owe_encourage = True
                self.alerts += 1
                kind, text = MESSAGES.get(self._status, DEFAULT_MESSAGE)
                return {"kind": "warning", "types": [kind], "text": text}
            self._bad_since = self._warned_at = None
            self._good_since = now if self._good_since is None else self._good_since
            if self._owe_encourage and now - self._good_since >= self._cfg("good_confirm_sec"):
                self._owe_encourage = False
                return {"kind": "encourage", "types": [], "text": ENCOURAGE}
            return None

    def snapshot(self, now: float | None = None) -> dict:
        """Khoá "hardware" của /api/stats."""
        now = self._clock() if now is None else now
        with self._lock:
            live = self._last is not None and now - self._last <= GAP_RESET_SEC
            held = max(0.0, now - self._bad_since) if live and self._bad_since is not None else 0.0
            stage = ("alert" if held >= self._cfg("alert_hold_sec")
                     else "attention" if held >= self._cfg("attention_sec") else "ok")
            text = MESSAGES.get(self._status, DEFAULT_MESSAGE)[1] if held > 0 else ""
            return {"stage": stage, "bad_hold_sec": round(held, 1), "text": text, "alerts": self.alerts,
                    "attention_sec": self._cfg("attention_sec"), "alert_hold_sec": self._cfg("alert_hold_sec")}
