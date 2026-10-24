"""
posture_memory.py — Bộ nhớ dài hạn + Health Analytics cho PostureGuard AI
═══════════════════════════════════════════════════════════════════════════
Priority #1: Lưu user_id, timestamp, yolo_errors, groq_advice_given, user_feedback
Priority #2: Tổng hợp log 7 ngày → số liệu cho GROQ sinh báo cáo sức khỏe

Dùng SQLite (không cần cài server DB, chạy local ngay). Khi cần PostgreSQL,
chỉ việc thay connection string — các hàm giữ nguyên interface.
"""

import os
import json
import sqlite3
import threading
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from statistics import mean

DB_PATH = os.getenv("POSTURE_DB_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "posture_memory.db")

DEFAULT_USER = "default"  # app hiện tại đơn ngườ i dùng — mở rộng multi-user sau này
_lock = threading.Lock()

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


@contextmanager
def _conn():
    """Mở kết nối, commit khi xong (rollback nếu lỗi) và LUÔN đóng — tránh rò file handle khi chạy 24/7."""
    conn = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    """Tạo bảng posture_logs nếu chưa có. Gọi 1 lần lúc startup."""
    with _lock, _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS posture_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                timestamp REAL NOT NULL,
                yolo_errors TEXT NOT NULL DEFAULT '[]',
                posture_score INTEGER NOT NULL DEFAULT 100,
                groq_advice_given TEXT,
                user_feedback TEXT,
                created_at TEXT NOT NULL
            )"""
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_logs_user_ts "
            "ON posture_logs(user_id, timestamp)"
        )
    print(f"[Memory] ✅ DB sẵn sàng: {DB_PATH}")


# ── Priority #1: Ghi log ─────────────────────────────────────────────────────
def log_posture_errors(errors: list, score: int, advice: str = None,
                       user_id: str = DEFAULT_USER) -> int:
    """Lưu 1 lần bị nhắc nhở sai tư thế vào bộ nhớ dài hạn."""
    import time as _t
    now = _t.time()
    with _lock, _conn() as c:
        cur = c.execute(
            "INSERT INTO posture_logs(user_id, timestamp, yolo_errors, "
            "posture_score, groq_advice_given, created_at) VALUES(?,?,?,?,?,?)",
            (user_id, now, json.dumps(list(errors or []), ensure_ascii=False),
             int(score), advice, datetime.fromtimestamp(now).isoformat())
        )
        return cur.lastrowid


def set_feedback(useful: bool, user_id: str = DEFAULT_USER) -> bool:
    """User bấm 'hữu ích'/'không hữu ích' → gắn feedback vào log gần nhất."""
    with _lock, _conn() as c:
        row = c.execute(
            "SELECT id FROM posture_logs WHERE user_id=? AND user_feedback IS NULL "
            "ORDER BY timestamp DESC LIMIT 1", (user_id,)
        ).fetchone()
        if not row:
            return False
        c.execute("UPDATE posture_logs SET user_feedback=? WHERE id=?",
                  ("useful" if useful else "not_useful", row["id"]))
        return True


# ── Priority #1: Ngữ cảnh cho prompt GROQ ────────────────────────────────────
def get_sessions_for_prompt(n: int = 5, user_id: str = DEFAULT_USER) -> str:
    """
    Tóm tắt N buổi (ngày) gần nhất → text block nhúng vào system prompt GROQ.
    Định dạng: '[2026-09-07] Lỗi thường gặp: gù lưng 3 lần... Điểm TB: 72/100.'
    """
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT timestamp, yolo_errors, posture_score, groq_advice_given "
            "FROM posture_logs WHERE user_id=? ORDER BY timestamp DESC LIMIT 500",
            (user_id,)
        ).fetchall()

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
def get_weekly_stats(days: int = 7, user_id: str = DEFAULT_USER) -> dict:
    import time as _t
    since = _t.time() - days * 86400
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT timestamp, yolo_errors, posture_score, groq_advice_given, "
            "user_feedback FROM posture_logs WHERE user_id=? AND timestamp>=? "
            "ORDER BY timestamp ASC", (user_id, since)
        ).fetchall()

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