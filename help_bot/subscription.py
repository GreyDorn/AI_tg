"""Require a MAX channel subscription before the help bot talks to a user."""

from __future__ import annotations

import logging

from config import HELP_REQUIRED_CHANNEL, HELP_REQUIRED_CHANNEL_ID
from help_bot import api

logger = logging.getLogger(__name__)

CHANNEL_LINK = f"https://max.ru/{HELP_REQUIRED_CHANNEL}"

_chat_id: int | None = HELP_REQUIRED_CHANNEL_ID or None


def channel_link() -> str:
    return CHANNEL_LINK


def remember_chat_id(chat_id: int) -> None:
    global _chat_id
    _chat_id = chat_id


async def resolve_channel_id() -> int | None:
    global _chat_id
    if _chat_id:
        return _chat_id

    for link in (HELP_REQUIRED_CHANNEL, f"@{HELP_REQUIRED_CHANNEL}"):
        chat = await api.get_chat_by_link(link)
        if chat and chat.get("chat_id") is not None:
            _chat_id = int(chat["chat_id"])
            logger.info("Канал %s: chat_id=%s", CHANNEL_LINK, _chat_id)
            return _chat_id

    logger.error("Не удалось узнать chat_id канала %s", CHANNEL_LINK)
    return None


async def ensure_bot_can_check() -> None:
    chat_id = await resolve_channel_id()
    if chat_id is None:
        logger.error(
            "Добавьте бота администратором канала %s и при необходимости укажите HELP_REQUIRED_CHANNEL_ID",
            CHANNEL_LINK,
        )
        return

    membership = await api.get_bot_membership(chat_id)
    if not membership:
        logger.error("Бот не видит канал %s. Добавьте его администратором канала.", CHANNEL_LINK)
        return
    if not membership.get("is_admin") and not membership.get("is_owner"):
        logger.error("Бот есть в канале %s, но он не администратор. Без этого подписку проверить нельзя.", CHANNEL_LINK)
        return
    logger.info("Проверка подписки на %s включена", CHANNEL_LINK)


async def is_subscribed(user_id: int) -> bool | None:
    """True if subscribed, False if not, None if the check itself failed."""
    chat_id = await resolve_channel_id()
    if chat_id is None:
        return None
    try:
        member = await api.get_chat_member(chat_id, user_id)
    except Exception:
        logger.exception("Не удалось проверить подписку пользователя %s", user_id)
        return None
    return member is not None


def channel_matches(chat: dict) -> bool:
    link = str(chat.get("link") or "").rstrip("/").lower()
    title_link = f"max.ru/{HELP_REQUIRED_CHANNEL}".lower()
    return link.endswith(title_link) or link.endswith("/" + HELP_REQUIRED_CHANNEL.lower())
