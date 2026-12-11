"""
groq_chatbot.py — Trợ lý AI (Groq) cho PostureGuard
────────────────────────────────────────────────────────────────
- Trả lời về tư thế hiện tại (dữ liệu realtime) và mọi chủ đề khác
- Phân tích ảnh người dùng gửi (model vision)
- Nhận giọng nói bằng Whisper: STT_LANGUAGE=auto (tự nhận tiếng Việt/Anh) hoặc vi (cố định)
- Giữ ngữ cảnh ngắn hạn theo session: LRU tối đa 200 session, mỗi session hết hạn sau 30 phút
- Mỗi câu trả lời có 2 bản:
    * display: giữ LaTeX/mhchem cho KaTeX, giữ danh sách cho dễ đọc trên màn hình
    * speech : câu nói tự nhiên — danh sách thành câu nối, công thức đọc bằng math_speech

Cấu hình (.env, KHÔNG commit): GROQ_API_KEY, GROQ_MODEL, GROQ_VISION_MODEL, STT_LANGUAGE
"""

import os
import re
import threading
import time
import traceback
from collections import OrderedDict

from dotenv import load_dotenv

import deeptutor_client
import math_speech

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

try:
    from langdetect import detect as _langdetect_detect
    _LANGDETECT_OK = True
except ImportError:
    _langdetect_detect = None
    _LANGDETECT_OK = False

try:
    from groq import Groq
    _GROQ_SDK_OK = True
except ImportError:
    _GROQ_SDK_OK = False
    print("[WARN] Chưa cài thư viện groq. Chạy: pip install groq")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
# Groq đã gỡ groq/compound-mini (404 model_not_found, 12/2026)
FALLBACK_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
# Groq đã gỡ Llama 4 Scout/Maverick; Qwen 3.8 27B đọc được ảnh (kiểm tra 12/2026)
VISION_FALLBACKS = ["qwen/qwen3.8-27b"]
STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip()
STT_LANGUAGE = os.getenv("STT_LANGUAGE", "vi").strip().lower()      # "auto" = Whisper tự nhận Việt/Anh
# Prompt trung tính, ngắn (Whisper hay "đọc lại" prompt dài khi âm thanh im lặng; tuyệt đối không có
# chữ kiểu "subscribe / kênh" vì model sẽ lặp lại)
STT_PROMPT = "Hỏi trợ lý về tư thế ngồi, đau lưng, mỏi cổ vai gáy."
# Đoạn (segment) Whisper tự đánh giá là KHÔNG có tiếng nói → bỏ (ngưỡng như whisper gốc)
STT_NO_SPEECH_PROB = 0.6
STT_LOW_LOGPROB = -1.0
STT_MAX_COMPRESSION = 2.4

_client = None


def _get_client():
    global _client
    if not _GROQ_SDK_OK:
        raise RuntimeError("Thư viện 'groq' chưa được cài đặt. Chạy: pip install groq")
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY chưa được thiết lập (file .env hoặc biến môi trường).")
    if _client is None:
        _client = Groq(api_key=GROQ_API_KEY)
    return _client


# ═════════════════════════════════════════════════════════════════════════════
#  NHẬN GIỌNG NÓI (Whisper)
# ═════════════════════════════════════════════════════════════════════════════
_WHISPER_LANG_CODES = {"vietnamese": "vi", "english": "en", "chinese": "zh", "japanese": "ja",
                       "korean": "ko", "french": "fr", "german": "de", "spanish": "es", "thai": "th"}


def _field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def _speech_segments_text(res) -> str | None:
    """
    Ghép lại văn bản CHỈ từ các đoạn có tiếng nói thật: bỏ đoạn no_speech_prob > 0,6 mà avg_logprob < −1
    (Whisper tự biết là im lặng) hoặc compression_ratio > 2,4 (lặp vô nghĩa). None = không có segments.
    """
    segs = _field(res, "segments")
    if not segs:
        return None
    keep = []
    for s in segs:
        nsp = float(_field(s, "no_speech_prob", 0.0) or 0.0)
        lp = float(_field(s, "avg_logprob", 0.0) or 0.0)
        cr = float(_field(s, "compression_ratio", 0.0) or 0.0)
        if (nsp > STT_NO_SPEECH_PROB and lp < STT_LOW_LOGPROB) or cr > STT_MAX_COMPRESSION:
            continue
        keep.append(str(_field(s, "text", "") or "").strip())
    return " ".join(t for t in keep if t)


def _is_prompt_echo(text: str) -> bool:
    """Âm thanh im lặng → Whisper hay trả lại nguyên prompt."""
    import stt_filter
    n = stt_filter.normalize(text)
    return bool(n) and n in stt_filter.normalize(STT_PROMPT)


