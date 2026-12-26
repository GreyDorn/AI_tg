"""Require a Telegram channel subscription before the help bot talks to a user."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from config import HELP_REQUIRED_CHANNEL

logger = logging.getLogger(__name__)

_SUBSCRIBED = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.CREATOR,
}


def channel_username() -> str:
    return HELP_REQUIRED_CHANNEL


def channel_link() -> str:
    return f"https://t.me/{HELP_REQUIRED_CHANNEL}"


def channel_chat_id() -> str:
    return f"@{HELP_REQUIRED_CHANNEL}"


async def ensure_bot_can_check(bot: Bot) -> None:
    try:
        chat = await bot.get_chat(channel_chat_id())
        me = await bot.get_me()
        member = await bot.get_chat_member(chat.id, me.id)
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        logger.error(
            "Не удалось проверить канал %s: %s. Добавьте бота администратором канала.",
            channel_link(),
            exc,
        )
        return

    if member.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
        logger.error(
            "Бот есть в канале %s, но он не администратор. Без этого подписку проверить нельзя.",
            channel_link(),
        )
        return
    logger.info("Проверка подписки на %s включена", channel_link())


async def is_subscribed(bot: Bot, user_id: int) -> bool | None:
    """True if subscribed, False if not, None if the check itself failed."""
    try:
        member = await bot.get_chat_member(channel_chat_id(), user_id)
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        logger.error("Не удалось проверить подписку пользователя %s: %s", user_id, exc)
        return None

    if member.status in _SUBSCRIBED:
        return True
    if member.status == ChatMemberStatus.RESTRICTED and getattr(member, "is_member", False):
        return True
    return False
