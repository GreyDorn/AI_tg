"""SQLite profile for the help bot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from config import HELP_BOT_DB

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY,
    current_city TEXT NOT NULL DEFAULT '',
    home_city TEXT NOT NULL DEFAULT '',
    budget TEXT NOT NULL DEFAULT '',
    shelter TEXT NOT NULL DEFAULT '',
    lawyer TEXT NOT NULL DEFAULT '',
    waiting TEXT NOT NULL DEFAULT ''
)
"""

_CHAT_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL
)
"""

_HISTORY_LIMIT = 30

_AI_USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_usage (
    day TEXT PRIMARY KEY,
    requests INTEGER NOT NULL DEFAULT 0,
    tokens INTEGER NOT NULL DEFAULT 0,
    limit_requests INTEGER NOT NULL DEFAULT 0,
    remaining_requests INTEGER NOT NULL DEFAULT 0,
    reset_requests TEXT NOT NULL DEFAULT '',
    limit_tokens INTEGER NOT NULL DEFAULT 0,
    remaining_tokens INTEGER NOT NULL DEFAULT 0,
    reset_tokens TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
)
"""

_REQUEST_LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS request_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    created_at TEXT NOT NULL,
    text TEXT NOT NULL
)
"""

_STATS_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_stats (
    user_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL DEFAULT '',
    requests_total INTEGER NOT NULL DEFAULT 0,
    requests_today INTEGER NOT NULL DEFAULT 0,
    buttons_total INTEGER NOT NULL DEFAULT 0,
    today TEXT NOT NULL DEFAULT '',
    last_seen TEXT NOT NULL DEFAULT '',
    memory_full INTEGER NOT NULL DEFAULT 0,
    dropped_messages INTEGER NOT NULL DEFAULT 0
)
"""


@dataclass
class Profile:
    user_id: int
    current_city: str = ""
    home_city: str = ""
    budget: str = ""
    shelter: str = ""
    lawyer: str = ""
    waiting: str = ""

    @property
    def has_route(self) -> bool:
        return bool(self.current_city and self.home_city)


async def _ensure_greeted_column(db: aiosqlite.Connection) -> None:
    cursor = await db.execute("PRAGMA table_info(profiles)")
    columns = {row[1] for row in await cursor.fetchall()}
    if "greeted" not in columns:
        await db.execute("ALTER TABLE profiles ADD COLUMN greeted INTEGER NOT NULL DEFAULT 0")


async def was_greeted(user_id: int) -> bool:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        cursor = await db.execute("SELECT greeted FROM profiles WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
    return bool(row and row[0])


async def mark_greeted(user_id: int) -> None:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            "INSERT INTO profiles (user_id, greeted) VALUES (?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET greeted = 1",
            (user_id,),
        )
        await db.commit()


async def init_db(db_path: str | None = None) -> None:
    async with aiosqlite.connect(_db_path(db_path)) as db:
        await db.execute(_SCHEMA)
        await db.execute(_CHAT_SCHEMA)
        await db.execute(_STATS_SCHEMA)
        await db.execute(_AI_USAGE_SCHEMA)
        await db.execute(_REQUEST_LOG_SCHEMA)
        await _ensure_greeted_column(db)
        await db.execute(
            """
            INSERT OR IGNORE INTO user_stats (user_id, requests_total, requests_today, today)
            SELECT
                p.user_id,
                (SELECT COUNT(*) FROM chat_messages c WHERE c.user_id = p.user_id AND c.role = 'user'),
                0,
                ''
            FROM profiles p
            """
        )
        cursor = await db.execute("SELECT COUNT(*) FROM request_log")
        logged = await cursor.fetchone()
        if logged and int(logged[0]) == 0:
            await db.execute(
                """
                INSERT INTO request_log (user_id, day, created_at, text)
                SELECT user_id, ?, 'из памяти разговора', content
                FROM chat_messages
                WHERE role = 'user'
                ORDER BY id
                """,
                (_today(),),
            )
        await db.commit()


