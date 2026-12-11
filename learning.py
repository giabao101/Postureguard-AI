"""
learning.py — Hồ sơ người học, nhật ký học tập, thời gian ngồi và BÁO CÁO TUẦN (quan sát viên)
═══════════════════════════════════════════════════════════════════════════
Mô hình Groq không tự huấn luyện được; trợ lý trở thành GIA SƯ + QUAN SÁT VIÊN bằng NGỮ CẢNH:
  • learner_profiles  lớp, môn ưu tiên, mục tiêu — đưa vào prompt để chỉnh độ khó.
  • study_events      mỗi lượt học (môn, chủ đề, kiểu, đúng/sai) — gia sư tự gắn thẻ META sau mỗi câu trả lời;
                      kết quả quiz cũng ghi ở đây → biết chủ đề mạnh / yếu.
  • posture_daily     thời gian có mặt trước camera, điểm trung bình, thời gian ngồi sai theo NGÀY.
  • weekly_reports    báo cáo tuần do quan sát viên viết (tư thế + học tập + liên hệ + kế hoạch).
Lưu qua storage.py (Neon Postgres nếu có DATABASE_URL, không thì SQLite). Mốc ngày/tuần theo giờ Việt Nam.
Không lưu nguyên văn câu hỏi; chỉ lưu môn / chủ đề ngắn.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import storage

LOCAL_TZ = timezone(timedelta(hours=7))          # Việt Nam, không có giờ mùa hè
GRADES = ["6", "7", "8", "9", "10", "11", "12", "DH", "KHAC"]
GRADE_NAMES = {"6": "lớp 6", "7": "lớp 7", "8": "lớp 8", "9": "lớp 9", "10": "lớp 10", "11": "lớp 11",
               "12": "lớp 12", "DH": "sinh viên đại học", "KHAC": "người tự học"}
EVENT_KINDS = {"concept", "exercise", "answer_check", "quiz", "question"}
_MAX_TEXT = 80


def _clean(s, n=_MAX_TEXT) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


# ═════════════════════════════════════════════════════════════════════════════
#  BẢNG
# ═════════════════════════════════════════════════════════════════════════════
_ready: set = set()
_ready_lock = threading.Lock()


def _ensure():
    """Tạo bảng một lần cho mỗi nơi lưu (Postgres / file SQLite) — gọi trước mọi thao tác CSDL."""
    key = storage.database_url() or storage.sqlite_path()
    if key in _ready:
        return
    with _ready_lock:
        if key not in _ready:
            import posture_memory
            posture_memory.init_db()
            init_db()
            _ready.add(key)


def init_db():
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS learner_profiles(
            user_id TEXT PRIMARY KEY, grade TEXT, subjects TEXT, goals TEXT, updated_at REAL)""",
        """CREATE TABLE IF NOT EXISTS learner_profiles(
            user_id TEXT PRIMARY KEY, grade TEXT, subjects TEXT, goals TEXT, updated_at DOUBLE PRECISION)""")
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS study_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, ts REAL NOT NULL,
            subject TEXT, topic TEXT, kind TEXT, correct INTEGER, detail TEXT)""",
        """CREATE TABLE IF NOT EXISTS study_events(
            id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, ts DOUBLE PRECISION NOT NULL,
            subject TEXT, topic TEXT, kind TEXT, correct INTEGER, detail TEXT)""")
    storage.execute("CREATE INDEX IF NOT EXISTS idx_study_user_ts ON study_events(user_id, ts)")
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS posture_daily(
            user_id TEXT NOT NULL, day TEXT NOT NULL, seconds_present REAL NOT NULL DEFAULT 0,
            score_sum REAL NOT NULL DEFAULT 0, bad_seconds REAL NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id, day))""",
        """CREATE TABLE IF NOT EXISTS posture_daily(
            user_id TEXT NOT NULL, day TEXT NOT NULL, seconds_present DOUBLE PRECISION NOT NULL DEFAULT 0,
            score_sum DOUBLE PRECISION NOT NULL DEFAULT 0, bad_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id, day))""")
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS answer_feedback(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, ts REAL NOT NULL, useful INTEGER NOT NULL,
            kind TEXT, subject TEXT, topic TEXT)""",
        """CREATE TABLE IF NOT EXISTS answer_feedback(
            id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, ts DOUBLE PRECISION NOT NULL, useful INTEGER NOT NULL,
            kind TEXT, subject TEXT, topic TEXT)""")
    storage.execute("CREATE INDEX IF NOT EXISTS idx_fb_user_ts ON answer_feedback(user_id, ts)")
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS weekly_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, week TEXT NOT NULL,
            created_at REAL NOT NULL, report TEXT NOT NULL, stats TEXT NOT NULL, UNIQUE(user_id, week))""",
        """CREATE TABLE IF NOT EXISTS weekly_reports(
            id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, week TEXT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL, report TEXT NOT NULL, stats TEXT NOT NULL, UNIQUE(user_id, week))""")