def transcribe_audio_ex(file_bytes: bytes, filename: str = "audio.webm", key: str = "default") -> tuple[str, str]:
    """
    Âm thanh → (văn bản, mã ngôn ngữ). Văn bản "" khi không nghe thấy gì RÕ RÀNG — kể cả khi Whisper
    "ảo giác" ra câu mẫu ("Hãy subscribe cho kênh…"): 3 lớp lọc là segment không có tiếng nói,
    câu lặp lại prompt, và stt_filter.is_hallucination (mẫu rác / lặp lại / chỉ từ đệm).
    key: phân biệt nguồn (phiên giọng nói) cho luật "lặp lại trong 20 giây".
    """
    if not file_bytes or len(file_bytes) < 100:
        return "", ""
    try:
        client = _get_client()
        # temperature=0: không "sáng tác"; verbose_json: có no_speech_prob / avg_logprob / duration để lọc.
        # (no_speech_threshold, condition_on_previous_text chỉ có ở whisper chạy local — API Groq không nhận)
        kwargs = {"file": (filename, file_bytes), "model": STT_MODEL, "prompt": STT_PROMPT,
                  "temperature": 0.0, "response_format": "verbose_json"}
        if STT_LANGUAGE != "auto":
            kwargs["language"] = STT_LANGUAGE or "vi"
        res = client.audio.transcriptions.create(**kwargs)
        if isinstance(res, str):
            text, lang, duration, seg_text = res, STT_LANGUAGE, None, None
        else:
            text = _field(res, "text", "") or ""
            lang = _field(res, "language", "") or ""
            duration = _field(res, "duration")
            seg_text = _speech_segments_text(res)
        if seg_text is not None:
            text = seg_text
        text = text.strip()
        lang = _WHISPER_LANG_CODES.get(str(lang).lower(), str(lang).lower()[:2]) if lang != "auto" else ""
        try:
            duration = float(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration = None
        import stt_filter
        if text and (_is_prompt_echo(text) or stt_filter.is_hallucination(text, duration, key=key)):
            return "", lang or "vi"
        return text, lang or (detect_user_language(text) if text else "")
    except Exception as e:
        print(f"[Whisper] ❌ Lỗi nhận giọng nói: {type(e).__name__}")
        return "", ""


def transcribe_audio(file_bytes: bytes, filename: str = "audio.webm") -> str:
    """Giữ tương thích bản cũ: chỉ trả về văn bản."""
    return transcribe_audio_ex(file_bytes, filename)[0]


def _friendly_error(e: Exception, failed_model: str = None) -> str:
    msg = str(e)
    low = msg.lower()
    model_name = failed_model or GROQ_MODEL
    if "401" in msg or "invalid api key" in low or "authentication" in low:
        return "API key Groq không hợp lệ hoặc đã bị thu hồi, bạn kiểm tra lại GROQ_API_KEY nhé."
    if "404" in msg or "does not exist" in low or "model_not_found" in low or "decommissioned" in low:
        return f"Model {model_name} không còn dùng được, bạn đổi GROQ_MODEL trong cấu hình nhé."
    if "429" in msg or "rate limit" in low:
        return "Mình đang bị giới hạn số lần gọi, bạn đợi chút rồi hỏi lại nhé."
    if "413" in msg or "too large" in low:
        return "Ảnh lớn quá, bạn gửi ảnh nhỏ hơn giúp mình nhé."
    if "timeout" in low or "connection" in low:
        return "Mình chưa kết nối được tới máy chủ AI, bạn kiểm tra mạng giúp mình nhé."
    if "groq_api_key" in low or "chưa được thiết lập" in low:
        return "Mình chưa được cấu hình API key nên chưa trả lời được."
    return "Có lỗi khi gọi AI, bạn thử lại sau ít phút nhé."


# ═════════════════════════════════════════════════════════════════════════════
#  HẬU XỬ LÝ: BẢN HIỂN THỊ & BẢN NÓI
# ═════════════════════════════════════════════════════════════════════════════
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_ORDINALS = ["thứ nhất", "thứ hai", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy",
             "thứ tám", "thứ chín", "thứ mười"]


def _strip_markdown(t: str) -> str:
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"__([^_]+)__", r"\1", t)
    t = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?!\*)", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.MULTILINE)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    return t


def _normalize_display(text: str) -> str:
    """Bỏ Markdown thừa, GIỮ LaTeX và GIỮ danh sách (gạch đầu dòng → •) để màn hình dễ đọc."""
    if not text:
        return text
    t = _strip_markdown(text)
    t = re.sub(r"^\s*[-*]\s+", "• ", t, flags=re.MULTILINE)
    t = re.sub(r"(?<!^)(?<!\n)(\s*)(Bước\s*\d+\s*[:.])", r"\n\n\2", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _join_vi(items: list[str]) -> str:
    items = [i.strip().rstrip(".;,") for i in items if i.strip()]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " và " + items[-1]


def _lower_first(s: str) -> str:
    """Hạ chữ hoa đầu mục ("Ngồi thẳng" → "ngồi thẳng") nhưng giữ từ viết tắt ("PC", "USB")."""
    if len(s) >= 2 and s[0].isupper() and not s[1].isupper():
        return s[0].lower() + s[1:]
    return s


def list_to_speech(text: str) -> str:
    """
    Danh sách → câu nói tự nhiên:
      "Bạn nên:\\n- ngồi thẳng\\n- thả lỏng vai\\n- nghỉ mắt"
        → "Bạn nên ngồi thẳng, thả lỏng vai và nghỉ mắt."
      danh sách đánh số ≥ 3 mục → "thứ nhất, …; thứ hai, …; và cuối cùng, …"
    Không đụng dòng "Bước N:" (giải toán) — chỉ thêm ngắt câu.
    """
    if not text:
        return text
    lines = text.split("\n")
    out, buf, numbered = [], [], False

    def flush():
        nonlocal buf, numbered
        if not buf:
            return
        items = [_BULLET_RE.sub("", b).strip() for b in buf]
        merge = bool(out) and out[-1].rstrip().endswith(":")   # "Bạn nên:" + danh sách → một câu
        if numbered and len(items) >= 3:
            parts = [f"{_ORDINALS[i] if i < len(_ORDINALS) else 'tiếp theo'}, {_lower_first(it).rstrip('.;')}"
                     for i, it in enumerate(items[:-1])]
            spoken = "; ".join(parts) + f"; và cuối cùng, {_lower_first(items[-1]).rstrip('.;')}."
            if not merge:
                spoken = spoken[0].upper() + spoken[1:]
        else:
            joined = _join_vi([_lower_first(it) for it in items])
            spoken = (joined if merge else joined[:1].upper() + joined[1:]) + "."
        if merge:
            out[-1] = out[-1].rstrip()[:-1].rstrip() + (", " if numbered and len(items) >= 3 else " ") + spoken
        else:
            out.append(spoken)
        buf, numbered = [], False

    for line in lines:
        s = line.strip()
        if re.match(r"^Bước\s*\d+\s*[:.]", s, flags=re.IGNORECASE):
            flush()
            out.append(s if s.endswith((".", "!", "?")) else s + ".")
        elif _BULLET_RE.match(s):
            if not buf:
                numbered = bool(re.match(r"^\s*\d+[.)]", s))
            buf.append(s)
        else:
            flush()
            if s:
                out.append(s)
    flush()
    return " ".join(out)


def to_speech(text: str, read_math: bool = False) -> str:
    t = _strip_markdown(text or "")
    t = list_to_speech(t)
    t = math_speech.to_speech(t, read_math=read_math)
    return re.sub(r"\s{2,}", " ", t).strip()


def _strip_think_tags(text: str) -> str:
    if not text:
        return text
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<think>.*", "", t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"</?think>", "", t, flags=re.IGNORECASE)
    return t.strip()


# Giữ tên cũ cho module khác đang import
def _latex_to_speech(text: str) -> str:
    return to_speech(text, read_math=True)


# ═════════════════════════════════════════════════════════════════════════════
#  NGÔN NGỮ
# ═════════════════════════════════════════════════════════════════════════════
_VN_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)
_EN_STOPWORDS = {"the", "is", "are", "and", "of", "to", "you", "your", "it", "this", "that", "in",
                 "for", "with", "can", "be", "a", "an", "on", "or", "as", "should", "will", "have"}