def _row_to_profile(row: aiosqlite.Row) -> Profile:
    return Profile(
        user_id=int(row["user_id"]),
        current_city=row["current_city"] or "",
        home_city=row["home_city"] or "",
        budget=row["budget"] or "",
        shelter=row["shelter"] or "",
        lawyer=row["lawyer"] or "",
        waiting=row["waiting"] or "",
    )


async def get_or_create(user_id: int) -> Profile:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            "INSERT OR IGNORE INTO profiles (user_id) VALUES (?)",
            (user_id,),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        return Profile(user_id=user_id)
    return _row_to_profile(row)


async def save(profile: Profile) -> None:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            """
            INSERT INTO profiles (
                user_id, current_city, home_city, budget, shelter, lawyer, waiting
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                current_city = excluded.current_city,
                home_city = excluded.home_city,
                budget = excluded.budget,
                shelter = excluded.shelter,
                lawyer = excluded.lawyer,
                waiting = excluded.waiting
            """,
            (
                profile.user_id,
                profile.current_city,
                profile.home_city,
                profile.budget,
                profile.shelter,
                profile.lawyer,
                profile.waiting,
            ),
        )
        await db.commit()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


async def touch_user(user_id: int, username: str = "", full_name: str = "") -> None:
    today = _today()
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            """
            INSERT INTO user_stats (user_id, username, full_name, today, last_seen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = CASE WHEN excluded.username != '' THEN excluded.username ELSE user_stats.username END,
                full_name = CASE WHEN excluded.full_name != '' THEN excluded.full_name ELSE user_stats.full_name END,
                last_seen = excluded.last_seen,
                requests_today = CASE WHEN user_stats.today = excluded.today THEN user_stats.requests_today ELSE 0 END,
                today = excluded.today
            """,
            (user_id, username, full_name, today, _now()),
        )
        await db.commit()


async def add_request(user_id: int) -> None:
    today = _today()
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            """
            INSERT INTO user_stats (user_id, requests_total, requests_today, today, last_seen)
            VALUES (?, 1, 1, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                requests_total = user_stats.requests_total + 1,
                requests_today = CASE WHEN user_stats.today = excluded.today THEN user_stats.requests_today + 1 ELSE 1 END,
                today = excluded.today,
                last_seen = excluded.last_seen
            """,
            (user_id, today, _now()),
        )
        await db.commit()


async def add_button(user_id: int) -> None:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            """
            INSERT INTO user_stats (user_id, buttons_total, today, last_seen)
            VALUES (?, 1, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                buttons_total = user_stats.buttons_total + 1,
                last_seen = excluded.last_seen
            """,
            (user_id, _today(), _now()),
        )
        await db.commit()


async def add_user_text(user_id: int, text: str) -> None:
    clean = " ".join(text.split())
    if not clean:
        return
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            "INSERT INTO request_log (user_id, day, created_at, text) VALUES (?, ?, ?, ?)",
            (user_id, _today(), _now(), clean[:1000]),
        )
        await db.commit()


async def add_chat(user_id: int, role: str, content: str) -> None:
    text = content.strip()
    if not text:
        return
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM chat_messages WHERE user_id = ?",
            (user_id,),
        )
        before_row = await cursor.fetchone()
        before = int(before_row[0]) if before_row else 0
        await db.execute(
            "INSERT INTO chat_messages (user_id, role, content) VALUES (?, ?, ?)",
            (user_id, role, text[:2000]),
        )
        await db.execute(
            """
            DELETE FROM chat_messages
            WHERE user_id = ?
              AND id NOT IN (
                  SELECT id FROM chat_messages
                  WHERE user_id = ?
                  ORDER BY id DESC
                  LIMIT ?
              )
            """,
            (user_id, user_id, _HISTORY_LIMIT),
        )
        cursor = await db.execute(
            "SELECT COUNT(*) FROM chat_messages WHERE user_id = ?",
            (user_id,),
        )
        count_row = await cursor.fetchone()
        stored = int(count_row[0]) if count_row else 0
        dropped = max(0, before + 1 - stored)
        if dropped:
            await db.execute(
                """
                INSERT INTO user_stats (user_id, memory_full, dropped_messages, today, last_seen)
                VALUES (?, 1, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    memory_full = 1,
                    dropped_messages = user_stats.dropped_messages + excluded.dropped_messages
                """,
                (user_id, dropped, _today(), _now()),
            )
        await db.commit()