# ═════════════════════════════════════════════════════════════════════════════
#  HỒ SƠ NGƯỜI HỌC
# ═════════════════════════════════════════════════════════════════════════════
def get_profile(user_id: str) -> dict:
    _ensure()
    rows = storage.query("SELECT grade, subjects, goals FROM learner_profiles WHERE user_id=?", (user_id,))
    if not rows:
        return {"grade": "", "subjects": "", "goals": ""}
    r = rows[0]
    return {"grade": r["grade"] or "", "subjects": r["subjects"] or "", "goals": r["goals"] or ""}


def set_profile(user_id: str, grade: str = None, subjects: str = None, goals: str = None) -> dict:
    _ensure()
    cur = get_profile(user_id)
    grade = cur["grade"] if grade is None else str(grade).strip().upper()
    if grade and grade not in GRADES:
        raise ValueError("Lớp không hợp lệ")
    subjects = cur["subjects"] if subjects is None else _clean(subjects, 120)
    goals = cur["goals"] if goals is None else _clean(goals, 200)
    storage.execute(
        "INSERT INTO learner_profiles(user_id, grade, subjects, goals, updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET grade=excluded.grade, subjects=excluded.subjects, "
        "goals=excluded.goals, updated_at=excluded.updated_at",
        (user_id, grade, subjects, goals, time.time()))
    return {"grade": grade, "subjects": subjects, "goals": goals}


def grade_name(grade: str) -> str:
    return GRADE_NAMES.get((grade or "").upper(), "")


# ═════════════════════════════════════════════════════════════════════════════
#  NHẬT KÝ HỌC TẬP
# ═════════════════════════════════════════════════════════════════════════════
def record_event(user_id: str, subject: str, topic: str, kind: str = "question", correct=None,
                 detail: str = "", ts: float = None) -> int:
    _ensure()
    kind = kind if kind in EVENT_KINDS else "question"
    c = None if correct is None else (1 if correct else 0)
    return storage.insert(
        "INSERT INTO study_events(user_id, ts, subject, topic, kind, correct, detail) VALUES(?,?,?,?,?,?,?)",
        (user_id, time.time() if ts is None else ts, _clean(subject, 40) or "Khác", _clean(topic) or "Chung",
         kind, c, _clean(detail, 120)))


def study_events(user_id: str, since: float, until: float) -> list[dict]:
    _ensure()
    rows = storage.query("SELECT ts, subject, topic, kind, correct FROM study_events "
                         "WHERE user_id=? AND ts>=? ORDER BY ts ASC", (user_id, since))
    return [r for r in rows if r["ts"] < until]


