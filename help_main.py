"""Запуск: venv/bin/python help_main.py"""

import asyncio

from help_bot.app import main

if __name__ == "__main__":
    asyncio.run(main())
