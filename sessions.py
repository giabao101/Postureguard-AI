"""
sessions.py — Phiên học (gắn với hẹn giờ), nhắc nghỉ khi hết giờ, nhật ký cảnh báo sai
═══════════════════════════════════════════════════════════════════════════
  SessionTracker  gom số liệu từ lúc bấm "Bắt đầu" tới khi hết giờ / bấm "Dừng", dùng chung cho cả hai
                  chế độ (camera và cảm biến). Kết quả: thời gian học, số lần cảnh báo, tư thế cần cải
                  thiện nhiều nhất, thời gian tư thế cần chú ý.
  BreakCheck      hết giờ: còn ngồi → nhắc nghỉ giải lao, mỗi phút một lần; đã đứng dậy → thôi.
  save / recent   lưu phiên vào CSDL để so với phiên trước.
  *_false_report  người dùng ghi lại tình huống hệ thống nhận diện sai / cảnh báo không hợp lý.
"""

from __future__ import annotations

import json
import threading
import time
from collections import Counter

import storage

MIN_SESSION_SEC = 30          # bấm nhầm rồi dừng ngay → không lưu
MAX_POINTS = 240              # tối đa 4 giờ điểm theo phút
FALSE_KINDS = {"wrong": "Nhận diện sai", "unfair": "Cảnh báo không hợp lý", "other": "Tình huống khác"}


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


