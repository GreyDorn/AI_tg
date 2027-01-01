from typing import Any


TEXTS: dict[str, dict[str, str]] = {
    "ru": {
        "start": (
            "Привет, <b>{name}</b>!\n\n"
            "Пришлите ссылку на ролик или пост — я скачаю его и пришлю сюда.\n\n"
            "<b>Как пользоваться</b>\n"
            "1. Скопируйте ссылку из YouTube, Instagram, TikTok или другой соцсети\n"
            "2. Вставьте её в этот чат\n"
            "3. Дождитесь видео\n\n"
            "Новую ссылку можно присылать раз в 5 секунд.\n"
            "Если предыдущее видео ещё скачивается, следующая ссылка подождёт очередь и тоже будет обработана.\n"
            "Скачивайте только тот контент, на который у вас есть право."
        ),
        "help": (
            "<b>Поддерживаются</b>\n"
            "YouTube, Instagram, TikTok, X/Twitter, VK, Reddit, Facebook и многие другие сайты.\n\n"
            "<b>Команды</b>\n"
            "/start — начало\n"
            "/help — эта справка\n"
            "/cancel — отменить текущую загрузку\n\n"
            "Бот сам выбирает качество, которое помещается в 50 МБ.\n"
            "Новую ссылку можно присылать раз в 5 секунд, даже если предыдущее видео ещё не пришло."
        ),
        "btn_help": "Как пользоваться",
        "btn_cancel": "Отмена",
        "btn_audio": "Только звук",
        "btn_ready": "Готовое видео · быстро",
        "btn_download_post": "Скачать пост",
        "need_link": "Пришлите ссылку на ролик или пост. Например: https://www.tiktok.com/...",
        "cooldown": "Следующую ссылку можно прислать {timer}.",
        "cooldown_done": "Можно прислать следующую ссылку.",
        "too_often": (
            "Вы очень часто отправляете ссылки. Разрешается отправлять не более 1 ссылки каждые 5 секунд.\n"
            "Попробуйте отправить ссылку еще раз через {seconds} сек."
        ),
        "busy": "Сначала дождитесь, пока закончится текущая ссылка, или нажмите /cancel.",
        "looking": "Проверяю ссылку…",
        "choose_quality": (
            "<b>{title}</b>\n"
            "{meta}"
            "Выберите качество перед получением ролика:"
        ),
        "meta_line": "{platform} · {duration}\n\n",
        "gallery_ready": (
            "<b>{title}</b>\n"
            "{platform} · файлов: {count}\n\n"
            "Нажмите кнопку, чтобы получить пост."
        ),
        "downloading": "Скачиваю: <b>{quality}</b>\n{bar} {percent}%",
        "converting": "Готовлю видео для Telegram…",
        "sending": "Отправляю файл…",
        "done": "Готово.",
        "cancelled": "Загрузка отменена.",
        "expired": "Выбор качества устарел. Пришлите ссылку ещё раз.",
        "too_large": (
            "Даже самое низкое качество этого ролика больше 50 МБ.\n"
            "Telegram такой файл не принимает."
        ),
        "fallback_quality": (
            "Качество <b>{quality}</b> получилось больше 50 МБ.\n"
            "Отправляю вариант, который помещается в лимит: <b>{fallback}</b>."
        ),
        "too_long": "Ролик длиннее 60 минут. Такие файлы бот не скачивает.",
        "live": "Прямые эфиры скачать нельзя. Пришлите ссылку на готовый ролик.",
        "playlist": "Это плейлист. Пришлите ссылку на один ролик.",
        "private": "Этот пост закрытый или требует входа. Скачать его не получится.",
        "youtube_blocked": (
            "Не получилось скачать этот ролик с YouTube.\n"
            "Проверьте, что видео открытое, и пришлите ссылку ещё раз."
        ),
        "unsupported": "Не получилось открыть эту ссылку. Проверьте, что пост открытый и ссылка полная.",
        "failed": "Не получилось скачать. Попробуйте другую ссылку или качество пониже.",
        "no_audio": "В этом ролике нет звуковой дорожки. Выберите качество видео.",
        "bad_url": "Нужна обычная ссылка, которая начинается с http:// или https://.",
        "stats_denied": "Эта команда только для администратора.",
        "admin_claimed": "Вы назначены администратором этого бота. Статистика: /stats",
    },
    "en": {
        "start": (
            "Hi, <b>{name}</b>!\n\n"
            "Send a link to a video or post — I will download it and send it here.\n\n"
            "<b>How to use</b>\n"
            "1. Copy a link from YouTube, Instagram, TikTok or another social network\n"
            "2. Paste it into this chat\n"
            "3. Wait for the video\n\n"
            "You can send a new link once every 5 seconds.\n"
            "If the previous video is still downloading, the next link will wait in line and still be processed.\n"
            "Download only content you have the right to save."
        ),
        "help": (
            "<b>Supported</b>\n"
            "YouTube, Instagram, TikTok, X/Twitter, VK, Reddit, Facebook and many other sites.\n\n"
            "<b>Commands</b>\n"
            "/start — start\n"
            "/help — this help\n"
            "/cancel — cancel the current download\n\n"
            "The bot chooses a quality that fits into 50 MB.\n"
            "You can send a new link once every 5 seconds, even if the previous video has not arrived yet."
        ),
        "btn_help": "How to use",
        "btn_cancel": "Cancel",
        "btn_audio": "Audio only",
        "btn_ready": "Ready video · fast",
        "btn_download_post": "Download post",
        "need_link": "Send a link to a video or post. Example: https://www.tiktok.com/...",
        "cooldown": "You can send the next link {timer}.",
        "cooldown_done": "You can send the next link.",
        "too_often": (
            "You are sending links too often. You can send no more than 1 link every 5 seconds.\n"
            "Please send the link again in {seconds} sec."
        ),
        "busy": "Wait until the current link is finished or tap /cancel.",
        "looking": "Checking the link…",
        "choose_quality": (
            "<b>{title}</b>\n"
            "{meta}"
            "Choose quality before receiving the video:"
        ),
        "meta_line": "{platform} · {duration}\n\n",
        "gallery_ready": (
            "<b>{title}</b>\n"
            "{platform} · files: {count}\n\n"
            "Tap the button to receive the post."
        ),
        "downloading": "Downloading: <b>{quality}</b>\n{bar} {percent}%",
        "converting": "Preparing the video for Telegram…",
        "sending": "Sending the file…",
        "done": "Done.",
        "cancelled": "Download cancelled.",
        "expired": "This quality choice has expired. Send the link again.",
        "too_large": (
            "Even the lowest quality of this video is larger than 50 MB.\n"
            "Telegram cannot accept that file."
        ),
        "fallback_quality": (
            "Quality <b>{quality}</b> turned out to be larger than 50 MB.\n"
            "Sending a version that fits the limit: <b>{fallback}</b>."
        ),
        "too_long": "The video is longer than 60 minutes. The bot does not download such files.",
        "live": "Live streams cannot be downloaded. Send a link to a finished video.",
        "playlist": "This is a playlist. Send a link to a single video.",
        "private": "This post is private or requires login. It cannot be downloaded.",
        "youtube_blocked": (
            "Could not download this YouTube video.\n"
            "Make sure the video is public and send the link again."
        ),
        "unsupported": "Could not open this link. Make sure the post is public and the link is complete.",
        "failed": "Download failed. Try another link or a lower quality.",
        "no_audio": "This video has no audio track. Choose a video quality.",
        "bad_url": "Need a regular link that starts with http:// or https://.",
        "stats_denied": "This command is for the administrator only.",
        "admin_claimed": "You are now the administrator of this bot. Stats: /stats",
    },
}


def resolve_lang(language_code: str | None) -> str:
    if language_code and language_code.lower().startswith("ru"):
        return "ru"
    if language_code:
        return "en"
    return "ru"


def t(key: str, lang: str, **kwargs: Any) -> str:
    pack = TEXTS.get(lang) or TEXTS["ru"]
    template = pack.get(key) or TEXTS["ru"][key]
    return template.format(**kwargs)


def wait_seconds(seconds_left: float) -> int:
    return max(1, int(seconds_left + 0.999))


def cooldown_text(lang: str, seconds_left: float) -> str:
    import time

    wait = wait_seconds(seconds_left)
    unix = int(time.time()) + wait
    fallback = f"{wait} сек" if lang == "ru" else f"{wait} sec"
    timer = f'<tg-time unix="{unix}" format="r">{fallback}</tg-time>'
    return t("cooldown", lang, timer=timer)


def too_often_text(lang: str, seconds_left: float) -> str:
    return t("too_often", lang, seconds=wait_seconds(seconds_left))
