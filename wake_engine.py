"""
wake_engine.py — Wake word + hội thoại rảnh tay kiểu Siri (phía server)
═══════════════════════════════════════════════════════════════════════════
Một lượt nói (process_turn):
  audio → Whisper (STT) → tìm wake word → phân loại ý định
        {wake_only | command | stop | exit | question | chit_chat | none}
        → thực thi lệnh / trả lời nhanh / gọi LLM (chế độ giọng nói) → kết quả + độ trễ từng chặng

So khớp wake word:
  • Chuẩn hoá: bỏ dấu, chữ thường, bỏ dấu câu, tách TỪ (giữ vị trí ký tự trong câu gốc
    → cắt phần câu hỏi phía sau chính xác, không lệch như bản cũ).
  • So theo RANH GIỚI TỪ, không dùng tìm chuỗi con trần → "thích", "hình", "chị" không kích hoạt.
  • Cụm dài (≥ 6 ký tự) so mờ Jaro-Winkler ≥ 0,82 → "trợ lí ơi", "posture gard", "hê lô" vẫn nhận.
  • Từ ngắn dễ nhầm ("hi", "hai", "alo", "chào") chỉ nhận khi đứng ĐẦU câu, viết không dấu đúng
    như vậy (loại "hại", "hài"), và theo sau là từ ngữ cảnh ("ai", "bạn", "trợ lý"...) hoặc đứng một mình.
"""

from __future__ import annotations

import random
import re
import time
import unicodedata
from dataclasses import dataclass

# ═════════════════════════════════════════════════════════════════════════════
#  CHUẨN HOÁ & ĐỘ TƯƠNG ĐỒNG
# ═════════════════════════════════════════════════════════════════════════════
def strip_diacritics(s: str) -> str:
    if not s:
        return ""
    nfkd = unicodedata.normalize("NFKD", s)
    out = "".join(c for c in nfkd if not unicodedata.combining(c))
    return out.replace("đ", "d").replace("Đ", "D").lower()


def words_with_spans(text: str):
    """[(từ_đã_chuẩn_hoá, từ_gốc, start, end)] theo thứ tự trong câu gốc."""
    return [(strip_diacritics(m.group(0)), m.group(0), m.start(), m.end())
            for m in re.finditer(r"[^\W_]+", text or "")]