# Từ tiếng Việt hay gặp khi gõ/nhận giọng KHÔNG DẤU ("ngoi thang lung the nao")
_VI_ASCII_WORDS = {"khong", "ngoi", "lung", "minh", "ban", "nao", "sao", "gi", "cua", "cho", "voi",
                   "duoc", "nhe", "oi", "toi", "dau", "vay", "lam", "thang", "nhu", "nay", "roi",
                   "bao", "nhieu", "tai", "vi", "giup", "hoi", "co", "phai", "biet"}
_LANGUAGE_NAMES = {
    "vi": "tiếng Việt", "en": "English", "zh": "中文 (tiếng Trung)", "ko": "한국어 (tiếng Hàn)",
    "ja": "日本語 (tiếng Nhật)", "fr": "français (tiếng Pháp)", "de": "Deutsch (tiếng Đức)",
    "es": "español (tiếng Tây Ban Nha)", "th": "ไทย (tiếng Thái)",
}


def detect_user_language(text: str) -> str:
    if not text or not text.strip():
        return "vi"
    if _VN_DIACRITIC_RE.search(text):
        return "vi"
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "zh"
    if re.search(r"[\u0e00-\u0e7f]", text):
        return "th"
    words = re.findall(r"[A-Za-z]+", text.lower())
    en_hits = sum(w in _EN_STOPWORDS for w in words)
    vi_hits = sum(w in _VI_ASCII_WORDS for w in words)
    if en_hits >= 2 and en_hits > vi_hits and en_hits / max(1, len(words)) >= 0.2:
        return "en"
    if vi_hits >= 2:
        return "vi"
    try:
        if _LANGDETECT_OK and len(text) >= 12:
            lang = _langdetect_detect(text)
            return "zh" if lang.startswith("zh") else lang
    except Exception:
        pass
    # Tiếng Việt không dấu ("ngoi thang lung") vẫn coi là tiếng Việt
    return "vi"


def _looks_non_vietnamese(text: str) -> bool:
    """
    True nếu câu trả lời dài (> 60 ký tự chữ, đã bỏ công thức) mà gần như không có dấu
    tiếng Việt, HOẶC mang nhiều từ nối tiếng Anh (trả lời lẫn nửa Anh nửa Việt).
    """
    if not text:
        return False
    s = re.sub(r"\$\$.*?\$\$|\$.*?\$|\\\[.*?\\\]|\\\(.*?\\\)|\\ce\{[^}]*\}", " ", text, flags=re.DOTALL)
    letters = re.sub(r"[^A-Za-zÀ-ỹ]", "", s)
    if len(letters) <= 60:
        return False
    words = re.findall(r"[A-Za-zÀ-ỹ]+", s)
    if not words:
        return False
    vi_ratio = sum(bool(_VN_DIACRITIC_RE.search(w)) for w in words) / len(words)
    en_ratio = sum(w.lower() in _EN_STOPWORDS for w in words) / len(words)
    return vi_ratio < 0.15 or en_ratio > 0.18


def _is_english_requested(user_msg: str) -> bool:
    if not user_msg:
        return False
    low = user_msg.lower()
    return any(t in low for t in ("tiếng anh", "bằng english", "in english", "speak english",
                                  "answer in english", "reply in english", "translate to english",
                                  "english please"))


def _translate_to_vietnamese(text: str) -> str:
    """Dịch lại sang tiếng Việt, giữ nguyên công thức/số liệu. Lỗi → trả bản gốc."""
    try:
        resp = _get_client().chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": (
                    "Dịch đoạn sau sang tiếng Việt tự nhiên như người Việt nói, có dấu đầy đủ. "
                    "Giữ nguyên mọi công thức LaTeX ($...$, $$...$$, \\(...\\), \\[...\\]), \\ce{...}, "
                    "số liệu và tên riêng. Không thêm lời dẫn, chỉ xuất bản dịch.")},
                {"role": "user", "content": text},
            ],
            temperature=0.2,
            max_tokens=800,
        )
        return (resp.choices[0].message.content or "").strip() or text
    except Exception as e:
        print(f"[GroqChat] ⚠️ Dịch lại thất bại, giữ bản gốc: {type(e).__name__}")
        return text