class SessionTracker:
    def __init__(self, planned_min: int, now: float | None = None):
        self.started = time.time() if now is None else now
        self.planned_min = int(planned_min)
        self._lock = threading.Lock()
        self._last = None
        self.present = self.score_sum = self.attention = 0.0
        self.errors: Counter = Counter()       # tên lỗi → số giây ngồi sai vì lỗi đó
        self.alerts: list[dict] = []
        self._minutes: dict[int, list] = {}    # phút thứ mấy → [giây có người, tổng điểm × giây]

    def add(self, now: float, person: bool, score, bad: bool, attention: bool, labels=(), max_gap: float = 2.0):
        """Mỗi khung camera / mỗi tin cảm biến. attention = đã sai liên tục đủ lâu (mốc "cần chú ý")."""
        with self._lock:
            dt = 0.0 if self._last is None else max(0.0, min(max_gap, now - self._last))
            self._last = now
            if not person or score is None:
                return
            self.present += dt
            self.score_sum += float(score) * dt
            if attention:
                self.attention += dt
            if bad:
                for name in labels or ():
                    self.errors[name] += dt
            m = int((now - self.started) // 60)
            if 0 <= m < MAX_POINTS:
                p = self._minutes.setdefault(m, [0.0, 0.0])
                p[0] += dt
                p[1] += float(score) * dt

    def alert(self, now: float, text: str):
        with self._lock:
            self.alerts.append({"ts": round(now), "text": str(text or "Sai tư thế")[:160]})
            del self.alerts[:-100]

    def summary(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        with self._lock:
            top = [(k, v) for k, v in self.errors.most_common(6) if v >= 1]
            return {
                "started": round(self.started), "ended": round(now), "planned_min": self.planned_min,
                "elapsed_sec": max(0, round(now - self.started)), "present_sec": round(self.present),
                "attention_sec": round(self.attention), "alerts": len(self.alerts),
                "avg_score": round(self.score_sum / self.present) if self.present > 0 else None,
                "top_error": _cap(top[0][0]) if top else None,
                "errors": [{"name": _cap(k), "sec": round(v)} for k, v in top],
                "timeline": [[m, round(s / t)] for m, (t, s) in sorted(self._minutes.items()) if t > 0],
                "alert_list": list(self.alerts[-30:]),
            }


class BreakCheck:
    """
    Kiểm tra còn ngồi không sau khi hết giờ. Gọi tick() mỗi giây với:
      seen_at      lần cuối thấy NGƯỜI        observed_at  lần cuối camera / cảm biến có số liệu
    Trả về: "remind" (còn ngồi → nhắc nghỉ) · "gone" (đã đứng dậy) · "unknown" (không có số liệu để kiểm tra)
            · "stop" (đã nhắc đủ số lần) · None. Ba kết quả sau là kết thúc.
    """
    REPEAT_SEC, MAX_REMINDERS = 60.0, 5
    GONE_SEC, STALE_SEC, NO_DATA_SEC = 8.0, 10.0, 25.0
    DONE = ("gone", "unknown", "stop")

    def __init__(self, now: float):
        self.started = now
        self.reminders = 0
        self._last_remind = None

    def tick(self, now: float, seen_at: float, observed_at: float) -> str | None:
        fresh = observed_at >= self.started and now - observed_at <= self.STALE_SEC
        if not fresh:
            return "unknown" if now - max(self.started, observed_at) >= self.NO_DATA_SEC else None
        if seen_at >= observed_at:                              # số liệu mới nhất vẫn thấy người
            if self._last_remind is not None and now - self._last_remind < self.REPEAT_SEC:
                return None
            if self.reminders >= self.MAX_REMINDERS:
                return "stop"
            self.reminders += 1
            self._last_remind = now
            return "remind"
        return "gone" if now - max(self.started, seen_at) >= self.GONE_SEC else None


# ═════════════════════════════════════════════════════════════════════════════
#  LƯU TRỮ
# ═════════════════════════════════════════════════════════════════════════════
_ready: set = set()


def _ensure():
    key = storage.database_url() or storage.sqlite_path()
    if key in _ready:
        return
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS study_sessions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, started REAL NOT NULL, data TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS study_sessions(
            id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, started DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)""")
    storage.execute("CREATE INDEX IF NOT EXISTS idx_sess_user ON study_sessions(user_id, started)")
    storage.ddl(
        """CREATE TABLE IF NOT EXISTS false_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, ts REAL NOT NULL,
            kind TEXT NOT NULL, text TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS false_reports(
            id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, ts DOUBLE PRECISION NOT NULL,
            kind TEXT NOT NULL, text TEXT NOT NULL)""")
    _ready.add(key)


def save(user_id: str, summary: dict) -> int | None:
    """Lưu phiên vừa xong. Phiên quá ngắn → bỏ qua (None)."""
    if summary["elapsed_sec"] < MIN_SESSION_SEC:
        return None
    _ensure()
    return storage.insert("INSERT INTO study_sessions(user_id, started, data) VALUES(?,?,?)",
                          (user_id, float(summary["started"]), json.dumps(summary, ensure_ascii=False)))


def recent(user_id: str, limit: int = 8) -> list[dict]:
    """Các phiên gần nhất, mới nhất trước."""
    _ensure()
    rows = storage.query("SELECT id, data FROM study_sessions WHERE user_id=? ORDER BY id DESC LIMIT ?",
                         (user_id, int(limit)))
    return [{"id": int(r["id"]), **json.loads(r["data"])} for r in rows]


def compare(cur: dict, prev: dict | None) -> dict | None:
    """So với phiên trước theo TỈ LỆ thời gian tư thế cần chú ý (hai phiên có thể dài ngắn khác nhau)."""
    if not prev or not cur.get("present_sec") or not prev.get("present_sec"):
        return None
    a = 100.0 * cur["attention_sec"] / cur["present_sec"]
    b = 100.0 * prev["attention_sec"] / prev["present_sec"]
    trend = "better" if a <= b - 3 else "worse" if a >= b + 3 else "same"
    return {"trend": trend, "now_pct": round(a), "prev_pct": round(b)}


def add_false_report(user_id: str, kind: str, text: str, ts: float | None = None) -> bool:
    text = " ".join(str(text or "").split())[:300]
    if kind not in FALSE_KINDS or not text:
        return False
    _ensure()
    storage.insert("INSERT INTO false_reports(user_id, ts, kind, text) VALUES(?,?,?,?)",
                   (user_id, time.time() if ts is None else float(ts), kind, text))
    return True


def false_reports(user_id: str, limit: int = 100) -> list[dict]:
    _ensure()
    rows = storage.query("SELECT ts, kind, text FROM false_reports WHERE user_id=? ORDER BY id DESC LIMIT ?",
                         (user_id, int(limit)))
    return [{"ts": float(r["ts"]), "kind": r["kind"], "kind_name": FALSE_KINDS.get(r["kind"], r["kind"]),
             "text": r["text"]} for r in rows]