def jaro_winkler(a: str, b: str, p: float = 0.1) -> float:
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    rng = max(0, max(la, lb) // 2 - 1)
    ma, mb = [False] * la, [False] * lb
    matches = 0
    for i in range(la):
        for j in range(max(0, i - rng), min(lb, i + rng + 1)):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    t, k = 0, 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    t /= 2
    jaro = (matches / la + matches / lb + (matches - t) / matches) / 3
    prefix = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * p * (1 - jaro)


# ═════════════════════════════════════════════════════════════════════════════
#  WAKE WORD
# ═════════════════════════════════════════════════════════════════════════════
WAKE_PHRASES = [
    "xin chao", "chao ban", "chao tro ly", "chao em", "chao bot", "chao ai",
    "tro ly oi", "ai oi", "bot oi", "em oi", "ban oi", "oi ai",
    "hey ai", "hey assistant", "hey posture", "hey posture guard", "hey postureguard", "ok ai", "okay ai",
    "posture guard", "postureguard", "hello", "hello ai", "he lo", "alo ai",
]
SHORT_WAKE = {"hi", "hai", "alo", "chao", "hey", "helo", "hello"}
CONTEXT_WORDS = {"ai", "ban", "tro", "ly", "bot", "em", "posture", "guard", "assistant", "oi", "there"}
FILLERS = {"oi", "a", "nhe", "nha", "hay", "cho", "minh", "toi", "hoi", "giup", "voi", "ah", "um", "uh", "please"}
FUZZY_THRESHOLD = 0.82


@dataclass
class WakeMatch:
    found: bool
    phrase: str = ""
    score: float = 0.0
    remainder: str = ""


def _strip_leading_fillers(text: str) -> str:
    """Bỏ từ đệm đầu câu: "ơi, cho mình hỏi, ..." → phần câu hỏi thật."""
    ws = words_with_spans(text)
    cut = 0
    i = 0
    while i < len(ws):
        w = ws[i][0]
        two = " ".join(x[0] for x in ws[i:i + 2])
        three = " ".join(x[0] for x in ws[i:i + 3])
        if three in ("cho minh hoi", "cho toi hoi", "cho em hoi"):
            i += 3
        elif two in ("giup minh", "giup toi", "lam on"):
            # "giúp mình bật camera" → bỏ "giúp mình"; nhưng giữ khi đứng cuối câu
            if i + 2 >= len(ws):
                break
            i += 2
        elif w in ("oi", "a", "nhe", "nha", "ah", "um", "uh", "hay"):
            i += 1
        else:
            break
        cut = ws[i - 1][3]
    return text[cut:].lstrip(" ,.!?;:-–—").strip()


def detect_wake_word(text: str) -> WakeMatch:
    ws = words_with_spans(text)
    if not ws:
        return WakeMatch(False)
    norm = [w[0] for w in ws]

    best = WakeMatch(False)
    best_end = -1
    best_key = None   # (điểm, −vị trí bắt đầu, độ dài) → ưu tiên khớp đúng, sớm nhất, dài nhất
    for phrase in WAKE_PHRASES:
        ptoks = phrase.split()
        n = len(ptoks)
        for start in range(0, len(norm) - n + 1):
            window = " ".join(norm[start:start + n])
            if window == phrase:
                score = 1.0
            elif len(phrase) >= 6 and n >= 1:
                score = jaro_winkler(window, phrase)
                # mờ chỉ cho phép khi từ đầu tiên gần giống (tránh "chào mừng" ≈ "chào bạn")
                if score < FUZZY_THRESHOLD or jaro_winkler(norm[start], ptoks[0]) < 0.85 \
                        or jaro_winkler(norm[start + n - 1], ptoks[-1]) < 0.8:
                    continue
            else:
                continue
            # cụm ngắn một từ ("hello") cũng phải đứng đầu câu
            if n == 1 and start != 0:
                continue
            key = (score, -start, n)
            if best_key is None or key > best_key:
                best_key = key
                best = WakeMatch(True, phrase, score)
                best_end = start + n

    if not best.found:
        # Từ ngắn: chỉ ở đầu câu, viết đúng không dấu, kèm ngữ cảnh hoặc đứng một mình
        first_norm, first_raw = ws[0][0], ws[0][1]
        if first_norm in SHORT_WAKE and first_raw.lower() == first_norm:
            if len(ws) == 1 or ws[1][0] in CONTEXT_WORDS:
                end = 2 if len(ws) > 1 and ws[1][0] in CONTEXT_WORDS else 1
                best = WakeMatch(True, " ".join(norm[:end]), 1.0)
                best_end = end

    if not best.found:
        return WakeMatch(False, remainder=text.strip())

    # Nuốt luôn từ ngữ cảnh kề sau ("xin chào bạn", "hello ai ơi")
    while best_end < len(ws) and ws[best_end][0] in ("ai", "ban", "oi", "nhe", "a") and best_end - 1 < len(ws):
        best_end += 1
    best.remainder = _strip_leading_fillers(text[ws[best_end - 1][3]:])
    return best


# ═════════════════════════════════════════════════════════════════════════════
#  Ý ĐỊNH
# ═════════════════════════════════════════════════════════════════════════════
_NUM_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "lam": 5, "sau": 6,
              "bay": 7, "tam": 8, "chin": 9, "muoi": 10, "nua": 0.5}


