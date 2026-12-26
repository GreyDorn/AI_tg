"""Async client for MAX Bot API."""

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
        return await resp.json()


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


async def register_webhook(url: str, secret: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {
        "url": url,
        "update_types": ["message_created", "message_callback", "bot_started"],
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