def learning_context(user_id: str, days: int = 14) -> str:
    """Tóm tắt ngắn cho prompt gia sư: chủ đề vừa học, chủ đề hay sai, kết quả quiz gần đây."""
    now = time.time()
    ev = study_events(user_id, now - days * 86400, now + 1)
    if not ev:
        return "Chưa có lịch sử học." + _feedback_hint(user_id, now - days * 86400, now + 1)
    recent = list(dict.fromkeys(f"{e['subject']}: {e['topic']}" for e in reversed(ev)))[:4]
    wrong = Counter(f"{e['subject']}: {e['topic']}" for e in ev if e["correct"] == 0)
    graded = [e for e in ev if e["correct"] is not None]
    parts = [f"Chủ đề học gần đây: {'; '.join(recent)}."]
    if wrong:
        parts.append("Chủ đề hay làm sai: " + "; ".join(f"{t} ({n} lần)" for t, n in wrong.most_common(3)) + ".")
    if graded:
        ok = sum(1 for e in graded if e["correct"] == 1)
        parts.append(f"Tỉ lệ đúng {days} ngày qua: {ok}/{len(graded)}.")
    return " ".join(parts) + _feedback_hint(user_id, now - days * 86400, now + 1)


def _feedback_hint(user_id: str, since: float, until: float) -> str:
    """Học sinh bấm 👎 câu giảng của gia sư → nhắc gia sư giảng chậm hơn ở các chủ đề đó."""
    bad = [r for r in feedback_rows(user_id, since, until) if r["kind"] == "tutor" and not r["useful"]]
    if not bad:
        return ""
    topics = list(dict.fromkeys(f"{r['subject']}: {r['topic']}" for r in reversed(bad) if r["subject"]))[:3]
    where = f" (chủ đề: {'; '.join(topics)})" if topics else ""
    return (f" Học sinh đã đánh giá {len(bad)} lời giảng gần đây là CHƯA HỮU ÍCH{where} → giảng chậm hơn, "
            "chia nhỏ bước, thêm ví dụ cụ thể và hỏi lại xem đã hiểu chưa.")


FEEDBACK_KINDS = {"tutor", "chat", "report"}


def record_feedback(user_id: str, useful: bool, kind: str = "chat", subject: str = "", topic: str = "",
                    ts: float = None) -> int:
    """👍/👎 dưới một câu trả lời của AI (gia sư / trò chuyện / báo cáo). Không lưu nội dung câu trả lời."""
    _ensure()
    kind = kind if kind in FEEDBACK_KINDS else "chat"
    return storage.insert(
        "INSERT INTO answer_feedback(user_id, ts, useful, kind, subject, topic) VALUES(?,?,?,?,?,?)",
        (user_id, time.time() if ts is None else ts, 1 if useful else 0, kind, _clean(subject, 40), _clean(topic)))


def feedback_rows(user_id: str, since: float, until: float) -> list[dict]:
    _ensure()
    rows = storage.query("SELECT ts, useful, kind, subject, topic FROM answer_feedback WHERE user_id=? AND ts>=? "
                         "ORDER BY ts ASC", (user_id, since))
    return [r for r in rows if r["ts"] < until]


# ═════════════════════════════════════════════════════════════════════════════
#  THẺ META DO GIA SƯ GẮN CUỐI CÂU TRẢ LỜI
# ═════════════════════════════════════════════════════════════════════════════
_META_RE = re.compile(r"<<\s*META\s*(\{.*?\})\s*>>", re.S)


def split_meta(reply: str) -> tuple[str, dict | None]:
    """Tách thẻ <<META {...}>> khỏi câu trả lời. Trả về (câu trả lời sạch, meta hoặc None)."""
    text = reply or ""
    meta = None
    for m in _META_RE.finditer(text):
        try:
            d = json.loads(m.group(1))
            if isinstance(d, dict):
                meta = d
        except ValueError:
            pass
    text = _META_RE.sub("", text)
    text = re.sub(r"<<\s*META[^>]*$", "", text)       # thẻ bị cắt cụt ở cuối
    return text.strip(), meta