def _vi_number(tokens: list[str]) -> float | None:
    """'ba muoi' → 30, 'muoi lam' → 15, 'bon lam' → 45, '45' → 45."""
    if not tokens:
        return None
    if re.fullmatch(r"\d+(?:[.,]\d+)?", tokens[0]):
        return float(tokens[0].replace(",", "."))
    vals = [_NUM_WORDS.get(t) for t in tokens[:3]]
    if vals[0] is None:
        return None
    if tokens[0] == "muoi":
        return 10 + (vals[1] if len(vals) > 1 and vals[1] and vals[1] < 10 else 0)
    if len(tokens) > 1 and tokens[1] == "muoi":
        return vals[0] * 10 + (vals[2] if len(vals) > 2 and vals[2] and vals[2] < 10 else 0)
    if len(tokens) > 1 and tokens[1] in ("lam", "tu", "mot") and vals[0] >= 2:
        return vals[0] * 10 + _NUM_WORDS[tokens[1]]
    return vals[0]


def _has(norm: str, *phrases) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", norm) for p in phrases)


def parse_command(text: str) -> dict | None:
    """Lệnh điều khiển hệ thống (so theo ranh giới từ trên câu đã bỏ dấu)."""
    if not text:
        return None
    norm = " ".join(w[0] for w in words_with_spans(text))

    m = re.search(r"(?<!\w)(?:hen gio|dat gio|nhac minh sau|nhac toi sau|timer|bao thuc)\s+(.+)", norm)
    if m:
        toks = m.group(1).split()
        num_tokens = []
        for t in toks:
            if t in ("phut", "tieng", "gio", "minute", "minutes", "hour", "hours", "m", "h"):
                break
            num_tokens.append(t)
        val = _vi_number(num_tokens)
        unit = toks[len(num_tokens)] if len(num_tokens) < len(toks) else "phut"
        if val:
            minutes = int(round(val * 60 if unit in ("tieng", "gio", "hour", "hours", "h") else val))
            minutes = max(1, min(1440, minutes))
            msg = f"Ok, mình hẹn giờ {minutes} phút cho bạn nhé."
            return {"action": "start_timer", "minutes": minutes, "reply": msg, "reply_speech": msg}

    table = [
        ("stop_timer", ("tat hen gio", "dung hen gio", "huy hen gio", "stop timer", "cancel timer"),
         "Mình đã tắt hẹn giờ rồi nhé."),
        ("camera_on", ("bat camera", "mo camera", "bat cam", "mo cam", "turn on camera", "open camera",
                       "start camera", "bat webcam"), "Mình bật camera rồi, bạn ngồi thẳng nhé."),
        ("camera_off", ("tat camera", "dong camera", "tat cam", "dong cam", "turn off camera",
                        "close camera", "stop camera", "tat webcam"), "Mình tắt camera rồi nhé."),
        ("set_manual", ("che do thu cong", "sang thu cong", "bat manual", "manual mode",
                        "che do phan mem", "sang phan mem", "che do 2", "che do hai"),
         "Mình chuyển sang chế độ phần mềm, bạn bấm bật camera để bắt đầu nhé."),
        ("set_auto", ("che do tu dong", "sang tu dong", "bat auto", "auto mode",
                      "che do phan cung", "sang phan cung", "che do 1", "che do mot"),
         "Mình chuyển sang chế độ phần cứng, cảm biến sẽ canh tư thế cho bạn, không cần camera."),
        ("reset_arduino", ("reset esp32", "reset esp", "khoi dong lai esp32", "dat lai esp32",
                           "reset arduino", "khoi dong lai arduino", "ket noi lai arduino",
                           "reset cam bien"), "Mình đang khởi động lại cảm biến."),
    ]
    for action, phrases, reply in table:
        if _has(norm, *phrases):
            return {"action": action, "reply": reply, "reply_speech": reply}
    return None


