import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID: int = int(os.getenv("ADMIN_ID", "0") or "0")
COOKIES_FILE: str = os.getenv("COOKIES_FILE", "").strip()
PROXY_URL: str = os.getenv("PROXY_URL", "").strip()

DATABASE_PATH: Path = BASE_DIR / "bot.db"
DOWNLOAD_DIR: Path = BASE_DIR / "downloads"

# Пользователь может прислать новую ссылку не чаще, чем раз в 5 секунд
LINK_COOLDOWN_SECONDS: int = 5

# YouTube сначала решает JS-проверку. На сервере это часто занимает больше 25 секунд.
YOUTUBE_EXTRACT_TIMEOUT_SECONDS: int = 90

# Сколько живёт выбор качества после проверки ссылки
JOB_TTL_SECONDS: int = 15 * 60

# Лимит Telegram Bot API на отправку файла ботом
TELEGRAM_FILE_LIMIT: int = 49 * 1024 * 1024

# Не качаем слишком длинные ролики и слишком большие файлы
MAX_DURATION_SECONDS: int = 60 * 60
MAX_DOWNLOAD_BYTES: int = 400 * 1024 * 1024

# Сколько загрузок можно выполнять одновременно на всём боте
MAX_CONCURRENT_DOWNLOADS: int = 3

# Сколько элементов карусели отправляем за один раз
MAX_GALLERY_ITEMS: int = 10
