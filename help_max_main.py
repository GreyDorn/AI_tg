"""Запуск MAX-бота: venv/bin/python help_max_main.py"""

import asyncio
import os

# Отдельная база, чтобы люди из MAX не смешались с Telegram.
# Ставим до чтения .env: иначе MAX возьмёт базу Telegram-бота.
os.environ["HELP_BOT_DB"] = os.environ.get("HELP_MAX_BOT_DB", "help_bot_max.db")

from help_bot.max_app import main

if __name__ == "__main__":
    asyncio.run(main())