_CHIT_CHAT = {
    "thanks": (("cam on", "thank you", "thanks", "cam on ban", "cam on nhe"),
               ["Không có gì đâu bạn!", "Có gì cứ gọi mình nhé.", "Rất vui được giúp bạn."]),
    "bye": (("tam biet", "bye", "goodbye", "hen gap lai", "thoi nhe", "thoi"),   # thường đã bắt ở "exit"
            ["Tạm biệt bạn, nhớ giữ lưng thẳng nhé!", "Hẹn gặp lại bạn nhé."]),
    "ok": (("ok", "oke", "okay", "duoc roi", "tot", "hay qua", "tuyet", "uh", "u", "vang", "da"),
           ["Ok bạn!", "Tuyệt, mình ở đây nếu bạn cần nhé."]),
}


# Lệnh "im đi / dừng lại": dừng ĐỌC ngay nhưng vẫn giữ phiên hội thoại (khớp theo ranh giới từ trên câu đã bỏ dấu).
# PHẢI giống STOP_PHRASES trong static/js/wake.js (có test đồng bộ).
STOP_PHRASES = ("im di", "dung doc", "dung lai", "stop", "shut up", "tat giong", "im lang",
                "thoi dung", "dung noi", "ngung doc", "ngung noi")

# Câu kết thúc phiên hội thoại → chào ngắn rồi quay về chế độ CHỈ nghe wake word.
# PHẢI giống EXIT_PHRASES trong static/js/wake.js (có test đồng bộ).
EXIT_PHRASES = ("tam biet", "ket thuc", "cam on het", "thoat", "bye", "goodbye",
                "hen gap lai", "thoi", "thoi nhe", "thoi nha", "thoi du roi", "khong can nua",
                "ket thuc hoi thoai", "ngung lai", "het roi")
# Câu có các từ hỏi này là CÂU HỎI, không phải lệnh dừng / kết thúc ("dừng lại có tốt không").
# PHẢI giống EXIT_QUESTION_MARKERS trong static/js/wake.js.
_COMMAND_QUESTION_MARKERS = ("tai sao", "vi sao", "sao", "gi", "the nao", "lam sao", "khong",
                             "bao nhieu", "nhu the nao", "co nen")
_TAIL_PARTICLES = {"nhe", "nha", "a", "ban", "nhe ban", "di", "ma", "nghe", "roi"}
_EXIT_REPLIES = ["Tạm biệt bạn, cần gì cứ gọi mình nhé!", "Ok, mình nghỉ đây. Cần thì gọi \"Xin chào\" nhé.",
                 "Hẹn gặp lại bạn, nhớ giữ lưng thẳng nhé!"]
_SORRY_VI = "Mình chưa trả lời được, bạn nói lại giúp mình nhé."
_SORRY_EN = "Sorry, I couldn't answer that. Could you say it again?"


def _looks_like_question(text: str, joined: str) -> bool:
    return "?" in (text or "") or any(_has(joined, m) for m in _COMMAND_QUESTION_MARKERS)


def is_stop_command(text: str) -> bool:
    """Câu ngắn (≤ 6 từ) chứa cụm dừng đọc ("im đi", "dừng lại") → dừng đọc. Câu hỏi thì không."""
    norm_tokens = [w[0] for w in words_with_spans(text)]
    if not norm_tokens or len(norm_tokens) > 6:
        return False
    joined = " ".join(norm_tokens)
    if _looks_like_question(text, joined):
        return False
    return any(_has(joined, p) for p in STOP_PHRASES)


def is_exit_command(text: str) -> bool:
    """
    "Tạm biệt", "thôi nhé", "cảm ơn, tạm biệt" → kết thúc phiên.
    Không nhận nhầm câu hỏi có chứa các từ đó ("tạm biệt tiếng Anh là gì", "thôi việc thì sao").
    """
    if "?" in (text or ""):
        return False
    toks = [w[0] for w in words_with_spans(text)]
    if not toks or len(toks) > 6:
        return False
    while len(toks) > 1 and toks[-1] in _TAIL_PARTICLES:   # bỏ "nhé", "nha", "bạn"… ở cuối
        toks = toks[:-1]
    joined = " ".join(toks)
    if joined in EXIT_PHRASES:
        return True
    if _looks_like_question("", joined):
        return False
    # cụm nhiều từ ở đầu hoặc cuối câu ngắn: "cảm ơn nhé, tạm biệt", "tạm biệt bạn nhé"
    return any(" " in p and (joined.startswith(p + " ") or joined.endswith(" " + p))
               for p in EXIT_PHRASES)