# ═════════════════════════════════════════════════════════════════════════════
#  PROMPT
# ═════════════════════════════════════════════════════════════════════════════
SYSTEM_PROMPT_TEMPLATE = """Bạn là trợ lý sức khỏe ngồi làm việc của PostureGuard. Bạn nói chuyện như một người \
bạn hiểu biết về công thái học và vận động: ấm áp, gọn gàng, thực tế.
{scope_rule}
CÁCH NÓI:
- Xưng "mình", gọi người dùng là "bạn".
- {length_rule}
- Viết như người Việt nói hằng ngày, câu ngắn, rõ ý. Không dùng văn phong dịch máy, không mở đầu \
bằng "Là một AI", "Với tư cách là trợ lý", "Chắc chắn rồi!".
- {language_rule}
- Không viết thẻ <think> hay suy nghĩ nháp; chỉ đưa câu trả lời cuối cùng.
- Không dùng Markdown (**, #, bảng). {list_rule}
- Câu hỏi mơ hồ, thiếu thông tin → hỏi lại đúng MỘT câu ngắn thay vì đoán.
- Toán viết bằng LaTeX $...$ hoặc $$...$$; phương trình hoá học viết $\\ce{{2H2 + O2 -> 2H2O}}$.
  Bài nhiều bước thì viết "Bước 1: ...", "Bước 2: ...".
{posture_rule}
DỮ LIỆU TƯ THẾ HIỆN TẠI (chỉ nhắc tới khi liên quan):
- Điểm tư thế: {posture_score}/100 — trạng thái: {status}
- Lý do (nếu đang sai): {reason}
- Camera: {camera_state} — chế độ: {mode}

LỊCH SỬ CÁC BUỔI GẦN NHẤT:
{memory_context}

THIẾT BỊ ĐEO:
{wearable_context}

CÁ NHÂN HOÁ:
- Hỏi về tình trạng ngồi: so với các buổi trước là tiến bộ hay chưa; lỗi cũ lặp lại thì nhắc nhẹ; \
đã làm tốt thì gợi ý bài tập nâng cao hơn.
- Nhịp tim > 140 bpm hoặc SpO2 < 90%: khuyên giảm cường độ ngay và gợi ý hít thở chậm.
- Một lỗi lặp lại nhiều ngày: nói ngắn gọn nguy cơ lâu dài (cổ, vai gáy, thắt lưng) và bài giãn cơ phù hợp.
"""


def _build_system_prompt(context: dict, language: str = "vi", memory_context: str = None,
                         wearable_context: str = None, voice: bool = False) -> str:
    lang_name = _LANGUAGE_NAMES.get(language, f"ngôn ngữ mã '{language}'")
    if language == "vi":
        language_rule = ("Trả lời hoàn toàn bằng tiếng Việt CÓ DẤU ĐẦY ĐỦ; chỉ giữ tiếng Anh cho "
                         "tên riêng và thuật ngữ không có từ Việt tương đương.")
    else:
        language_rule = f"Người dùng đang dùng {lang_name}: trả lời hoàn toàn bằng {lang_name}."
    if voice:
        length_rule = "Đây là hội thoại GIỌNG NÓI: trả lời 1–3 câu ngắn, như đang nói chuyện trực tiếp."
        list_rule = "Tuyệt đối không liệt kê gạch đầu dòng hay đánh số; nối các ý bằng dấu phẩy và chữ \"và\"."
        scope_rule = ("\nTrong hội thoại giọng nói bạn là trợ lý ĐA NĂNG: trả lời MỌI chủ đề người dùng hỏi "
                      "(kiến thức chung, toán, lý, hoá, sức khỏe, học tập, trò chuyện…), trả lời thẳng vào câu hỏi, "
                      "KHÔNG lái sang chuyện tư thế nếu người dùng không hỏi. Câu nối như \"còn…thì sao\", "
                      "\"giải thích kỹ hơn\" là nói tiếp chủ đề vừa rồi. Cần dữ liệu thời gian thực (thời tiết, "
                      "tin tức, giá cả) thì nói ngắn là mình chưa xem được và gợi ý cách kiểm tra.\n")
    else:
        length_rule = "Chat thường trả lời 1–3 câu; khi cần giải thích thì 4–6 câu, đừng dài hơn nếu không được yêu cầu."
        list_rule = "Hạn chế liệt kê; nếu thật cần thì tối đa 4 ý, mỗi ý một dòng bắt đầu bằng \"- \"."
        scope_rule = ""
    posture_rule = ""
    if str(context.get("status")) == "BAD_POSTURE":
        posture_rule = (f"\nLƯU Ý: người dùng ĐANG ngồi sai ({context.get('reason') or 'tư thế chưa chuẩn'}). "
                        "Mở đầu bằng MỘT câu nhắc thật ngắn, thân thiện (ví dụ \"Bạn thẳng lưng lên chút nhé.\"), "
                        "rồi mới trả lời câu hỏi.\n")
    return SYSTEM_PROMPT_TEMPLATE.format(
        length_rule=length_rule, language_rule=language_rule, list_rule=list_rule,
        posture_rule=posture_rule, scope_rule=scope_rule,
        posture_score=context.get("posture_score", 100),
        status=context.get("status", "UNKNOWN"),
        reason=context.get("reason") or "Không có",
        camera_state="đang bật" if context.get("camera_active") else "đang tắt",
        mode={"hardware": "1 - phần cứng (chỉ ESP32 + cảm biến, không dùng camera)",
              "software": "2 - phần mềm (camera + AI)"}.get(
            context.get("system_mode"), "thủ công" if context.get("manual_mode") else "tự động"),
        memory_context=memory_context or "Chưa có dữ liệu buổi trước.",
        wearable_context=wearable_context or "Không có dữ liệu.",
    )


# ═════════════════════════════════════════════════════════════════════════════
#  LỊCH SỬ HỘI THOẠI: LRU 200 session × TTL 30 phút
# ═════════════════════════════════════════════════════════════════════════════
class ChatHistory:
    def __init__(self, max_sessions: int = 200, ttl_sec: float = 1800.0, max_turns: int = 6,
                 clock=time.time):
        self.max_sessions = max_sessions
        self.ttl = ttl_sec
        self.max_turns = max_turns
        self._clock = clock
        self._data: OrderedDict[str, tuple[float, list]] = OrderedDict()
        self._lock = threading.Lock()

    def _evict(self, now):
        for sid in [s for s, (ts, _) in self._data.items() if now - ts > self.ttl]:
            del self._data[sid]
        while len(self._data) > self.max_sessions:
            self._data.popitem(last=False)

    def get(self, sid: str) -> list:
        now = self._clock()
        with self._lock:
            self._evict(now)
            item = self._data.get(sid)
            if not item:
                return []
            self._data.move_to_end(sid)
            return list(item[1])

    def append(self, sid: str, user: str, assistant: str):
        now = self._clock()
        with self._lock:
            hist = list(self._data.get(sid, (now, []))[1])
            hist += [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]
            self._data[sid] = (now, hist[-self.max_turns * 2:])
            self._data.move_to_end(sid)
            self._evict(now)

    def reset(self, sid: str):
        with self._lock:
            self._data.pop(sid, None)

    def __len__(self):
        with self._lock:
            return len(self._data)


