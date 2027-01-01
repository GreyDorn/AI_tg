from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiosqlite

from config import DATABASE_PATH


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Stats:
    total_users: int
    new_users: int
    active_users: int
    visits: int
    links: int
    downloads_ok: int
    downloads_fail: int
    bytes_sent: int
    platforms: list[tuple[str, int]]
    qualities: list[tuple[str, int]]
    top_users: list[tuple[int, str, int]]


class Database:
    def __init__(self, path: Path = DATABASE_PATH) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL,
                language_code TEXT,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                platform TEXT,
                quality TEXT,
                file_size INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS oversized_qualities (
                url TEXT NOT NULL,
                quality TEXT NOT NULL,
                file_size INTEGER,
                created_at TEXT NOT NULL,
                PRIMARY KEY (url, quality)
            );

            CREATE TABLE IF NOT EXISTS sent_media (
                url TEXT PRIMARY KEY,
                file_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                title TEXT,
                duration INTEGER,
                width INTEGER,
                height INTEGER,
                file_size INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at);
            CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
            CREATE INDEX IF NOT EXISTS idx_users_last_seen ON users(last_seen);
            """
        )
        await self._conn.commit()
        await self._ensure_column("events", "url", "TEXT")
        await self._ensure_column("events", "error", "TEXT")

    async def _ensure_column(self, table: str, column: str, definition: str) -> None:
        async with self.conn.execute(f"PRAGMA table_info({table})") as cursor:
            columns = {str(row["name"]) for row in await cursor.fetchall()}
        if column not in columns:
            await self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            await self.conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных ещё не открыта")
        return self._conn

    async def get_setting(self, key: str) -> str | None:
        async with self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ) as cursor:
            row = await cursor.fetchone()
        return None if row is None else str(row["value"])

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.conn.commit()

    async def touch_user(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
        language_code: str | None,
    ) -> bool:
        now = _iso(utcnow())
        async with self.conn.execute(
            "SELECT id FROM users WHERE id = ?", (user_id,)
        ) as cursor:
            exists = await cursor.fetchone()

        if exists:
            await self.conn.execute(
                """
                UPDATE users
                SET username = ?, full_name = ?, language_code = ?, last_seen = ?
                WHERE id = ?
                """,
                (username, full_name, language_code, now, user_id),
            )
            await self.conn.commit()
            return False

        await self.conn.execute(
            """
            INSERT INTO users(id, username, full_name, language_code, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, full_name, language_code, now, now),
        )
        await self.conn.commit()
        return True

    async def add_event(
        self,
        user_id: int,
        event_type: str,
        platform: str | None = None,
        quality: str | None = None,
        file_size: int | None = None,
        url: str | None = None,
        error: str | None = None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO events(user_id, event_type, platform, quality, file_size, url, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, event_type, platform, quality, file_size, url, error, _iso(utcnow())),
        )
        await self.conn.commit()

    async def get_failed_links(self, days: int = 1, limit: int = 20) -> list[tuple[str, str, str]]:
        since = _iso(utcnow() - timedelta(days=days))
        async with self.conn.execute(
            """
            SELECT COALESCE(url, ''), COALESCE(platform, ''), COALESCE(error, 'failed')
            FROM events
            WHERE event_type = 'download_fail' AND created_at >= ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (since, limit),
        ) as cursor:
            rows = await cursor.fetchall()
        return [(str(row[0]), str(row[1]), str(row[2])) for row in rows]

    async def remember_oversized(
        self,
        url: str,
        quality: str,
        file_size: int | None = None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO oversized_qualities(url, quality, file_size, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(url, quality) DO UPDATE SET
                file_size = excluded.file_size,
                created_at = excluded.created_at
            """,
            (url, quality, file_size, _iso(utcnow())),
        )
        await self.conn.commit()

    async def get_oversized_qualities(self, url: str) -> set[str]:
        async with self.conn.execute(
            "SELECT quality FROM oversized_qualities WHERE url = ?",
            (url,),
        ) as cursor:
            rows = await cursor.fetchall()
        return {str(row["quality"]) for row in rows}

    async def remember_sent_media(
        self,
        url: str,
        file_id: str,
        kind: str,
        title: str | None = None,
        duration: int | None = None,
        width: int | None = None,
        height: int | None = None,
        file_size: int | None = None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO sent_media(
                url, file_id, kind, title, duration, width, height, file_size, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                file_id = excluded.file_id,
                kind = excluded.kind,
                title = excluded.title,
                duration = excluded.duration,
                width = excluded.width,
                height = excluded.height,
                file_size = excluded.file_size,
                created_at = excluded.created_at
            """,
            (url, file_id, kind, title, duration, width, height, file_size, _iso(utcnow())),
        )
        await self.conn.commit()

    async def get_sent_media(self, url: str) -> dict[str, object] | None:
        async with self.conn.execute(
            """
            SELECT file_id, kind, title, duration, width, height, file_size
            FROM sent_media WHERE url = ?
            """,
            (url,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return {
            "file_id": str(row["file_id"]),
            "kind": str(row["kind"]),
            "title": row["title"],
            "duration": row["duration"],
            "width": row["width"],
            "height": row["height"],
            "file_size": row["file_size"],
        }

    async def forget_sent_media(self, url: str) -> None:
        await self.conn.execute("DELETE FROM sent_media WHERE url = ?", (url,))
        await self.conn.commit()

    async def get_stats(self, days: int | None = None) -> Stats:
        since = None
        if days is not None:
            since = _iso(utcnow() - timedelta(days=days))

        async def scalar(sql: str, params: tuple = ()) -> int:
            async with self.conn.execute(sql, params) as cursor:
                row = await cursor.fetchone()
            return int(row[0] or 0)

        if since is None:
            total_users = await scalar("SELECT COUNT(*) FROM users")
            new_users = total_users
            active_users = total_users
            visits = await scalar("SELECT COUNT(*) FROM events WHERE event_type = 'visit'")
            links = await scalar("SELECT COUNT(*) FROM events WHERE event_type = 'link'")
            downloads_ok = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'download_ok'"
            )
            downloads_fail = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'download_fail'"
            )
            bytes_sent = await scalar(
                "SELECT COALESCE(SUM(file_size), 0) FROM events WHERE event_type = 'download_ok'"
            )
            platform_sql = """
                SELECT COALESCE(platform, 'other') AS platform, COUNT(*) AS cnt
                FROM events WHERE event_type = 'download_ok'
                GROUP BY 1 ORDER BY cnt DESC LIMIT 8
            """
            quality_sql = """
                SELECT COALESCE(quality, 'unknown') AS quality, COUNT(*) AS cnt
                FROM events WHERE event_type = 'download_ok'
                GROUP BY 1 ORDER BY cnt DESC LIMIT 8
            """
            top_sql = """
                SELECT u.id, u.full_name, COUNT(*) AS cnt
                FROM events e
                JOIN users u ON u.id = e.user_id
                WHERE e.event_type = 'download_ok'
                GROUP BY u.id
                ORDER BY cnt DESC
                LIMIT 5
            """
            platform_params: tuple = ()
            quality_params: tuple = ()
            top_params: tuple = ()
        else:
            total_users = await scalar("SELECT COUNT(*) FROM users")
            new_users = await scalar(
                "SELECT COUNT(*) FROM users WHERE first_seen >= ?", (since,)
            )
            active_users = await scalar(
                "SELECT COUNT(*) FROM users WHERE last_seen >= ?", (since,)
            )
            visits = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'visit' AND created_at >= ?",
                (since,),
            )
            links = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'link' AND created_at >= ?",
                (since,),
            )
            downloads_ok = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'download_ok' AND created_at >= ?",
                (since,),
            )
            downloads_fail = await scalar(
                "SELECT COUNT(*) FROM events WHERE event_type = 'download_fail' AND created_at >= ?",
                (since,),
            )
            bytes_sent = await scalar(
                """
                SELECT COALESCE(SUM(file_size), 0) FROM events
                WHERE event_type = 'download_ok' AND created_at >= ?
                """,
                (since,),
            )
            platform_sql = """
                SELECT COALESCE(platform, 'other') AS platform, COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'download_ok' AND created_at >= ?
                GROUP BY 1 ORDER BY cnt DESC LIMIT 8
            """
            quality_sql = """
                SELECT COALESCE(quality, 'unknown') AS quality, COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'download_ok' AND created_at >= ?
                GROUP BY 1 ORDER BY cnt DESC LIMIT 8
            """
            top_sql = """
                SELECT u.id, u.full_name, COUNT(*) AS cnt
                FROM events e
                JOIN users u ON u.id = e.user_id
                WHERE e.event_type = 'download_ok' AND e.created_at >= ?
                GROUP BY u.id
                ORDER BY cnt DESC
                LIMIT 5
            """
            platform_params = (since,)
            quality_params = (since,)
            top_params = (since,)

        async with self.conn.execute(platform_sql, platform_params) as cursor:
            platforms = [(str(r["platform"]), int(r["cnt"])) for r in await cursor.fetchall()]
        async with self.conn.execute(quality_sql, quality_params) as cursor:
            qualities = [(str(r["quality"]), int(r["cnt"])) for r in await cursor.fetchall()]
        async with self.conn.execute(top_sql, top_params) as cursor:
            top_users = [
                (int(r["id"]), str(r["full_name"]), int(r["cnt"]))
                for r in await cursor.fetchall()
            ]

        return Stats(
            total_users=total_users,
            new_users=new_users,
            active_users=active_users,
            visits=visits,
            links=links,
            downloads_ok=downloads_ok,
            downloads_fail=downloads_fail,
            bytes_sent=bytes_sent,
            platforms=platforms,
            qualities=qualities,
            top_users=top_users,
        )


db = Database()