def classify_intent(query: str, is_wake: bool) -> tuple[str, dict | None]:
    """
    Ý định của câu (đã bỏ wake word):
      wake_only (chỉ gọi tên) · command (bật cam, hẹn giờ…) · stop (im đi, dừng lại, dừng đọc…)
      · exit (tạm biệt, thôi → đóng phiên) · chit_chat (cảm ơn, ok…) · question (gọi AI)
      · none (không có gì).
    Thứ tự: command trước stop ("tắt hẹn giờ" là lệnh), stop/exit trước chit_chat.
    Mọi câu còn lại — kể cả câu hỏi ngắn không có dấu "?" ("đau lưng", "còn cổ") — là question.
    """
    q = (query or "").strip()
    norm_tokens = [w[0] for w in words_with_spans(q)]
    if not norm_tokens:
        return ("wake_only" if is_wake else "none"), None
    cmd = parse_command(q)
    if cmd:
        return "command", cmd
    if is_stop_command(q):
        return "stop", None
    if is_exit_command(q):
        return "exit", {"kind": "bye"}
    joined = " ".join(norm_tokens)
    for kind, (phrases, _) in _CHIT_CHAT.items():
        if joined in phrases:
            return "chit_chat", {"kind": kind}
    return "question", None


# ═════════════════════════════════════════════════════════════════════════════
#  MỘT LƯỢT HỘI THOẠI
# ═════════════════════════════════════════════════════════════════════════════
_GREETINGS_VI = ["Mình đây, bạn hỏi gì nào?", "Có mình đây! Bạn muốn hỏi gì?",
                 "Mình nghe nè, bạn nói đi."]
_GREETINGS_EN = ["I'm here, what do you need?", "Yes? I'm listening."]
# Phiên hội thoại: sau wake word, mọi câu đều được trả lời; im lặng chừng này giây thì đóng phiên.
CONVERSATION_IDLE_SEC = 28
FOLLOWUP_WINDOW_SEC = CONVERSATION_IDLE_SEC   # tên cũ, giữ để không vỡ code cũ
MAX_TEXT_CHARS = 500


def _ms(a, b):
    return int(round((b - a) * 1000))


NEAR_WAKE_TOKEN = 0.77      # từ nghe sai phải giống từ gốc ít nhất chừng này ("sin" ≈ "xin")


def is_near_wake(text: str) -> bool:
    """
    Câu ngắn GẦN giống một cụm gọi tên nhiều từ — Whisper nghe sai ("sin chào", "hây AI"):
    cùng số từ, ít nhất một từ khớp hẳn, từ còn lại (≥ 3 chữ cái) giống ≥ 0,77.
    Dùng để xin lỗi "chưa nghe rõ" thay vì im lặng; câu vu vơ ("anh ơi", "xin lỗi", "ok ạ") không tính.
    """
    norm = [w[0] for w in words_with_spans(text)]
    for phrase in WAKE_PHRASES:
        ptoks = phrase.split()
        if len(ptoks) < 2 or len(norm) != len(ptoks):
            continue
        sims = [jaro_winkler(a, b) for a, b in zip(norm, ptoks)]
        misses = [(a, b) for a, b, s in zip(norm, ptoks, sims) if s < 1.0]
        if (misses and len(misses) < len(ptoks) and min(sims) >= NEAR_WAKE_TOKEN
                and all(len(a) >= 3 and len(b) >= 3 for a, b in misses)):
            return True
    return False


def _no_wake_result(text: str, timings: dict, t0: float) -> dict:
    """Câu không có wake word (và không trong phiên hội thoại) → không gọi AI. near_wake: nghe gần giống tên."""
    timings["total_ms"] = _ms(t0, time.perf_counter())
    return {"success": True, "intent": "none", "text": text, "is_wake_word": False,
            "near_wake": is_near_wake(text),
            "action": None, "reply": "", "reply_speech": "", "followup_window_sec": 0,
            "conversation": False, "conversation_idle_sec": 0, "timings": timings}


