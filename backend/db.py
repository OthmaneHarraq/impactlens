"""SQLite storage for organization profiles (sessions and versions come later).

We open a short-lived connection per call. That keeps things thread-safe
(the agent runs in worker threads) without any connection pooling.
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from backend.config import DB_PATH

# Profile fields stored as JSON lists
LIST_FIELDS = ("programs", "metrics")
PROFILE_FIELDS = ("name", "mission", "programs", "metrics", "audience", "tone", "length")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                mission     TEXT NOT NULL DEFAULT '',
                programs    TEXT NOT NULL DEFAULT '[]',
                metrics     TEXT NOT NULL DEFAULT '[]',
                audience    TEXT NOT NULL DEFAULT '',
                tone        TEXT NOT NULL DEFAULT 'plain',
                length      TEXT NOT NULL DEFAULT 'medium',
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            );
            """
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_profile(row: sqlite3.Row) -> dict:
    profile = dict(row)
    for field in LIST_FIELDS:
        profile[field] = json.loads(profile[field] or "[]")
    return profile


def _to_db_values(data: dict) -> dict:
    values = {k: data.get(k) for k in PROFILE_FIELDS}
    for field in LIST_FIELDS:
        values[field] = json.dumps(values[field] or [])
    return values


def list_profiles() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM profiles ORDER BY updated_at DESC").fetchall()
    return [_row_to_profile(r) for r in rows]


def get_profile(profile_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return _row_to_profile(row) if row else None


def create_profile(data: dict) -> dict:
    values = _to_db_values(data)
    now = _now()
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO profiles (name, mission, programs, metrics, audience, tone, length,
                                     created_at, updated_at)
               VALUES (:name, :mission, :programs, :metrics, :audience, :tone, :length,
                       :created_at, :updated_at)""",
            {**values, "created_at": now, "updated_at": now},
        )
        new_id = cur.lastrowid
    return get_profile(new_id)


def update_profile(profile_id: int, data: dict) -> dict | None:
    values = _to_db_values(data)
    with connect() as conn:
        cur = conn.execute(
            """UPDATE profiles SET name=:name, mission=:mission, programs=:programs,
                   metrics=:metrics, audience=:audience, tone=:tone, length=:length,
                   updated_at=:updated_at
               WHERE id=:id""",
            {**values, "updated_at": _now(), "id": profile_id},
        )
        if cur.rowcount == 0:
            return None
    return get_profile(profile_id)


def delete_profile(profile_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    return cur.rowcount > 0
