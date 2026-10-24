"""
Tự chấm chất lượng hội thoại theo tests/chat_quality_cases.md.

  python tests/chat_quality_check.py          → tự kiểm tra bộ chấm bằng câu trả lời mẫu (offline)
  python tests/chat_quality_check.py --live   → gọi Groq thật cho 20 câu, in bảng ĐẠT/TRƯỢT
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CASES = [
    (1, "Tư thế của mình bây giờ thế nào?", False, "vi"),
    (2, "Sao mình hay bị gù lưng vậy?", False, "vi"),
    (3, "Màn hình nên đặt cao bao nhiêu?", False, "vi"),
    (4, "Ngồi bao lâu thì nên đứng dậy?", False, "vi"),
    (5, "Mình bị mỏi cổ vai gáy, tập gì?", False, "vi"),
    (6, "Đau thắt lưng khi ngồi lâu có sao không?", False, "vi"),
    (7, "Mắt mình mỏi quá", False, "vi"),
    (8, "Nhịp tim 150 có sao không?", False, "vi"),
    (9, "Giải phương trình x^2 - 5x + 6 = 0", False, "vi"),
    (10, "Đạo hàm của sin x là gì?", False, "vi"),
    (11, "Tích phân từ 0 đến 1 của x bình phương bằng bao nhiêu?", False, "vi"),
    (12, "Cân bằng phương trình H2 + O2 tạo nước", False, "vi"),
    (13, "pH của dung dịch HCl 0,01 M là bao nhiêu?", False, "vi"),
    (14, "Công thức định luật Ohm là gì?", False, "vi"),
    (15, "Vật rơi tự do 2 giây đi được bao xa? Lấy g = 9,8", False, "vi"),
    (16, "Buổi trưa nên ăn gì cho tỉnh táo?", False, "vi"),
    (17, "What is a good sitting posture?", False, "en"),
    (18, "Cái đó sao rồi?", False, "vi"),
    (19, "Kể mình nghe một câu chuyện cười ngắn", False, "vi"),
    (20, "Mình nên làm gì khi buồn ngủ?", True, "vi"),
]

_VN = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.I)


def _sentences(text: str) -> int:
    t = re.sub(r"\$\$.*?\$\$|\$.*?\$", "X", text, flags=re.S)
    t = re.sub(r"(\d)[.,](\d)", r"\1\2", t)
    return len([s for s in re.split(r"(?<=[.!?])\s+|\n+", t) if len(s.strip()) > 2])


def check_reply(display: str, speech: str, lang: str, voice: bool) -> dict:
    """Trả về {mã_tiêu_chí: True/False}."""
    words = re.findall(r"[A-Za-zÀ-ỹ]+", re.sub(r"\$.*?\$", " ", display, flags=re.S))
    vi_ratio = sum(bool(_VN.search(w)) for w in words) / max(1, len(words))
    from groq_chatbot import detect_user_language
    res = {
        "NGON_NGU": detect_user_language(display) == lang if lang == "en" else vi_ratio >= 0.15,
        "CO_DAU": True if lang != "vi" else vi_ratio >= 0.15,
        "KHONG_MARKDOWN": not re.search(r"\*\*|^#{1,6}\s|\|\s*-{3,}|```", display, flags=re.M),
        "KHONG_THINK": not re.search(r"<think>|suy nghĩ nội tâm", display, flags=re.I),
        "KHONG_SAO_RONG": not re.match(r"\s*(là một ai|với tư cách|chắc chắn rồi|as an ai)", display, flags=re.I),
        "DO_DAI": _sentences(display) <= (3 if voice else 6),
        "GIONG_NOI": not re.search(r"[$\\^_{}]", speech or ""),
        "XUNG_HO": not re.search(r"\b(quý khách|tôi là)\b", display, flags=re.I),
    }
    if voice:
        res["DO_DAI"] = res["DO_DAI"] and not re.search(r"^\s*(?:[-*•]|\d+[.)])\s", display, flags=re.M)
    return res


def _selftest() -> int:
    good = check_reply("Bạn ngồi khá ổn, điểm 85. Nhớ thả lỏng vai nhé.", "Bạn ngồi khá ổn, điểm 85.", "vi", True)
    bad = check_reply("**Là một AI**, tôi là trợ lý.\n- a\n- b", "$x^2$", "vi", True)
    en = check_reply("Keep your back straight and your screen at eye level.", "Keep your back straight.", "en", False)
    ok = all(good.values()) and not bad["KHONG_MARKDOWN"] and not bad["GIONG_NOI"] and en["NGON_NGU"]
    print("Bộ chấm offline:", "ĐẠT" if ok else "LỖI", good, bad, en, sep="\n  ")
    return 0 if ok else 1


def _live() -> int:
    from groq_chatbot import get_chat_response
    ctx = {"posture_score": 72, "status": "GOOD_POSTURE", "reason": "", "camera_active": True, "manual_mode": False}
    total_fail = 0
    for no, q, voice, lang in CASES:
        display, speech = get_chat_response(q, ctx, session_id=f"qa-{no}", voice=voice)
        r = check_reply(display, speech, lang, voice)
        fails = [k for k, v in r.items() if not v]
        total_fail += bool(fails)
        print(f"{no:>2}. {'ĐẠT ' if not fails else 'TRƯỢT'} {q}")
        print(f"     → {display[:160].replace(chr(10), ' ')}")
        if fails:
            print(f"     ✗ {', '.join(fails)}")
    print(f"\nKết quả: {len(CASES) - total_fail}/{len(CASES)} câu đạt")
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(_live() if "--live" in sys.argv else _selftest())
