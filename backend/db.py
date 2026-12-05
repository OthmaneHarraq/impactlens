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

            -- One analysis session = one uploaded dataset + a thread of report versions.
            CREATE TABLE IF NOT EXISTS sessions (
                id                TEXT PRIMARY KEY,
                profile_id        INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                saved             INTEGER NOT NULL DEFAULT 0,
                dataset_name      TEXT,
                stripped_columns  TEXT NOT NULL DEFAULT '{}',
                created_at        TEXT NOT NULL
            );

            -- v1, v2, v3 ... of the answer within a session.
            CREATE TABLE IF NOT EXISTS versions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id   TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                number       INTEGER NOT NULL,
                question     TEXT NOT NULL,
                result       TEXT NOT NULL,     -- JSON: report, code runs, guidance, trace, flags
                created_at   TEXT NOT NULL,
                UNIQUE (session_id, number)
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


# --- Sessions -----------------------------------------------------------------
def _row_to_session(row: sqlite3.Row) -> dict:
    session = dict(row)
    session["saved"] = bool(session["saved"])
    session["stripped_columns"] = json.loads(session["stripped_columns"] or "{}")
    return session


def create_session(session_id: str, profile_id: int) -> dict:
    with connect() as conn:
        conn.execute("INSERT INTO sessions (id, profile_id, created_at) VALUES (?, ?, ?)",
                     (session_id, profile_id, _now()))
    return get_session(session_id)


def get_session(session_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_session(row) if row else None


def list_sessions(profile_id: int | None = None, saved_only: bool = False) -> list[dict]:
    query, args = "SELECT * FROM sessions WHERE 1=1", []
    if profile_id is not None:
        query, args = query + " AND profile_id = ?", args + [profile_id]
    if saved_only:
        query += " AND saved = 1"
    with connect() as conn:
        rows = conn.execute(query + " ORDER BY created_at DESC", args).fetchall()
    return [_row_to_session(r) for r in rows]


def set_session_dataset(session_id: str, dataset_name: str, stripped: dict) -> None:
    with connect() as conn:
        conn.execute("UPDATE sessions SET dataset_name = ?, stripped_columns = ? WHERE id = ?",
                     (dataset_name, json.dumps(stripped), session_id))


def set_session_saved(session_id: str, saved: bool) -> None:
    with connect() as conn:
        conn.execute("UPDATE sessions SET saved = ? WHERE id = ?", (int(saved), session_id))


def delete_session(session_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


# --- Versions -----------------------------------------------------------------
def add_version(session_id: str, question: str, result: dict) -> dict:
    with connect() as conn:
        (last,) = conn.execute("SELECT COALESCE(MAX(number), 0) FROM versions WHERE session_id = ?",
                               (session_id,)).fetchone()
        conn.execute(
            "INSERT INTO versions (session_id, number, question, result, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, last + 1, question, json.dumps(result), _now()),
        )
    return list_versions(session_id)[-1]


def list_versions(session_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM versions WHERE session_id = ? ORDER BY number",
                            (session_id,)).fetchall()
    return [{**dict(r), "result": json.loads(r["result"])} for r in rows]


def delete_versions_after(session_id: str, number: int) -> int:
    """Roll back: remove every version newer than `number`."""
    with connect() as conn:
        cur = conn.execute("DELETE FROM versions WHERE session_id = ? AND number > ?", (session_id, number))
    return cur.rowcount