def record_from_meta(user_id: str, meta: dict | None) -> bool:
    if not meta or not meta.get("subject"):
        return False
    corr = meta.get("correct")
    corr = corr if isinstance(corr, bool) else None
    record_event(user_id, meta.get("subject"), meta.get("topic"), str(meta.get("kind") or "question"), corr)
    return True


# ═════════════════════════════════════════════════════════════════════════════
#  THỜI GIAN NGỒI TRƯỚC CAMERA (gom trong bộ nhớ, ghi CSDL mỗi phút)
# ═════════════════════════════════════════════════════════════════════════════
def local_day(ts: float) -> str:
    return datetime.fromtimestamp(ts, LOCAL_TZ).strftime("%Y-%m-%d")


class PresenceTracker:
    MAX_GAP = 2.0          # khung cách nhau > 2 s (mất mạng, tab ẩn) → chỉ tính 2 s
    FLUSH_SEC = 60.0

    def __init__(self):
        self._lock = threading.Lock()
        self._acc: dict = {}          # user → {"last", "day", "present", "score", "bad", "flushed"}

    def add(self, user_id: str, person: bool, score, is_bad: bool, now: float = None,
            max_gap: float | None = None) -> bool:
        """Gọi mỗi khung. Trả về True nếu vừa ghi xuống CSDL."""
        now = time.time() if now is None else now
        day = local_day(now)
        flush = None
        with self._lock:
            a = self._acc.get(user_id)
            if a is None:
                a = self._acc[user_id] = {"last": now, "day": day, "present": 0.0, "score": 0.0,
                                          "bad": 0.0, "flushed": now}
            dt = max(0.0, min(max_gap or self.MAX_GAP, now - a["last"]))
            a["last"] = now
            if a["day"] != day:                       # qua nửa đêm → ghi phần của ngày cũ trước
                flush = dict(a)
                a.update(day=day, present=0.0, score=0.0, bad=0.0, flushed=now)
            if person and score is not None:
                a["present"] += dt
                a["score"] += float(score) * dt
                if is_bad:
                    a["bad"] += dt
            if flush is None and now - a["flushed"] >= self.FLUSH_SEC and a["present"] > 0:
                flush = dict(a)
                a.update(present=0.0, score=0.0, bad=0.0, flushed=now)
        if flush and flush["present"] > 0:
            _add_daily(user_id, flush["day"], flush["present"], flush["score"], flush["bad"])
            return True
        return False

    def flush_all(self):
        with self._lock:
            items = [(u, dict(a)) for u, a in self._acc.items() if a["present"] > 0]
            for _, a in self._acc.items():
                a.update(present=0.0, score=0.0, bad=0.0, flushed=a["last"])
        for u, a in items:
            _add_daily(u, a["day"], a["present"], a["score"], a["bad"])


def _add_daily(user_id, day, present, score_sum, bad):
    _ensure()
    storage.execute(
        "INSERT INTO posture_daily(user_id, day, seconds_present, score_sum, bad_seconds) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id, day) DO UPDATE SET seconds_present=posture_daily.seconds_present+excluded.seconds_present, "
        "score_sum=posture_daily.score_sum+excluded.score_sum, bad_seconds=posture_daily.bad_seconds+excluded.bad_seconds",
        (user_id, day, float(present), float(score_sum), float(bad)))


presence = PresenceTracker()


# ═════════════════════════════════════════════════════════════════════════════
#  TUẦN (thứ Hai 00:00 → thứ Hai tuần sau, giờ Việt Nam)
# ═════════════════════════════════════════════════════════════════════════════
def week_key(ts: float = None) -> str:
    d = datetime.fromtimestamp(time.time() if ts is None else ts, LOCAL_TZ)
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_range(key: str) -> tuple[float, float]:
    y, w = key.split("-W")
    start = datetime.fromisocalendar(int(y), int(w), 1).replace(tzinfo=LOCAL_TZ)
    return start.timestamp(), (start + timedelta(days=7)).timestamp()


