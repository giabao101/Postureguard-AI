"""
voice_command.py — Lớp tương thích cho endpoint cũ /api/voice/command
────────────────────────────────────────────────────────────────
Logic thật nằm ở wake_engine.py (wake word theo ranh giới từ + fuzzy, phân loại ý định,
đo độ trễ). File này giữ các tên hàm cũ để code/khách hàng cũ không bị vỡ.
"""

import wake_engine
from wake_engine import strip_diacritics as _strip_diacritics  # noqa: F401  (giữ tên cũ)


def detect_wake_word(text: str) -> tuple[bool, str]:
    """Trả về (có_wake_word, phần_câu_sau_wake_word) như bản cũ."""
    m = wake_engine.detect_wake_word(text)
    return m.found, (m.remainder if m.found else (text or "").strip())


def parse_system_voice_actions(text: str) -> dict | None:
    return wake_engine.parse_command(text)


def process_voice_command(audio_bytes: bytes, context: dict, session_id: str = "default",
                          filename: str = "voice_command.webm") -> dict:
    """
    Audio → Whisper → lệnh hệ thống hoặc trả lời AI. Không bắt buộc wake word (giống bản cũ).
    Khoá trả về giữ nguyên: success, text, is_wake_word, action, action_data, reply, reply_speech.
    """
    res = wake_engine.process_turn(audio_bytes, filename, context, session_id=session_id,
                                   followup=True, require_wake=False)
    if not res.get("success"):
        return {"success": False, "error": res.get("error", "Không nhận diện được giọng nói"),
                "text": res.get("text", "")}
    return res