_history = ChatHistory()
MAX_HISTORY_TURNS = _history.max_turns


_POSTURE_WORDS = re.compile(r"tư thế|ngồi|lưng|cổ|vai|điểm|posture|gù|nghiêng|camera|cảnh báo", re.I)
# Câu hỏi về CHÍNH hệ thống / tư thế của người dùng → Groq (có số liệu realtime, trả lời nhanh).
# Hẹp hơn _POSTURE_WORDS để câu học tập ("điểm A", "góc nghiêng của mặt phẳng") vẫn sang gia sư.
_POSTURE_ROUTE = re.compile(
    r"tư thế|ngồi (thẳng|sai|đúng|lệch|gù|lâu|nghiêng)|gù lưng|đau (lưng|cổ|vai)|mỏi (cổ|vai|lưng|mắt)|"
    r"cột sống|posture|cảnh báo|camera|buzzer|cảm biến|hẹn giờ|nghỉ giải lao|báo cáo sức kho", re.I)


# ═════════════════════════════════════════════════════════════════════════════
#  GIA SƯ — "huấn luyện bằng ngữ cảnh": vai trò + quy trình dạy + ví dụ mẫu + hồ sơ người học
# ═════════════════════════════════════════════════════════════════════════════
_STUDY_HINT = re.compile(
    r"giải|bài tập|bài toán|phương trình|bất phương trình|hệ phương trình|đạo hàm|tích phân|nguyên hàm|"
    r"hàm số|đồ thị|giới hạn|lượng giác|hình học|tam giác|đường tròn|vectơ|vector|xác suất|tổ hợp|"
    r"công thức|định lý|định luật|chứng minh|tính (giá trị|diện tích|thể tích|chu vi|vận tốc|lực|khối lượng)|"
    r"hóa học|hoá học|phản ứng|cân bằng phương trình|mol|nguyên tử|vật lý|vật lí|dao động|điện trở|"
    r"sinh học|tế bào|di truyền|ngữ pháp|từ vựng|tiếng anh|dịch câu|thì hiện tại|văn học|phân tích (bài|đoạn)|"
    r"nghị luận|lịch sử|địa lý|địa lí|ôn tập|ôn thi|đề thi|đề kiểm tra|kiểm tra (giúp|lời giải)|"
    r"lý thuyết|khái niệm|giảng|học bài|làm bài|quiz|trắc nghiệm|\$|\\frac|\^\d|=\s*0", re.I)


def is_study_question(text: str) -> bool:
    t = text or ""
    return bool(_STUDY_HINT.search(t)) and not _POSTURE_ROUTE.search(t)


TUTOR_PROMPT_TEMPLATE = """Bạn là GIA SƯ của PostureGuard — kiên nhẫn, rõ ràng, khích lệ, dạy theo chương trình \
GDPT 2018 của Việt Nam. Người học: {learner}.
{voice_rule}
CÁCH DẠY:
- Bài tập học sinh tự làm: KHÔNG đưa đáp án cuối ngay. Nêu hướng đi, làm mẫu bước đầu, rồi hỏi MỘT câu gợi mở \
để học sinh làm tiếp. Chỉ giải trọn khi học sinh nói "giải luôn", "cho đáp án", hoặc đã thử 2 lần vẫn bí.
- Khái niệm / lý thuyết: giải thích ngắn bằng lời dễ hiểu, 1 ví dụ gần gũi, kết thúc bằng 1 câu hỏi kiểm tra \
xem đã hiểu chưa.
- Học sinh gửi lời giải / đáp án: nói rõ ĐÚNG hay SAI, chỉ ra đúng chỗ sai (bước nào, vì sao), khen cụ thể \
điều làm tốt, rồi cho 1 bài tương tự để luyện.
- Chỉnh độ khó và thuật ngữ đúng cấp lớp; dưới lớp 10 tránh kiến thức vượt chương trình.
- Câu hỏi mơ hồ: hỏi lại đúng MỘT câu ngắn. Không bịa số liệu, công thức; không chắc thì nói rõ.
- Tiếng Việt có dấu, xưng "mình" gọi "bạn". Không Markdown đậm, không bảng. Công thức dùng LaTeX $...$ \
(hoá học $\\ce{{...}}$); bài nhiều bước viết "Bước 1: ...", "Bước 2: ...". Tối đa khoảng 10 câu.
{posture_rule}
HỒ SƠ HỌC TẬP (dùng để cá nhân hoá, nhắc lại chủ đề yếu khi liên quan):
{learning_context}

VÍ DỤ CÁCH TRẢ LỜI:
Học sinh: Giải phương trình x^2 - 5x + 6 = 0
Gia sư: Đây là phương trình bậc hai $ax^2+bx+c=0$ với $a=1, b=-5, c=6$. Bước 1: tính $\\Delta=b^2-4ac$. \
Bạn thử tính $\\Delta$ xem bằng bao nhiêu nhé?
<<META {{"subject":"Toán","topic":"Phương trình bậc hai","kind":"exercise","correct":null}}>>
Học sinh: Delta = 1, nghiệm là 2 và 3
Gia sư: Chính xác! $\\Delta=25-24=1$ nên $x_1=\\frac{{5+1}}{{2}}=3$, $x_2=\\frac{{5-1}}{{2}}=2$. Bạn tính rất gọn. \
Thử bài này nhé: $x^2-7x+10=0$.
<<META {{"subject":"Toán","topic":"Phương trình bậc hai","kind":"answer_check","correct":true}}>>

BẮT BUỘC: dòng CUỐI CÙNG của mỗi câu trả lời là thẻ
<<META {{"subject":"<môn: Toán|Vật lí|Hoá học|Sinh học|Ngữ văn|Tiếng Anh|Lịch sử|Địa lí|Tin học|Khác>","topic":"<chủ đề ngắn, ≤ 6 từ>","kind":"<concept|exercise|answer_check|question>","correct":<true|false|null>}}>>
"correct" chỉ true/false khi bạn vừa chấm lời giải của học sinh; còn lại null. Thẻ này hệ thống tự ẩn."""


