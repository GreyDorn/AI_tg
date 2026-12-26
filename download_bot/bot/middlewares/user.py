from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User

from bot.i18n import resolve_lang
from db.database import db


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: User | None = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        full_name = " ".join(
            part for part in [tg_user.first_name, tg_user.last_name] if part
        ) or (tg_user.username or str(tg_user.id))
        await db.touch_user(
            user_id=tg_user.id,
            username=tg_user.username,
            full_name=full_name,
            language_code=tg_user.language_code,
        )
        await db.add_event(tg_user.id, "visit")
        data["lang"] = resolve_lang(tg_user.language_code)
        return await handler(event, data)
