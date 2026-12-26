"""Telegram help bot «Домой»."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import HELP_BOT_TOKEN
from help_bot import store, subscription
from help_bot.handlers import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


async def main() -> None:
    if not HELP_BOT_TOKEN:
        raise ValueError("HELP_BOT_TOKEN не задан в .env файле!")

    await store.init_db()
    bot = Bot(token=HELP_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    me = await bot.get_me()
    logger.info("Бот Telegram: %s (@%s)", me.full_name, me.username)
    await subscription.ensure_bot_can_check(bot)

    dp = Dispatcher()
    dp.include_router(router)
    logger.info("Бот «Домой» запущен")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