def _ask_llm(query: str, context: dict, session_id: str, read_math: bool, memory_user: str,
             english: bool, timings: dict) -> tuple[str, str]:
    """Gọi LLM chế độ giọng nói; lỗi hoặc rỗng → câu xin lỗi ngắn (không bao giờ im lặng)."""
    from groq_chatbot import get_chat_response  # import muộn để test offline
    import posture_memory
    t_llm = time.perf_counter()
    try:
        display, speech = get_chat_response(
            query, context=context, session_id=session_id,
            memory_context=posture_memory.get_sessions_for_prompt(5, user_id=memory_user),
            read_math=read_math, voice=True, user_id=memory_user)
    except Exception as e:
        print(f"[Voice] LLM error: {type(e).__name__}")
        display = speech = ""
    timings["llm_ms"] = _ms(t_llm, time.perf_counter())
    if not (display or "").strip():
        display = speech = _SORRY_EN if english else _SORRY_VI
    return display, (speech or display)


def _respond(text: str, lang: str, context: dict, session_id: str, followup: bool, read_math: bool,
             memory_user: str, require_wake: bool, timings: dict, t0: float) -> dict:
    """
    Phần dùng chung của process_turn (từ âm thanh) và process_text_turn (từ văn bản):
    tìm wake word → ý định → thực hiện / gọi AI → kết quả + độ trễ.
    followup=True: đang trong PHIÊN HỘI THOẠI → không cần wake word, câu nào cũng được trả lời.
    require_wake=False: trình duyệt đã nghe thấy wake word cục bộ (X-Skip-Wake) hoặc chế độ cũ.
    Kết quả có "conversation" (phiên còn mở sau lượt này) và "conversation_idle_sec".
    """
    wake = detect_wake_word(text)
    if not wake.found and require_wake and not followup:
        return _no_wake_result(text, timings, t0)

    query = wake.remainder if wake.found else text
    in_session = wake.found or followup or not require_wake
    intent, data = classify_intent(query, in_session)
    english = lang == "en"
    res = {"success": True, "text": text, "query": query, "intent": intent,
           "is_wake_word": wake.found, "wake_phrase": wake.phrase, "language": lang or "vi",
           "action": None, "action_data": None, "followup_window_sec": CONVERSATION_IDLE_SEC,
           "conversation": True, "conversation_idle_sec": CONVERSATION_IDLE_SEC}

    if intent == "command":
        res.update(action=data["action"], action_data=data, reply=data["reply"], reply_speech=data["reply_speech"])
    elif intent == "stop":
        # Trình duyệt huỷ TTS, không đọc gì thêm; phiên vẫn mở để hỏi tiếp
        res.update(action="stop_speaking", reply="", reply_speech="")
    elif intent == "exit":
        bye = "Bye! Call me anytime." if english else random.choice(_EXIT_REPLIES)
        res.update(action="end_conversation", reply=bye, reply_speech=bye)
    elif intent == "wake_only":
        g = random.choice(_GREETINGS_EN if english else _GREETINGS_VI)
        res.update(action="greeting", reply=g, reply_speech=g)
    elif intent == "chit_chat" and data and data.get("kind") in _CHIT_CHAT:
        reply = random.choice(_CHIT_CHAT[data["kind"]][1])
        res.update(action="chit_chat", reply=reply, reply_speech=reply)
    elif intent == "none":
        res.update(reply="", reply_speech="")
    else:
        display, speech = _ask_llm(query, context, session_id, read_math, memory_user, english, timings)
        res.update(action="chat_reply", intent="question" if intent == "question" else "chit_chat",
                   reply=display, reply_speech=speech)

    if intent in ("exit", "none"):
        res.update(followup_window_sec=0, conversation=False, conversation_idle_sec=0)
    timings["total_ms"] = _ms(t0, time.perf_counter())
    res["timings"] = timings
    # Chỉ log ý định + độ trễ, KHÔNG log nội dung lời nói
    print(f"[Voice] {res['intent']:<9} vad={timings['vad_ms']}ms stt={timings['stt_ms']}ms "
          f"llm={timings['llm_ms']}ms total={timings['total_ms']}ms")
    return res


