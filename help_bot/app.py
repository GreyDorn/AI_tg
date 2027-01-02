"""Telegram bot that helps shift workers with travel, employers, and work questions."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import HELP_ADMIN_ID, HELP_BOT_TOKEN
from help_bot import ai, report, store, subscription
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
    try:
        await bot.set_my_name("Помощь вахтовику")
        await bot.set_my_short_description("Дорога, работодатель и вопросы по работе.")
        await bot.set_my_description(
            "Бот помогает вахтовику проверить работодателя, добраться до работы и домой "
            "и разобраться в вопросах по работе."
        )
    except Exception:
        logger.exception("Не удалось обновить имя бота")
    await subscription.ensure_bot_can_check(bot)
    if ai.is_configured():
        logger.info("Нейросеть подключена: %s", ai.provider_name())
    else:
        logger.warning("Нейросеть не подключена: в .env нет ключа Grok или запасного ключа")

    dp = Dispatcher()
    dp.include_router(router)
    if HELP_ADMIN_ID:
        asyncio.create_task(report.report_loop(bot))
        logger.info("Ежедневный отчёт администратору включён")
    else:
        logger.warning("Ежедневный отчёт выключен: не задан HELP_ADMIN_ID")
    logger.info("Бот помощи вахтовику запущен")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
