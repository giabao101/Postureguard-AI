"""
posture_memory.py — Bộ nhớ dài hạn + Health Analytics cho PostureGuard AI
═══════════════════════════════════════════════════════════════════════════
Priority #1: Lưu user_id, timestamp, yolo_errors, groq_advice_given, user_feedback
Priority #2: Tổng hợp log 7 ngày → số liệu cho GROQ sinh báo cáo sức khỏe

Lưu qua storage.py: Postgres (Neon, DATABASE_URL — còn nguyên khi Render deploy lại) hoặc SQLite
(mặc định, chạy local ngay). Các hàm giữ nguyên interface.
"""

import json
import time
from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean

import storage

DB_PATH = storage.sqlite_path()   # giữ cho tương thích (bản SQLite)

DEFAULT_USER = "default"  # app hiện tại đơn người dùng — mở rộng multi-user sau này

VIETNAMESE_ERROR_NAMES = {
    "HEAD_TILT":      "nghiêng đầu",
    "HUNCHED_BACK":   "gù lưng",
    "SHOULDER_TILT":  "lệch vai",
    "TOO_CLOSE":      "ngồi quá gần màn hình",
    "LYING_ON_DESK":  "gục đầu trên bàn",
    "TRUNK_LEAN":     "khom/nghiêng thân",
    "HIP_TILT":       "lệch hông",
    "ARM_OVEREXTEND": "duỗi tay quá xa",
    "ARM_OVERBENT":   "gập tay quá mức",
    "DEFAULT":        "sai tư thế khác",
}


_ready: set = set()


def _ensure():
    """Tạo bảng một lần cho mỗi nơi lưu (lỡ chưa gọi init_db lúc khởi động — vd chạy test, đổi DB)."""
    key = storage.database_url() or storage.sqlite_path()
    if key not in _ready:
        init_db()