async def recent_chat(user_id: int) -> list[tuple[str, str]]:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        cursor = await db.execute(
            """
            SELECT role, content FROM chat_messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, _HISTORY_LIMIT),
        )
        rows = await cursor.fetchall()
    rows.reverse()
    return [(str(role), str(content)) for role, content in rows]


def _db_path(db_path: str | None) -> str:
    return db_path or HELP_BOT_DB


async def report_rows(db_path: str | None = None) -> list[dict]:
    today = _today()
    async with aiosqlite.connect(_db_path(db_path)) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT
                p.user_id,
                p.current_city,
                p.home_city,
                COALESCE(s.username, '') AS username,
                COALESCE(s.full_name, '') AS full_name,
                COALESCE(s.requests_total, 0) AS requests_total,
                CASE WHEN s.today = ? THEN COALESCE(s.requests_today, 0) ELSE 0 END AS requests_today,
                COALESCE(s.buttons_total, 0) AS buttons_total,
                COALESCE(s.last_seen, '') AS last_seen,
                COALESCE(s.memory_full, 0) AS memory_full,
                COALESCE(s.dropped_messages, 0) AS dropped_messages,
                (
                    SELECT COUNT(*) FROM chat_messages c WHERE c.user_id = p.user_id
                ) AS stored_messages
            FROM profiles p
            LEFT JOIN user_stats s ON s.user_id = p.user_id
            ORDER BY requests_total DESC, p.user_id
            """,
            (today,),
        )
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


def history_limit() -> int:
    return _HISTORY_LIMIT


def _header_int(value: str | None) -> int:
    if not value:
        return 0
    digits = "".join(ch for ch in value if ch.isdigit())
    return int(digits) if digits else 0


async def add_ai_usage(
    tokens: int,
    *,
    limit_requests: str = "",
    remaining_requests: str = "",
    reset_requests: str = "",
    limit_tokens: str = "",
    remaining_tokens: str = "",
    reset_tokens: str = "",
) -> None:
    day = _today()
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(
            """
            INSERT INTO ai_usage (
                day, requests, tokens, limit_requests, remaining_requests, reset_requests,
                limit_tokens, remaining_tokens, reset_tokens, updated_at
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(day) DO UPDATE SET
                requests = ai_usage.requests + 1,
                tokens = ai_usage.tokens + excluded.tokens,
                limit_requests = excluded.limit_requests,
                remaining_requests = excluded.remaining_requests,
                reset_requests = excluded.reset_requests,
                limit_tokens = excluded.limit_tokens,
                remaining_tokens = excluded.remaining_tokens,
                reset_tokens = excluded.reset_tokens,
                updated_at = excluded.updated_at
            """,
            (
                day,
                max(0, tokens),
                _header_int(limit_requests),
                _header_int(remaining_requests),
                reset_requests,
                _header_int(limit_tokens),
                _header_int(remaining_tokens),
                reset_tokens,
                _now(),
            ),
        )
        await db.commit()


async def ai_usage_today(db_path: str | None = None) -> dict | None:
    async with aiosqlite.connect(_db_path(db_path)) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM ai_usage WHERE day = ?", (_today(),))
        row = await cursor.fetchone()
    return dict(row) if row else None


async def requests_today(db_path: str | None = None) -> list[dict]:
    async with aiosqlite.connect(_db_path(db_path)) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT
                r.user_id,
                r.created_at,
                r.text,
                COALESCE(s.full_name, '') AS full_name,
                COALESCE(s.username, '') AS username
            FROM request_log r
            LEFT JOIN user_stats s ON s.user_id = r.user_id
            WHERE r.day = ?
            ORDER BY r.id
            """,
            (_today(),),
        )
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]