def previous_week(key: str) -> str:
    start, _ = week_range(key)
    return week_key(start - 3600)


def week_label(key: str) -> str:
    s, e = week_range(key)
    a, b = datetime.fromtimestamp(s, LOCAL_TZ), datetime.fromtimestamp(e - 1, LOCAL_TZ)
    return f"Tuần {a:%d/%m} – {b:%d/%m/%Y}"


def week_stats(user_id: str, key: str) -> dict:
    """Số liệu tuần cho quan sát viên: tư thế (theo ngày + lỗi) và học tập (môn, chủ đề, đúng/sai)."""
    import posture_memory
    _ensure()
    since, until = week_range(key)
    days = []
    for i in range(7):
        days.append(datetime.fromtimestamp(since + i * 86400 + 3600, LOCAL_TZ).strftime("%Y-%m-%d"))
    rows = {r["day"]: r for r in storage.query(
        "SELECT day, seconds_present, score_sum, bad_seconds FROM posture_daily WHERE user_id=? AND day>=? AND day<=?",
        (user_id, days[0], days[-1]))}
    daily = []
    for d in days:
        r = rows.get(d)
        sec = float(r["seconds_present"]) if r else 0.0
        daily.append({"day": d, "minutes": round(sec / 60), "avg_score": round(r["score_sum"] / sec) if r and sec else None,
                      "bad_minutes": round(float(r["bad_seconds"]) / 60) if r else 0})
    present_min = sum(x["minutes"] for x in daily)
    tot_sec = sum(float(r["seconds_present"]) for r in rows.values())
    avg = round(sum(float(r["score_sum"]) for r in rows.values()) / tot_sec) if tot_sec else None
    alerts = posture_memory.get_weekly_stats(user_id=user_id, since=since, until=until)

    ev = study_events(user_id, since, until)
    by_subject = Counter(e["subject"] for e in ev)
    topics = Counter(f"{e['subject']}: {e['topic']}" for e in ev)
    graded = defaultdict(lambda: [0, 0])               # chủ đề → [đúng, tổng]
    for e in ev:
        if e["correct"] is not None:
            g = graded[f"{e['subject']}: {e['topic']}"]
            g[1] += 1
            g[0] += int(e["correct"] == 1)
    weak = sorted(((t, c, n) for t, (c, n) in graded.items() if n and c / n < 0.6), key=lambda x: (x[1] / x[2], -x[2]))
    strong = sorted(((t, c, n) for t, (c, n) in graded.items() if n >= 2 and c / n >= 0.8), key=lambda x: -x[2])
    study_days = sorted({local_day(e["ts"]) for e in ev})
    quiz = [e for e in ev if e["kind"] == "quiz"]
    fb = feedback_rows(user_id, since, until)
    return {
        "week": key, "label": week_label(key),
        "posture": {"present_minutes": present_min, "avg_score": avg,
                    "bad_minutes": sum(x["bad_minutes"] for x in daily), "daily": daily,
                    "alerts": alerts.get("total_logs", 0), "error_counts": alerts.get("error_counts", {})},
        "study": {"events": len(ev), "study_days": len(study_days), "by_subject": dict(by_subject.most_common()),
                  "top_topics": [t for t, _ in topics.most_common(6)],
                  "quiz_total": len(quiz), "quiz_correct": sum(1 for e in quiz if e["correct"] == 1),
                  "weak": [{"topic": t, "correct": c, "total": n} for t, c, n in weak[:4]],
                  "strong": [{"topic": t, "correct": c, "total": n} for t, c, n in strong[:3]]},
        "feedback": {"useful": sum(1 for r in fb if r["useful"]), "not_useful": sum(1 for r in fb if not r["useful"])},
    }