def init_db():
    """Tạo bảng posture_logs nếu chưa có. Gọi 1 lần lúc startup."""
    _ready.add(storage.database_url() or storage.sqlite_path())
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS posture_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            timestamp REAL NOT NULL,
            yolo_errors TEXT NOT NULL DEFAULT '[]',
            posture_score INTEGER NOT NULL DEFAULT 100,
            groq_advice_given TEXT,
            user_feedback TEXT,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS posture_logs(
            id BIGSERIAL PRIMARY KEY,
            user_id TEXT NOT NULL,
            timestamp DOUBLE PRECISION NOT NULL,
            yolo_errors TEXT NOT NULL DEFAULT '[]',
            posture_score INTEGER NOT NULL DEFAULT 100,
            groq_advice_given TEXT,
            user_feedback TEXT,
            created_at TEXT NOT NULL
        )""")
    storage.execute("CREATE INDEX IF NOT EXISTS idx_logs_user_ts ON posture_logs(user_id, timestamp)")
    where = "Postgres (DATABASE_URL)" if storage.is_postgres() else storage.sqlite_path()
    print(f"[Memory] ✅ DB sẵn sàng: {where}")


# ── Priority #1: Ghi log ─────────────────────────────────────────────────────
def log_posture_errors(errors: list, score: int, advice: str = None,
                       user_id: str = DEFAULT_USER) -> int:
    """Lưu 1 lần bị nhắc nhở sai tư thế vào bộ nhớ dài hạn."""
    _ensure()
    now = time.time()
    return storage.insert(
        "INSERT INTO posture_logs(user_id, timestamp, yolo_errors, "
        "posture_score, groq_advice_given, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, now, json.dumps(list(errors or []), ensure_ascii=False),
         int(score), advice, datetime.fromtimestamp(now).isoformat()))


def set_feedback(useful: bool, user_id: str = DEFAULT_USER) -> bool:
    """User bấm 'hữu ích'/'không hữu ích' → gắn feedback vào log gần nhất."""
    _ensure()
    rows = storage.query(
        "SELECT id FROM posture_logs WHERE user_id=? AND user_feedback IS NULL "
        "ORDER BY timestamp DESC LIMIT 1", (user_id,))
    if not rows:
        return False
    storage.execute("UPDATE posture_logs SET user_feedback=? WHERE id=?",
                    ("useful" if useful else "not_useful", rows[0]["id"]))
    return True


# ── Priority #1: Ngữ cảnh cho prompt GROQ ────────────────────────────────────
def get_sessions_for_prompt(n: int = 5, user_id: str = DEFAULT_USER) -> str:
    """
    Tóm tắt N buổi (ngày) gần nhất → text block nhúng vào system prompt GROQ.
    Định dạng: '[2026-09-07] Lỗi thường gặp: gù lưng 3 lần... Điểm TB: 72/100.'
    """
    _ensure()
    rows = storage.query(
        "SELECT timestamp, yolo_errors, posture_score, groq_advice_given "
        "FROM posture_logs WHERE user_id=? ORDER BY timestamp DESC LIMIT 500", (user_id,))

    if not rows:
        return "Chưa có dữ liệu buổi tập trước."

    per_day = defaultdict(list)
    for r in rows:
        day = datetime.fromtimestamp(r["timestamp"]).strftime("%Y-%m-%d")
        per_day[day].append(r)

    lines = []
    for day in sorted(per_day.keys())[-n:]:
        logs = per_day[day]
        errs = Counter()
        for l in logs:
            errs.update(json.loads(l["yolo_errors"] or "[]"))
        avg = mean(l["posture_score"] for l in logs)
        top = ", ".join(f"{VIETNAMESE_ERROR_NAMES.get(k, k)} {v} lần"
                        for k, v in errs.most_common(3)) or "không có lỗi"
        line = f"[{day}] Lỗi thường gặp: {top}. Điểm TB: {avg:.0f}/100."
        advice = next((l["groq_advice_given"] for l in reversed(logs)
                       if l["groq_advice_given"]), None)
        if advice:
            line += f" Đã gợi ý trước đó: {advice}."
        lines.append(line)
    return "\n".join(lines)


# ── Priority #2: Thống kê 7 ngày cho báo cáo sức khỏe ────────────────────────
def get_weekly_stats(days: int = 7, user_id: str = DEFAULT_USER,
                     since: float = None, until: float = None) -> dict:
    """Thống kê các lần bị nhắc trong [since, until) (mặc định: `days` ngày gần nhất)."""
    _ensure()
    since = time.time() - days * 86400 if since is None else since
    until = float("inf") if until is None else until
    rows = storage.query(
        "SELECT timestamp, yolo_errors, posture_score, groq_advice_given, "
        "user_feedback FROM posture_logs WHERE user_id=? AND timestamp>=? "
        "ORDER BY timestamp ASC", (user_id, since))
    rows = [r for r in rows if r["timestamp"] < until]

    if not rows:
        return {"total_logs": 0}

    errs = Counter()
    scores = []
    advices = []
    feedback = Counter()
    for r in rows:
        errs.update(json.loads(r["yolo_errors"] or "[]"))
        scores.append(r["posture_score"])
        if r["groq_advice_given"] and r["groq_advice_given"] not in advices:
            advices.append(r["groq_advice_given"])
        if r["user_feedback"]:
            feedback[r["user_feedback"]] += 1

    half = max(1, len(scores) // 2)
    first_avg = mean(scores[:half])
    last_avg = mean(scores[-half:])
    improvement = ((last_avg - first_avg) / first_avg * 100) if first_avg > 0 else None

    return {
        "total_logs": len(rows),
        "error_counts": dict(errs.most_common()),
        "avg_score": round(mean(scores), 1),
        "best_score": max(scores),
        "worst_score": min(scores),
        "first_half_avg": round(first_avg, 1),
        "last_half_avg": round(last_avg, 1),
        "improvement_pct": round(improvement, 1) if improvement is not None else None,
        "top_error": errs.most_common(1)[0][0] if errs else None,
        "recent_advice": advices[-3:],
        "feedback": dict(feedback),
    }
