"""SQLite profile for the help bot."""

from __future__ import annotations

from dataclasses import dataclass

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

_HISTORY_LIMIT = 8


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


async def init_db() -> None:
    async with aiosqlite.connect(HELP_BOT_DB) as db:
        await db.execute(_SCHEMA)
        await db.execute(_CHAT_SCHEMA)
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


async def add_chat(user_id: int, role: str, content: str) -> None:
    text = content.strip()
    if not text:
        return
    async with aiosqlite.connect(HELP_BOT_DB) as db:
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