def process_turn(audio_bytes: bytes, filename: str, context: dict, session_id: str = "voice-turn",
                 followup: bool = False, read_math: bool = False, client_vad_ms=None,
                 require_wake: bool = True, memory_user: str = "default") -> dict:
    """
    Một lượt từ ÂM THANH: Whisper → _respond().
    followup=True: đang trong phiên hội thoại (X-Conversation / X-Followup) → không cần wake word.
    require_wake=False: trình duyệt đã nghe thấy wake word (header X-Skip-Wake) hoặc chế độ cũ
    (/api/voice/command) — mọi câu nói đều được xử lý.
    """
    from groq_chatbot import transcribe_audio_ex  # import muộn để test offline

    t0 = time.perf_counter()
    # transcribe_audio_ex đã lọc ảo giác Whisper ("Hãy subscribe cho kênh…") → "" như không nghe thấy
    text, lang = transcribe_audio_ex(audio_bytes, filename, key=session_id)
    timings = {"vad_ms": _safe_int(client_vad_ms), "stt_ms": _ms(t0, time.perf_counter()),
               "llm_ms": 0, "total_ms": 0, "channel": "audio"}
    if not text:
        timings["total_ms"] = _ms(t0, time.perf_counter())
        return {"success": False, "error": "Mình chưa nghe rõ, bạn nói lại giúp mình nhé.",
                "intent": "none", "text": "", "timings": timings}
    return _respond(text, lang, context, session_id, followup, read_math, memory_user,
                    require_wake, timings, t0)


def _guess_language(text: str) -> str:
    """Có dấu tiếng Việt → vi; nhiều từ tiếng Anh thông dụng → en (không cần thư viện ngoài)."""
    if re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", text, re.I):
        return "vi"
    words = re.findall(r"[a-z]+", text.lower())
    en = sum(w in ("the", "is", "are", "what", "how", "why", "you", "my", "please", "can") for w in words)
    return "en" if words and en >= 1 and en / len(words) >= 0.2 else "vi"


def process_text_turn(text: str, context: dict, session_id: str = "voice-turn", followup: bool = False,
                      read_math: bool = False, memory_user: str = "default", skip_wake: bool = False,
                      language: str | None = None, client_wait_ms=None) -> dict:
    """
    Một lượt từ VĂN BẢN (trình duyệt đã nhận dạng giọng nói bằng SpeechRecognition): bỏ hẳn Whisper.
    skip_wake=True: trình duyệt đã nghe thấy wake word cục bộ → không đòi wake word nữa.
    Trả về CÙNG cấu trúc với process_turn().
    """
    t0 = time.perf_counter()
    text = (text or "").strip()[:MAX_TEXT_CHARS]
    timings = {"vad_ms": _safe_int(client_wait_ms), "stt_ms": 0, "llm_ms": 0, "total_ms": 0,
               "channel": "text"}
    import stt_filter
    if text and stt_filter.is_hallucination(text, None, key=session_id):
        text = ""                     # câu rác / chỉ từ đệm → KHÔNG gửi vào AI, không đọc, không hiện
    if not text:
        timings["total_ms"] = _ms(t0, time.perf_counter())
        return {"success": False, "error": "Mình chưa nghe rõ, bạn nói lại giúp mình nhé.",
                "intent": "none", "text": "", "timings": timings}
    lang = (language or "")[:5].lower() or _guess_language(text)
    return _respond(text, lang, context, session_id, followup, read_math, memory_user,
                    not skip_wake, timings, t0)


def _safe_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None
