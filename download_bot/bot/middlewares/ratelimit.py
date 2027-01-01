from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from bot.i18n import cooldown_text
from bot.services.cooldown import cooldown
from bot.services.jobs import jobs
from bot.services.urls import extract_url


class LinkRateLimitMiddleware(BaseMiddleware):
    """Новую ссылку можно прислать не чаще одного раза в 5 секунд."""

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

        left = cooldown.remaining(tg_user.id)
        if left > 0:
            lang = data.get("lang", "ru")
            await message.answer(cooldown_text(lang, left))
            return None

        return await handler(event, data)
