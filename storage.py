"""
storage.py — Kết nối cơ sở dữ liệu dùng chung cho bộ nhớ dài hạn của PostureGuard
═══════════════════════════════════════════════════════════════════════════
  • Có DATABASE_URL (postgresql://… — vd Neon Postgres miễn phí) → dữ liệu còn nguyên khi Render
    deploy / khởi động lại (ổ đĩa của Render gói Free bị xoá mỗi lần như vậy).
  • Không có → SQLite tại POSTURE_DB_PATH (mặc định posture_memory.db) như trước đây.

Câu SQL viết MỘT lần với dấu "?" — tự đổi sang "%s" cho Postgres. Cú pháp
INSERT … ON CONFLICT (…) DO UPDATE dùng chung được cho cả hai.
  query(sql, params)  → list[dict]
  execute(sql, params)
  insert(sql, params) → id dòng mới (Postgres: tự thêm RETURNING id)
  ddl(sqlite_sql, postgres_sql)
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager

_lock = threading.RLock()
_pg = None                  # kết nối Postgres dùng chung (autocommit), mở lại khi rớt


def database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip()


def is_postgres() -> bool:
    return database_url().startswith(("postgres://", "postgresql://"))


def sqlite_path() -> str:
    return os.getenv("POSTURE_DB_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "posture_memory.db")


def backend_name() -> str:
    return "postgres" if is_postgres() else "sqlite"


def _pg_sql(sql: str) -> str:
    return sql.replace("?", "%s")


def _pg_connect():
    global _pg
    import psycopg                                   # import muộn: bản SQLite không cần thư viện này
    from psycopg.rows import dict_row
    _pg = psycopg.connect(database_url(), autocommit=True, row_factory=dict_row, connect_timeout=15)
    return _pg


def _pg_run(fn):
    """Chạy fn(conn) trên kết nối chung; kết nối rớt (Neon ngủ, mạng chập) → mở lại và thử đúng 1 lần."""
    global _pg
    with _lock:
        for attempt in (1, 2):
            try:
                conn = _pg if (_pg is not None and not _pg.closed) else _pg_connect()
                return fn(conn)
            except Exception as e:
                import psycopg
                if attempt == 2 or not isinstance(e, (psycopg.OperationalError, psycopg.InterfaceError)):
                    raise
                try:
                    if _pg is not None:
                        _pg.close()
                except Exception:
                    pass
                _pg = None


@contextmanager
def _sqlite():
    conn = sqlite3.connect(sqlite_path(), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def query(sql: str, params=()) -> list[dict]:
    if is_postgres():
        def run(conn):
            with conn.cursor() as cur:
                cur.execute(_pg_sql(sql), tuple(params))
                return [dict(r) for r in cur.fetchall()]
        return _pg_run(run)
    with _lock, _sqlite() as c:
        return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]


def execute(sql: str, params=()) -> None:
    if is_postgres():
        def run(conn):
            with conn.cursor() as cur:
                cur.execute(_pg_sql(sql), tuple(params))
        _pg_run(run)
        return
    with _lock, _sqlite() as c:
        c.execute(sql, tuple(params))


def insert(sql: str, params=()) -> int:
    if is_postgres():
        def run(conn):
            with conn.cursor() as cur:
                cur.execute(_pg_sql(sql) + " RETURNING id", tuple(params))
                return int(cur.fetchone()["id"])
        return _pg_run(run)
    with _lock, _sqlite() as c:
        return int(c.execute(sql, tuple(params)).lastrowid)


def ddl(sqlite_sql: str, postgres_sql: str) -> None:
    execute(postgres_sql if is_postgres() else sqlite_sql)


def reset_connection():
    """Đóng kết nối Postgres (test / đổi DATABASE_URL lúc chạy)."""
    global _pg
    with _lock:
        if _pg is not None:
            try:
                _pg.close()
            except Exception:
                pass
        _pg = None
