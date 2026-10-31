"""
stt_filter.py — Lọc "ảo giác" của Whisper (thuần Python, không cần mạng)
═══════════════════════════════════════════════════════════════════════════
Whisper sinh câu mẫu khi đoạn âm thanh gần im lặng / nhiễu / quá ngắn — đa số học từ phụ đề YouTube:
"Hãy subscribe cho kênh…", "Cảm ơn các bạn đã xem", "Phụ đề được thực hiện bởi…", "Thanks for watching".
Những câu đó KHÔNG phải người dùng nói → coi như không nghe thấy (text ""), không gửi vào AI,
không đọc lên, không hiện ra.

is_hallucination(text, duration=None, key="default", now=None) → True nếu là rác:
  • khớp mẫu rác (đã bỏ dấu, theo ranh giới từ) VÀ (âm thanh < 2,5 s HOẶC không có từ khoá liên quan
    tư thế / sức khoẻ / lệnh / câu hỏi) → rác;
  • lặp y hệt câu trước của cùng `key` trong < 20 s mà câu đó là mẫu rác hoặc không có từ khoá liên quan
    → rác (Whisper hay lặp lại ảo giác; nhắc lại lệnh / câu hỏi thật thì vẫn giữ);
  • chỉ toàn từ đệm ("ừ", "ờ", "à", "uh") → rỗng → rác.
Tắt bộ lọc khi cần gỡ lỗi: STT_HALLUCINATION_FILTER=0.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata

log = logging.getLogger(__name__)

SHORT_AUDIO_SEC = 2.5          # âm thanh ngắn hơn mà khớp mẫu rác → chắc chắn là ảo giác
REPEAT_WINDOW_SEC = 20.0       # câu lặp y hệt trong khoảng này → ảo giác

# Mẫu rác (đã bỏ dấu, chữ thường) — khớp theo ranh giới từ
JUNK_PATTERNS = (
    "hay subscribe", "subscribe cho kenh", "dang ky kenh", "dang ki kenh", "like va subscribe",
    "like and subscribe", "nho subscribe", "bam subscribe", "an subscribe", "subscribe kenh",
    # "hẹn gặp lại" đứng một mình là câu KẾT THÚC hội thoại hợp lệ (wake_engine.EXIT_PHRASES) → không lọc;
    # chỉ lọc câu kết video kiểu "hẹn gặp lại các bạn (trong video sau)"
    "cam on cac ban da xem", "cam on da xem", "cam on cac ban da theo doi", "hen gap lai cac ban",
    "phu de duoc thuc hien boi", "phu de boi", "phu de viet", "thanks for watching",
    "thank you for watching", "please subscribe", "subtitles by", "subtitle by", "amara org",
    "xem tiep", "video tiep theo", "video sau", "ghien mi go", "la la school",
)
# Từ khoá cho thấy câu có nội dung thật (tư thế, sức khoẻ, lệnh điều khiển, câu hỏi)
# (cụm cụ thể — tránh từ ngắn trùng nghĩa sau khi bỏ dấu: "cam" ≈ "cảm", "co" ≈ "có", "dau" ≈ "đâu")
RELEVANT = (
    "tu the", "ngoi", "lung", "co vai gay", "dau co", "moi co", "vai", "gay", "dau lung", "moi", "gu",
    "nghieng", "lech", "suc khoe", "bai tap", "gian co", "nghi ngoi", "man hinh", "camera", "webcam",
    "hen gio", "bao thuc", "che do", "arduino", "cam bien", "diem", "posture", "neck", "back pain",
    "the nao", "tai sao", "vi sao", "lam sao", "bao nhieu", "how", "what", "why",
)
FILLERS = {"u", "o", "a", "uh", "um", "ah", "oh", "hm", "hmm", "uhm", "e", "eh", "mm", "uk"}

_lock = threading.Lock()
_last: dict[str, tuple[str, float]] = {}       # key → (câu đã chuẩn hoá, thời điểm)


def enabled() -> bool:
    return os.getenv("STT_HALLUCINATION_FILTER", "1").strip().lower() not in ("0", "false", "no", "off")


def normalize(text: str) -> str:
    """Bỏ dấu, chữ thường, bỏ ký tự đặc biệt: "Phụ đề được thực hiện bởi Amara.org" → "phu de … amara org"."""
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D").lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def _has(norm: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", norm) is not None


def is_junk_pattern(norm: str) -> bool:
    return any(_has(norm, p) for p in JUNK_PATTERNS)


def is_relevant(norm: str) -> bool:
    return any(_has(norm, k) for k in RELEVANT)


def is_filler_only(norm: str) -> bool:
    toks = norm.split()
    return not toks or all(t in FILLERS for t in toks)


def is_hallucination(text: str, duration: float | None = None, key: str = "default",
                     now: float | None = None) -> bool:
    """True → coi như không nghe thấy gì. duration: độ dài âm thanh (giây) nếu biết."""
    if not enabled():
        return False
    norm = normalize(text)
    if is_filler_only(norm):
        return True
    now = time.monotonic() if now is None else now
    short = duration is not None and duration < SHORT_AUDIO_SEC
    relevant = is_relevant(norm)
    junk = is_junk_pattern(norm) and (short or not relevant)
    with _lock:
        prev = _last.get(key)
        # lặp y hệt trong 20 s: rác nếu câu là mẫu rác hoặc không có nội dung liên quan — người dùng
        # nhắc lại lệnh / câu hỏi thật ("bật camera", "tư thế tôi thế nào") vẫn được giữ
        repeat = (prev is not None and prev[0] == norm and now - prev[1] < REPEAT_WINDOW_SEC
                  and (is_junk_pattern(norm) or not relevant))
        _last[key] = (norm, now)
    if junk or repeat:
        # chỉ ghi mức DEBUG và KHÔNG ghi nội dung lời nói
        log.debug("Bỏ transcript ảo giác của Whisper (%d ký tự, %s)", len(text or ""),
                  "lặp lại" if repeat and not junk else "mẫu rác")
        return True
    return False


def clean(text: str, duration: float | None = None, key: str = "default") -> str:
    """Trả về "" nếu là ảo giác / rỗng, ngược lại giữ nguyên câu."""
    return "" if is_hallucination(text, duration, key) else (text or "").strip()


def reset():
    """Xoá bộ nhớ chống lặp (dùng trong test)."""
    with _lock:
        _last.clear()