def has_data(stats: dict) -> bool:
    return bool(stats["posture"]["present_minutes"] or stats["posture"]["alerts"] or stats["study"]["events"])


# ═════════════════════════════════════════════════════════════════════════════
#  BÁO CÁO TUẦN — QUAN SÁT VIÊN
# ═════════════════════════════════════════════════════════════════════════════
OBSERVER_PROMPT = """Bạn là QUAN SÁT VIÊN học tập và sức khỏe của PostureGuard AI, viết báo cáo tuần cho {who}.
Chỉ dùng SỐ LIỆU bên dưới, không bịa thêm. Tiếng Việt có dấu, xưng "mình" gọi "bạn", giọng ấm áp, cụ thể.
Viết đúng 5 phần, mỗi phần bắt đầu bằng tiêu đề trên một dòng riêng, mỗi phần 2–4 câu, không bảng, không Markdown đậm:
1. Tổng quan tuần
2. Tư thế ngồi — thời gian ngồi, điểm trung bình, lỗi chính, ngày tốt nhất / kém nhất
3. Học tập — môn và chủ đề đã học, kết quả ôn tập, chủ đề còn yếu
4. Liên hệ — tư thế thay đổi thế nào vào những ngày ngồi học lâu (nếu số liệu cho thấy)
5. Kế hoạch tuần tới — 3 việc cụ thể: chủ đề cần ôn, lịch học xen nghỉ (vd 45 phút học / 5 phút giãn cơ), 1 bài tập giãn cơ
Phần nào không có số liệu thì nói ngắn "tuần này chưa có dữ liệu …" và gợi ý cách bắt đầu.

SỐ LIỆU ({label}):
{data}"""


def _stats_text(stats: dict) -> str:
    from posture_memory import VIETNAMESE_ERROR_NAMES as N
    p, s = stats["posture"], stats["study"]
    lines = [f"- Thời gian ngồi trước camera: {p['present_minutes']} phút; điểm tư thế TB: {p['avg_score'] if p['avg_score'] is not None else 'chưa có'}; "
             f"thời gian ngồi sai: {p['bad_minutes']} phút; số lần bị nhắc: {p['alerts']}."]
    if p["error_counts"]:
        lines.append("- Lỗi tư thế: " + ", ".join(f"{N.get(k, k)} {v} lần" for k, v in list(p["error_counts"].items())[:4]) + ".")
    days = [d for d in p["daily"] if d["minutes"]]
    if days:
        lines.append("- Theo ngày: " + "; ".join(f"{d['day'][5:]} ngồi {d['minutes']}p, điểm {d['avg_score']}, sai {d['bad_minutes']}p" for d in days) + ".")
    lines.append(f"- Học tập: {s['events']} lượt hỏi/ôn trong {s['study_days']} ngày; theo môn: "
                 + (", ".join(f"{k} {v}" for k, v in s["by_subject"].items()) or "chưa có") + ".")
    if s["top_topics"]:
        lines.append("- Chủ đề: " + "; ".join(s["top_topics"]) + ".")
    if s["quiz_total"]:
        lines.append(f"- Ôn tập trắc nghiệm: đúng {s['quiz_correct']}/{s['quiz_total']} câu.")
    if s["weak"]:
        lines.append("- Chủ đề còn yếu: " + "; ".join(f"{w['topic']} ({w['correct']}/{w['total']})" for w in s["weak"]) + ".")
    fbk = stats.get("feedback") or {}
    if fbk.get("useful") or fbk.get("not_useful"):
        lines.append(f"- Đánh giá câu trả lời của trợ lý: {fbk.get('useful', 0)} hữu ích, {fbk.get('not_useful', 0)} chưa hữu ích.")
    if s["strong"]:
        lines.append("- Chủ đề vững: " + "; ".join(f"{w['topic']} ({w['correct']}/{w['total']})" for w in s["strong"]) + ".")
    return "\n".join(lines)