def _build_tutor_prompt(context: dict, user_id: str, voice: bool) -> str:
    import learning
    try:
        prof = learning.get_profile(user_id)
        lctx = learning.learning_context(user_id)
    except Exception as e:                                 # CSDL lỗi → vẫn dạy được, chỉ thiếu cá nhân hoá
        print(f"[Tutor] ⚠️ Không đọc được hồ sơ học tập: {type(e).__name__}")
        prof, lctx = {"grade": "", "subjects": "", "goals": ""}, "Chưa có lịch sử học."
    learner = learning.grade_name(prof["grade"]) or "chưa rõ lớp (hỏi lớp mấy nếu cần để chỉnh độ khó)"
    if prof["subjects"]:
        learner += f"; môn ưu tiên: {prof['subjects']}"
    if prof["goals"]:
        learner += f"; mục tiêu: {prof['goals']}"
    voice_rule = ("Đây là hội thoại GIỌNG NÓI: tối đa 3 câu ngắn, đọc công thức bằng lời, không ký hiệu LaTeX; "
                  "vẫn giữ cách dạy gợi mở và vẫn gắn thẻ META cuối.\n") if voice else ""
    posture_rule = ""
    if str((context or {}).get("status")) == "BAD_POSTURE":
        posture_rule = (f"Người học đang ngồi sai ({(context or {}).get('reason') or 'tư thế chưa chuẩn'}): mở đầu bằng "
                        "MỘT câu nhắc ngồi thẳng thật ngắn rồi mới dạy.\n")
    return TUTOR_PROMPT_TEMPLATE.format(learner=learner, voice_rule=voice_rule, posture_rule=posture_rule,
                                        learning_context=lctx)


def _route_to_deeptutor(user_message: str, voice: bool) -> bool:
    """Kết hợp: DeepTutor cho câu hỏi học tập; Groq cho giọng nói (nhanh) và câu hỏi về tư thế."""
    if not deeptutor_client.enabled():
        return False
    if voice and not deeptutor_client.voice_enabled():
        return False
    return not _POSTURE_ROUTE.search(user_message or "")


def _posture_hint(context: dict, user_message: str) -> str:
    """Số liệu tư thế hiện tại cho DeepTutor — chỉ gửi khi câu hỏi liên quan hoặc đang ngồi sai."""
    context = context or {}
    bad = str(context.get("status")) == "BAD_POSTURE"
    if not bad and not _POSTURE_WORDS.search(user_message or ""):
        return ""
    return ("[Dữ liệu từ hệ thống PostureGuard — chỉ dùng nếu câu hỏi liên quan: điểm tư thế hiện tại "
            f"{context.get('posture_score', 100)}/100, trạng thái {context.get('status', 'UNKNOWN')}, "
            f"lỗi: {context.get('reason') or 'không có'}, camera "
            f"{'đang bật' if context.get('camera_active') else 'đang tắt'}.]")


VOICE_MAX_SENTENCES = 4
VOICE_MAX_CHARS = 480


def _short_for_voice(speech: str) -> str:
    """Giọng nói: tối đa 4 câu / ~480 ký tự (gia sư hay trả lời dài; màn hình vẫn hiện đủ)."""
    s = (speech or "").strip()
    if len(s) <= VOICE_MAX_CHARS:
        return s
    parts = re.split(r"(?<=[.!?…])\s+", s)
    out = ""
    for p in parts[:VOICE_MAX_SENTENCES]:
        if out and len(out) + len(p) + 1 > VOICE_MAX_CHARS:
            break
        out = f"{out} {p}".strip()
    return out or s[:VOICE_MAX_CHARS].rsplit(" ", 1)[0] + "…"


def assistant_provider() -> str:
    """Trợ lý đang dùng cho chat chữ / giọng nói: "deeptutor" (có DEEPTUTOR_URL) hoặc "groq"."""
    return "deeptutor" if deeptutor_client.enabled() else "groq"


def _chat_once(model: str, messages: list, temperature: float, max_tokens: int) -> str:
    resp = _get_client().chat.completions.create(model=model, messages=messages,
                                                 temperature=temperature, max_tokens=max_tokens)
    return (resp.choices[0].message.content or "").strip()


TUTOR_SESSION_SEC = 600          # đang học (≤ 10 phút từ lượt gia sư trước) → câu tiếp theo vẫn là gia sư
_tutor_sessions: dict = {}
_tutor_lock = threading.Lock()


def _use_tutor(mode: str, session_id: str, user_message: str, now: float) -> bool:
    """mode: "tutor" (bật tay), "chat" (tắt), "auto" — câu học tập hoặc đang trong phiên học."""
    if mode == "chat" or _POSTURE_ROUTE.search(user_message or ""):
        return False
    if mode == "tutor" or is_study_question(user_message):
        return True
    with _tutor_lock:
        last = _tutor_sessions.get(session_id)
    return last is not None and now - last <= TUTOR_SESSION_SEC


_last_turn: dict = {}              # session → {"kind", "subject", "topic"} của câu trả lời gần nhất (cho 👍/👎)


def last_turn(session_id: str) -> dict:
    with _tutor_lock:
        return dict(_last_turn.get(session_id) or {"kind": "chat", "subject": "", "topic": ""})


def _mark_tutor(session_id: str, now: float):
    with _tutor_lock:
        _tutor_sessions[session_id] = now
        if len(_tutor_sessions) > 500:                      # dọn phiên cũ
            for k in [k for k, t in _tutor_sessions.items() if now - t > TUTOR_SESSION_SEC]:
                _tutor_sessions.pop(k, None)


