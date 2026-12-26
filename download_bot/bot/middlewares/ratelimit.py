import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from bot.i18n import t
from bot.services.jobs import jobs
from bot.services.urls import extract_url
from config import LINK_COOLDOWN_SECONDS


class LinkRateLimitMiddleware(BaseMiddleware):
    """Новую ссылку можно прислать не чаще одного раза в 5 секунд."""

    def __init__(self) -> None:
        self._last_link_at: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        message = event if isinstance(event, Message) else getattr(event, "message", None)
        tg_user = data.get("event_from_user")
        if not isinstance(message, Message) or tg_user is None:
            return await handler(event, data)

        if not extract_url(message.text or message.caption):
            return await handler(event, data)

        # Пока текущая ссылка не закончена, новую не принимаем и не тратим лимит.
        if jobs.is_occupied(tg_user.id):
            return await handler(event, data)

        now = time.monotonic()
        last = self._last_link_at.get(tg_user.id, 0.0)
        elapsed = now - last
        if elapsed < LINK_COOLDOWN_SECONDS:
            wait_seconds = max(1, int(LINK_COOLDOWN_SECONDS - elapsed + 0.999))
            lang = data.get("lang", "ru")
            await message.answer(t("cooldown", lang, seconds=wait_seconds))
            return None

        self._last_link_at[tg_user.id] = now
        return await handler(event, data)