def fallback_report(stats: dict) -> str:
    p, s = stats["posture"], stats["study"]
    out = [f"1. Tổng quan tuần\n{stats['label']}: bạn ngồi trước camera {p['present_minutes']} phút và có {s['events']} lượt học với trợ lý."]
    out.append("2. Tư thế ngồi\n" + (f"Điểm tư thế trung bình {p['avg_score']}/100, ngồi sai khoảng {p['bad_minutes']} phút, bị nhắc {p['alerts']} lần."
                                     if p["avg_score"] is not None else "Tuần này chưa có dữ liệu tư thế."))
    if s["events"]:
        subj = ", ".join(s["by_subject"]) or "nhiều môn"
        quiz = f" Ôn tập đúng {s['quiz_correct']}/{s['quiz_total']} câu." if s["quiz_total"] else ""
        out.append(f"3. Học tập\nBạn đã học {subj}.{quiz}")
    else:
        out.append("3. Học tập\nTuần này chưa có dữ liệu học tập — thử bật chế độ Gia sư và hỏi một bài nhé.")
    out.append("4. Liên hệ\nHãy để ý tư thế những lúc ngồi học lâu: đó thường là lúc dễ gù lưng nhất.")
    weak = "; ".join(w["topic"] for w in s["weak"]) or "các chủ đề vừa học"
    out.append(f"5. Kế hoạch tuần tới\nÔn lại {weak}; học 45 phút rồi nghỉ 5 phút giãn cơ; mỗi tối kéo giãn cổ vai 3 phút.")
    return "\n\n".join(out)


def generate_report(user_id: str, key: str, chat=None) -> dict:
    """Viết (hoặc viết lại) báo cáo tuần `key`, lưu CSDL. chat(prompt) → văn bản (mặc định Groq)."""
    stats = week_stats(user_id, key)
    prof = get_profile(user_id)
    who = grade_name(prof["grade"]) or "người dùng"
    prompt = OBSERVER_PROMPT.format(who=who, label=stats["label"], data=_stats_text(stats))
    report = ""
    if chat is None:
        from groq_chatbot import observer_chat as chat
    try:
        report = (chat(prompt) or "").strip()
    except Exception as e:
        print(f"[Observer] ⚠️ Lỗi gọi AI, dùng báo cáo dự phòng: {type(e).__name__}")
    if len(report) < 80:
        report = fallback_report(stats)
    now = time.time()
    storage.execute(
        "INSERT INTO weekly_reports(user_id, week, created_at, report, stats) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id, week) DO UPDATE SET created_at=excluded.created_at, report=excluded.report, stats=excluded.stats",
        (user_id, key, now, report, json.dumps(stats, ensure_ascii=False)))
    return {"week": key, "label": stats["label"], "created_at": now, "report": report, "stats": stats}


def list_reports(user_id: str, limit: int = 8) -> list[dict]:
    _ensure()
    rows = storage.query("SELECT week, created_at, report, stats FROM weekly_reports WHERE user_id=? "
                         "ORDER BY week DESC LIMIT ?", (user_id, int(limit)))
    out = []
    for r in rows:
        try:
            st = json.loads(r["stats"])
        except ValueError:
            st = {}
        out.append({"week": r["week"], "label": st.get("label") or week_label(r["week"]),
                    "created_at": r["created_at"], "report": r["report"], "stats": st})
    return out


def ensure_last_week(user_id: str, chat=None, now: float = None) -> dict | None:
    """Tuần trước chưa có báo cáo mà có số liệu → quan sát viên tự viết (gọi khi mở dashboard)."""
    _ensure()
    last = previous_week(week_key(now))
    if storage.query("SELECT 1 AS x FROM weekly_reports WHERE user_id=? AND week=?", (user_id, last)):
        return None
    if not has_data(week_stats(user_id, last)):
        return None
    return generate_report(user_id, last, chat=chat)
