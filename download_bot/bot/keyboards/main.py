from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from bot.i18n import t
from bot.services.downloader import MediaInfo, QualityOption


def main_menu(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t("btn_help", lang))]],
        resize_keyboard=True,
    )


def quality_keyboard(job_id: str, info: MediaInfo, lang: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    video_options = [item for item in info.qualities if item.kind == "video"]
    audio_options = [item for item in info.qualities if item.kind == "audio"]

    recommended_key = _recommended_key(video_options)
    for option in video_options:
        if option.key == "ready":
            size = option.label.replace("ready", "").strip()
            label = t("btn_ready", lang)
            if size:
                label = f"{label} {size}"
        else:
            label = option.label
        if option.key == recommended_key:
            label = f"⭐ {label}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"q:{job_id}:{option.key}",
                )
            ]
        )

    if audio_options:
        audio = audio_options[0]
        size = audio.label.replace("audio", "").strip()
        text = t("btn_audio", lang)
        if size:
            text = f"{text} {size}"
        rows.append(
            [InlineKeyboardButton(text=text, callback_data=f"q:{job_id}:audio")]
        )

    rows.append(
        [InlineKeyboardButton(text=t("btn_cancel", lang), callback_data=f"x:{job_id}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def gallery_keyboard(job_id: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_download_post", lang),
                    callback_data=f"g:{job_id}",
                )
            ],
            [InlineKeyboardButton(text=t("btn_cancel", lang), callback_data=f"x:{job_id}")],
        ]
    )


def stats_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Сегодня", callback_data="st:1"),
                InlineKeyboardButton(text="7 дней", callback_data="st:7"),
                InlineKeyboardButton(text="Всё время", callback_data="st:0"),
            ]
        ]
    )


def _recommended_key(options: list[QualityOption]) -> str | None:
    ready = next((item for item in options if item.key == "ready"), None)
    if ready and (ready.filesize is None or ready.filesize <= 49 * 1024 * 1024):
        return ready.key
    fitting = [
        item
        for item in options
        if item.filesize is None or item.filesize <= 49 * 1024 * 1024
    ]
    pool = fitting or options
    if not pool:
        return None
    return pool[0].key
