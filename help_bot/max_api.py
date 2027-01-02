"""Async client for the MAX Bot API."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp

from config import HELP_MAX_API_URL, HELP_MAX_BOT_TOKEN
from help_bot.ssl_context import max_ssl_context

logger = logging.getLogger(__name__)

_session: aiohttp.ClientSession | None = None


def _headers() -> dict[str, str]:
    return {
        "Authorization": HELP_MAX_BOT_TOKEN,
        "Content-Type": "application/json",
    }


async def get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=max_ssl_context()),
        )
    return _session


async def close_session() -> None:
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None


async def get_me() -> dict[str, Any]:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/me",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        return data if isinstance(data, dict) else {}


async def set_commands() -> None:
    session = await get_session()
    async with session.patch(
        f"{HELP_MAX_API_URL}/me/commands",
        headers=_headers(),
        json={
            "commands": [
                {"name": "start", "description": "Показать, с чем помогает бот"},
                {"name": "help", "description": "Показать, с чем помогает бот"},
            ]
        },
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if not resp.ok:
            logger.warning("Не удалось обновить команды MAX-бота: %s %s", resp.status, (await resp.text())[:300])


async def get_updates(marker: int | None, timeout: int = 30) -> dict[str, Any]:
    params: dict[str, Any] = {
        "timeout": timeout,
        "limit": 100,
        "types": "message_created,message_callback,bot_started",
    }
    if marker is not None:
        params["marker"] = marker
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/updates",
        headers=_headers(),
        params=params,
        timeout=aiohttp.ClientTimeout(total=timeout + 15),
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        return data if isinstance(data, dict) else {}


async def send_message(
    user_id: int,
    text: str,
    attachments: list[dict] | None = None,
) -> str:
    body: dict[str, Any] = {
        "text": text[:4000],
        "format": "html",
    }
    if attachments:
        body["attachments"] = attachments
    session = await get_session()
    async with session.post(
        f"{HELP_MAX_API_URL}/messages",
        headers=_headers(),
        params={"user_id": user_id},
        json=body,
        timeout=aiohttp.ClientTimeout(total=30),
    ) as resp:
        raw = await resp.text()
        if not resp.ok:
            logger.error("POST /messages %s: %s", resp.status, raw[:500])
            return ""
        try:
            data = await resp.json(content_type=None)
        except Exception:
            return ""
        message = data.get("message") if isinstance(data, dict) else None
        body_data = message.get("body") if isinstance(message, dict) else None
        mid = body_data.get("mid") if isinstance(body_data, dict) else None
        return str(mid) if mid else ""


async def delete_message(message_id: str) -> None:
    if not message_id:
        return
    session = await get_session()
    async with session.delete(
        f"{HELP_MAX_API_URL}/messages",
        headers=_headers(),
        params={"message_id": message_id},
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if not resp.ok:
            logger.debug("DELETE /messages %s: %s", resp.status, (await resp.text())[:200])


async def answer_callback(callback_id: str, notification: str = "") -> None:
    body: dict[str, Any] = {}
    if notification:
        body["notification"] = notification[:200]
    session = await get_session()
    async with session.post(
        f"{HELP_MAX_API_URL}/answers",
        headers=_headers(),
        params={"callback_id": callback_id},
        json=body,
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if not resp.ok:
            logger.error("POST /answers %s: %s", resp.status, (await resp.text())[:500])


async def get_chat(chat_id: int) -> dict[str, Any]:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        return data if isinstance(data, dict) else {}


async def get_my_membership(chat_id: int) -> dict[str, Any]:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}/members/me",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        return data if isinstance(data, dict) else {}


async def get_members(chat_id: int, user_ids: list[int]) -> list[dict[str, Any]]:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}/members",
        headers=_headers(),
        params={"user_ids": ",".join(str(user_id) for user_id in user_ids)},
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()
        members = data.get("members") if isinstance(data, dict) else None
        if not isinstance(members, list):
            return []
        return [item for item in members if isinstance(item, dict)]


async def download_bytes(url: str) -> bytes:
    session = await get_session()
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=40)) as resp:
        resp.raise_for_status()
        return await resp.read()