def get_chat_response(user_message: str, context: dict, session_id: str = "default",
                      image_data_url: str = None, memory_context: str = None,
                      wearable: dict = None, read_math: bool = False, voice: bool = False,
                      user_id: str = "default", mode: str = "auto"):
    """Trả về (reply_display, reply_speech). mode: "auto" | "tutor" | "chat" (vai gia sư)."""
    is_image_only = False
    if not user_message or not user_message.strip():
        if not image_data_url:
            msg = "Bạn muốn hỏi gì nào?"
            return msg, msg
        user_message = "Bạn xem giúp mình ảnh này và nhận xét ngắn gọn nhé."
        is_image_only = True

    wants_english = _is_english_requested(user_message)
    user_lang = "en" if wants_english else detect_user_language(user_message)

    wearable_text = None
    if wearable:
        parts = []
        if wearable.get("heart_rate"):
            parts.append(f"nhịp tim {wearable['heart_rate']} bpm")
        if wearable.get("calories") is not None:
            parts.append(f"calo tiêu thụ {wearable['calories']} kcal")
        if wearable.get("spo2"):
            parts.append(f"SpO2 {wearable['spo2']}%")
        wearable_text = ", ".join(parts) or None

    now = time.time()
    tutor = _use_tutor(mode, session_id, user_message, now) and user_lang == "vi"
    if tutor:
        system_prompt = _build_tutor_prompt(context, user_id, voice)
    else:
        system_prompt = _build_system_prompt(context, language=user_lang, memory_context=memory_context,
                                             wearable_context=wearable_text, voice=voice)
    reply_raw, last_err, last_model = None, None, None
    max_tokens = (450 if voice else 900) if tutor else (350 if voice else 700)
    via_deeptutor = False

    if image_data_url:
        messages = [{"role": "system", "content": system_prompt},
                    {"role": "user", "content": [{"type": "text", "text": user_message},
                                                 {"type": "image_url", "image_url": {"url": image_data_url}}]}]
        for model in [VISION_MODEL] + [m for m in VISION_FALLBACKS if m != VISION_MODEL]:
            try:
                reply_raw = _chat_once(model, messages, 0.4, 900 if tutor else 600)
                break
            except Exception as e:
                last_err, last_model = e, model
                print(f"[GroqChat] ❌ Model ảnh '{model}' lỗi: {type(e).__name__}")
    else:
        # Câu hỏi học tập → DeepTutor (gia sư) trước; tắt / lỗi / quá lâu → dùng Groq như cũ
        if _route_to_deeptutor(user_message, voice):
            try:
                reply_raw = deeptutor_client.ask(user_message, session_id, language=user_lang, voice=voice,
                                                 context_hint=_posture_hint(context, user_message))
                via_deeptutor = True
            except deeptutor_client.DeepTutorError as e:
                print(f"[DeepTutor] ⚠️ {e} → chuyển sang Groq")
            except Exception as e:                       # không để lỗi lạ làm hỏng chat
                print(f"[DeepTutor] ⚠️ Lỗi không lường trước ({type(e).__name__}) → chuyển sang Groq")
        messages = [{"role": "system", "content": system_prompt}]
        messages += _history.get(session_id)
        messages.append({"role": "user", "content": user_message})
        for model in ([] if reply_raw else [GROQ_MODEL] + [m for m in FALLBACK_MODELS if m != GROQ_MODEL]):
            try:
                reply_raw = _chat_once(model, messages, 0.5 if tutor else 0.6, max_tokens)
                if model != GROQ_MODEL:
                    print(f"[GroqChat] ⚠️ Model chính lỗi, đã dùng model dự phòng '{model}'.")
                break
            except Exception as e:
                last_err, last_model = e, model
                print(f"[GroqChat] ❌ Model '{model}' lỗi: {type(e).__name__}")
                if "401" in str(e):
                    break

    if not reply_raw:
        if last_err:
            traceback.print_exception(type(last_err), last_err, last_err.__traceback__, limit=2)
        err = _friendly_error(last_err, last_model) if last_err else (
            "I couldn't come up with an answer. Could you ask again?" if wants_english
            else "Mình chưa nghĩ ra câu trả lời phù hợp, bạn hỏi lại giúp mình nhé?")
        reply_display = reply_speech = err
    else:
        reply_raw = _strip_think_tags(reply_raw)
        meta = None
        if tutor and not via_deeptutor:
            import learning
            reply_raw, meta = learning.split_meta(reply_raw)     # thẻ META → nhật ký học, không hiện ra
            try:
                learning.record_from_meta(user_id, meta)
            except Exception as e:
                print(f"[Tutor] ⚠️ Không ghi được nhật ký học: {type(e).__name__}")
            _mark_tutor(session_id, now)
        if user_lang == "vi" and _looks_non_vietnamese(reply_raw):
            print("[GroqChat] ⚠️ Câu trả lời không phải tiếng Việt → dịch lại")
            reply_raw = _strip_think_tags(_translate_to_vietnamese(reply_raw))
        reply_display = _normalize_display(reply_raw)
        reply_speech = to_speech(reply_raw, read_math=read_math)
        if voice:
            reply_speech = _short_for_voice(reply_speech)
        with _tutor_lock:
            _last_turn[session_id] = {"kind": "tutor" if (tutor or via_deeptutor) else "chat",
                                      "subject": str((meta or {}).get("subject") or "")[:40],
                                      "topic": str((meta or {}).get("topic") or "")[:80]}
            if len(_last_turn) > 500:
                _last_turn.pop(next(iter(_last_turn)))

    if is_image_only:
        hist_prompt = "[Đã gửi ảnh]"
    elif image_data_url:
        hist_prompt = f"[Đã gửi ảnh] {user_message}"
    else:
        hist_prompt = user_message
    _history.append(session_id, hist_prompt, reply_display)
    return reply_display, reply_speech


