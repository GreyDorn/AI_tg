import asyncio
import logging
import os
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from bot.handlers import admin, download, start
from bot.middlewares.ratelimit import LinkRateLimitMiddleware
from bot.middlewares.user import UserMiddleware
from bot.services.daily_report import daily_report_loop
from bot.services.downloader import cleanup_old_downloads
from config import BOT_TOKEN, DOWNLOAD_DIR
from db.database import db

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


def _ensure_runtime() -> None:
    deno_bin = Path.home() / ".deno" / "bin"
    if deno_bin.exists():
        os.environ["PATH"] = f"{deno_bin}:{os.environ.get('PATH', '')}"
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if not shutil_which("ffmpeg") or not shutil_which("ffprobe"):
        raise RuntimeError("Для работы бота нужны ffmpeg и ffprobe")


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


async def _cleanup_loop() -> None:
    while True:
        cleanup_old_downloads()
        await asyncio.sleep(600)


async def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN не задан в download_bot/.env")

    _ensure_runtime()
    await db.connect()
    logger.info("База данных готова")

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.update.middleware(UserMiddleware())
    dp.message.middleware(LinkRateLimitMiddleware())

    dp.include_router(start.router)
    dp.include_router(admin.router)
    dp.include_router(download.router)

    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Начать"),
            BotCommand(command="help", description="Как пользоваться"),
            BotCommand(command="cancel", description="Отменить загрузку"),
            BotCommand(command="stats", description="Статистика администратора"),
        ]
    )
    await bot.set_my_description(
        "Скачивайте ролики и посты из YouTube, Instagram, TikTok и других соцсетей. "
        "Пришлите ссылку и получите видео."
    )
    await bot.set_my_short_description("Скачать видео из соцсетей по ссылке")

    asyncio.create_task(_cleanup_loop())
    asyncio.create_task(daily_report_loop(bot))
    me = await bot.get_me()
    logger.info("Бот @%s запущен", me.username)
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
