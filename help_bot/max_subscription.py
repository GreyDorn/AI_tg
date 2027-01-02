"""Require a MAX channel subscription before the help bot talks to a user."""

from __future__ import annotations

import logging

from config import HELP_MAX_CHANNEL, HELP_MAX_CHANNEL_ID
from help_bot import max_api

logger = logging.getLogger(__name__)


def channel_link() -> str:
    return f"https://max.ru/{HELP_MAX_CHANNEL}"


async def ensure_bot_can_check() -> None:
    try:
        chat = await max_api.get_chat(HELP_MAX_CHANNEL_ID)
        member = await max_api.get_my_membership(HELP_MAX_CHANNEL_ID)
    except Exception:
        logger.exception(
            "Не удалось проверить канал %s. Добавьте бота администратором канала.",
            channel_link(),
        )
        return

    link = str(chat.get("link") or "")
    if HELP_MAX_CHANNEL not in link:
        logger.error("Канал MAX %s не совпал со ссылкой %s", HELP_MAX_CHANNEL_ID, link)
        return
    if not member.get("is_admin") and not member.get("is_owner"):
        logger.error(
            "Бот есть в канале %s, но он не администратор. Без этого подписку проверить нельзя.",
            channel_link(),
        )
        return
    logger.info("Проверка подписки на %s включена", channel_link())


async def is_subscribed(user_id: int) -> bool | None:
    """True if subscribed, False if not, None if the check itself failed."""
    try:
        members = await max_api.get_members(HELP_MAX_CHANNEL_ID, [user_id])
    except Exception:
        logger.exception("Не удалось проверить подписку пользователя MAX %s", user_id)
        return None
    return any(int(member.get("user_id") or 0) == user_id for member in members)