def generate_health_report(week_stats: dict) -> str:
    """Báo cáo sức khỏe 7 ngày (văn xuôi, ≤ 8 câu). Lỗi API → báo cáo dự phòng từ số liệu."""
    if not week_stats.get("total_logs"):
        return ""
    from posture_memory import VIETNAMESE_ERROR_NAMES
    err_lines = "\n".join(f"- {VIETNAMESE_ERROR_NAMES.get(k, k)}: {v} lần"
                          for k, v in week_stats.get("error_counts", {}).items())
    improv = week_stats.get("improvement_pct")
    improv_txt = f"{improv:+.1f}%" if improv is not None else "chưa đủ dữ liệu so sánh"
    prompt = (
        "Thống kê tư thế 7 ngày qua của người dùng:\n"
        f"- Số lần bị nhắc: {week_stats.get('total_logs')}\n"
        f"- Điểm trung bình: {week_stats.get('avg_score')}/100 "
        f"(cao nhất {week_stats.get('best_score')}, thấp nhất {week_stats.get('worst_score')})\n"
        f"- Cải thiện so với nửa đầu tuần: {improv_txt}\n"
        f"- Lỗi thường gặp:\n{err_lines}\n\n"
        "Viết báo cáo sức khỏe tuần bằng tiếng Việt tự nhiên, xưng 'mình' gọi 'bạn', văn xuôi, "
        "tối đa 8 câu, không Markdown, đủ 4 ý: lỗi sai nhiều nhất, mức cải thiện cụ thể, nguy cơ lâu dài "
        "nếu lặp lại, và lịch tập/bài tập cụ thể cho tuần tới."
    )
    try:
        return _strip_think_tags(_chat_once(GROQ_MODEL, [{"role": "user", "content": prompt}], 0.4, 700))
    except Exception as e:
        print(f"[HealthReport] ⚠️ Lỗi gọi Groq, dùng báo cáo dự phòng: {type(e).__name__}")
        lines = [f"Điểm tư thế trung bình tuần này của bạn là {week_stats.get('avg_score')}/100 "
                 f"(cao nhất {week_stats.get('best_score')}, thấp nhất {week_stats.get('worst_score')}).",
                 f"Mức cải thiện: {improv_txt}."]
        if week_stats.get("error_counts"):
            top3 = ", ".join(f"{VIETNAMESE_ERROR_NAMES.get(k, k)} ({v} lần)"
                             for k, v in list(week_stats["error_counts"].items())[:3])
            lines.append(f"Lỗi bạn hay gặp nhất là {top3}.")
        lines.append("Mỗi 30 phút bạn đứng dậy giãn cơ 2 phút, tập plank và kéo giãn cột sống mỗi ngày nhé.")
        return " ".join(lines)


def _chat_any(messages: list, temperature: float, max_tokens: int) -> str:
    """Gọi Groq với model chính rồi lần lượt model dự phòng. Ném lỗi cuối nếu tất cả đều lỗi."""
    last = None
    for model in [GROQ_MODEL] + [m for m in FALLBACK_MODELS if m != GROQ_MODEL]:
        try:
            out = _strip_think_tags(_chat_once(model, messages, temperature, max_tokens))
            if out:
                return out
        except Exception as e:
            last = e
            print(f"[GroqChat] ❌ Model '{model}' lỗi: {type(e).__name__}")
            if "401" in str(e):
                break
    if last:
        raise last
    return ""


def observer_chat(prompt: str) -> str:
    """Quan sát viên viết báo cáo tuần (learning.generate_report gọi)."""
    return _chat_any([{"role": "user", "content": prompt}], 0.4, 1100)


QUIZ_PROMPT = """Bạn là gia sư ra đề ôn tập cho {learner}, theo chương trình GDPT 2018 của Việt Nam.
Soạn {n} câu trắc nghiệm về chủ đề: "{topic}"{subject_hint}. Độ khó tăng dần, đúng cấp lớp, mỗi câu 4 lựa chọn,
đúng MỘT đáp án. Công thức viết LaTeX $...$. Lời giải thích ngắn (1–2 câu) vì sao đáp án đúng.
CHỈ trả về JSON hợp lệ, không thêm chữ nào khác, đúng cấu trúc:
{{"subject":"<môn>","topic":"<chủ đề ngắn>","questions":[{{"q":"<câu hỏi>","options":["A","B","C","D"],"answer":<0-3>,"explain":"<giải thích>"}}]}}"""


def _extract_json(text: str):
    import json
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(t[a:b + 1])
    except ValueError:
        return None


def _valid_quiz(d, n: int):
    if not isinstance(d, dict) or not isinstance(d.get("questions"), list):
        return None
    qs = []
    for q in d["questions"][:n]:
        try:
            opts = [str(o)[:200] for o in q["options"]][:4]
            ans = int(q["answer"])
            if len(opts) == 4 and 0 <= ans < 4 and str(q["q"]).strip():
                qs.append({"q": str(q["q"])[:400], "options": opts, "answer": ans,
                           "explain": str(q.get("explain") or "")[:400]})
        except (KeyError, TypeError, ValueError):
            continue
    if not qs:
        return None
    return {"subject": str(d.get("subject") or "Khác")[:40], "topic": str(d.get("topic") or "")[:80],
            "questions": qs}


def generate_quiz(topic: str, user_id: str = "default", n: int = 5, subject: str = "") -> dict | None:
    """Đề trắc nghiệm ôn tập theo lớp của người học. None nếu AI lỗi / trả sai định dạng."""
    import learning
    n = max(1, min(10, int(n or 5)))
    try:
        prof = learning.get_profile(user_id)
    except Exception:
        prof = {"grade": "", "subjects": ""}
    learner = learning.grade_name(prof.get("grade")) or "học sinh phổ thông"
    if not (topic or "").strip():
        topic = "kiến thức vừa học gần đây"
    prompt = QUIZ_PROMPT.format(learner=learner, n=n, topic=str(topic)[:100],
                                subject_hint=f" (môn {subject[:40]})" if subject else "")
    for _ in range(2):                                   # trả sai JSON → thử lại một lần
        try:
            quiz = _valid_quiz(_extract_json(_chat_any([{"role": "user", "content": prompt}], 0.5, 1800)), n)
        except Exception as e:
            print(f"[Quiz] ⚠️ Lỗi gọi AI: {type(e).__name__}")
            return None
        if quiz:
            if not quiz["topic"]:
                quiz["topic"] = str(topic)[:80]
            return quiz
    return None


def reset_history(session_id: str = "default"):
    _history.reset(session_id)
    deeptutor_client.reset_session(session_id)
