"""Async client for MAX Bot API."""

from __future__ import annotations

import logging
import json
from typing import Any
from urllib.parse import quote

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
        return await resp.json()


async def get_updates(marker: int | None, timeout: int = 30) -> dict[str, Any]:
    params: dict[str, Any] = {
        "timeout": timeout,
        "limit": 100,
        "types": "message_created,message_callback,bot_started,bot_added",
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
        return await resp.json()


async def send_message(
    user_id: int,
    text: str,
    attachments: list[dict] | None = None,
) -> bool:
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
        if resp.ok:
            return True
        logger.error("POST /messages %s: %s", resp.status, (await resp.text())[:500])
        return False


async def answer_callback(
    callback_id: str,
    *,
    text: str | None = None,
    attachments: list[dict] | None = None,
    notification: str = "",
) -> None:
    body: dict[str, Any] = {}
    if notification:
        body["notification"] = notification[:200]
    if text is not None:
        message: dict[str, Any] = {"text": text[:4000], "format": "html"}
        if attachments is not None:
            message["attachments"] = attachments
        body["message"] = message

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


async def get_chat(chat_id: int) -> dict[str, Any] | None:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if resp.ok:
            data = await resp.json()
            return data if isinstance(data, dict) else None
        logger.error("GET /chats/%s %s: %s", chat_id, resp.status, (await resp.text())[:500])
        return None


async def get_chat_by_link(chat_link: str) -> dict[str, Any] | None:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{quote(chat_link, safe='@')}",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if resp.ok:
            data = await resp.json()
            return data if isinstance(data, dict) else None
        logger.info("GET /chats/%s %s: %s", chat_link, resp.status, (await resp.text())[:300])
        return None


async def get_chat_member(chat_id: int, user_id: int) -> dict[str, Any] | None:
    """Return member dict if the user is in the chat, otherwise None.

    Raises RuntimeError if the bot cannot check membership.
    """
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}/members",
        headers=_headers(),
        params={"user_ids": str(user_id)},
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        text = await resp.text()
        if resp.status in (403, 404):
            raise RuntimeError(f"cannot check channel members: {resp.status} {text[:300]}")
        if not resp.ok:
            raise RuntimeError(f"members request failed: {resp.status} {text[:300]}")
        try:
            data = json.loads(text)
        except Exception as exc:
            raise RuntimeError(f"invalid members response: {text[:300]}") from exc
        members = data.get("members") if isinstance(data, dict) else None
        if not isinstance(members, list):
            return None
        for member in members:
            if isinstance(member, dict) and int(member.get("user_id") or 0) == user_id:
                return member
        return None


async def get_bot_membership(chat_id: int) -> dict[str, Any] | None:
    session = await get_session()
    async with session.get(
        f"{HELP_MAX_API_URL}/chats/{chat_id}/members/me",
        headers=_headers(),
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        if resp.ok:
            data = await resp.json()
            return data if isinstance(data, dict) else None
        logger.error("GET /chats/%s/members/me %s: %s", chat_id, resp.status, (await resp.text())[:500])
        return None


async def register_webhook(url: str, secret: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {
        "url": url,
        "update_types": ["message_created", "message_callback", "bot_started", "bot_added"],
    }
    if secret:
        body["secret"] = secret
    session = await get_session()
    async with session.post(
        f"{HELP_MAX_API_URL}/subscriptions",
        headers=_headers(),
        json=body,
        timeout=aiohttp.ClientTimeout(total=15),
    ) as resp:
        data = await resp.json(content_type=None)
        if not resp.ok:
            logger.error("POST /subscriptions %s: %s", resp.status, data)
            resp.raise_for_status()
        return data if isinstance(data, dict) else {"result": data}
