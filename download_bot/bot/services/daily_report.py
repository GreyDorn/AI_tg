from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot

from bot.handlers.admin import _fmt_bytes
from bot.services.admin import get_admin_id
from bot.services.server_load import collect_server_load
from db.database import db

logger = logging.getLogger(__name__)

REPORT_TZ = ZoneInfo("Europe/Moscow")
REPORT_HOUR = 9

ERROR_LABELS = {
    "bad_url": "неверная ссылка",
    "too_large": "файл больше 50 МБ",
    "too_long": "ролик слишком длинный",
    "live": "прямой эфир",
    "playlist": "плейлист",
    "private": "закрытый пост",
    "youtube_blocked": "YouTube не отдал ролик",
    "unsupported": "ссылка не открылась",
    "cancelled": "отменено",
    "failed": "скачать не получилось",
    "no_audio": "нет звука",
}


def _error_label(code: str) -> str:
    return ERROR_LABELS.get(code, code or "скачать не получилось")


def _cores(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "ядро"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return "ядра"
    return "ядер"


async def build_daily_report() -> str:
    stats = await db.get_stats(days=1)
    failed = await db.get_failed_links(days=1, limit=20)
    load = collect_server_load()
    now = datetime.now(REPORT_TZ)
    success_rate = 0
    attempts = stats.downloads_ok + stats.downloads_fail
    if attempts:
        success_rate = round(stats.downloads_ok * 100 / attempts)

    lines = [
        "📊 <b>Отчёт за сутки</b>",
        f"{now.strftime('%d.%m.%Y %H:%M')} МСК",
        "",
        "<b>Пользователи</b>",
        f"• Всего: <b>{stats.total_users}</b>",
        f"• Новые за сутки: <b>{stats.new_users}</b>",
        f"• Заходили за сутки: <b>{stats.active_users}</b>",
        "",
        "<b>Ссылки и видео</b>",
        f"• Вставлено ссылок: <b>{stats.links}</b>",
        f"• Превращено в видео: <b>{stats.downloads_ok}</b>",
        f"• Не получилось: <b>{stats.downloads_fail}</b>",
        f"• Успех: <b>{success_rate}%</b>",
        f"• Объём отправленных файлов: <b>{_fmt_bytes(stats.bytes_sent)}</b>",
    ]
    if stats.platforms:
        lines += ["", "<b>Площадки</b>"]
        lines += [f"• {html.escape(name)}: <b>{count}</b>" for name, count in stats.platforms]

    lines += ["", "<b>Ссылки, которые не стали видео</b>"]
    if not failed:
        lines.append("• Таких ссылок за сутки нет.")
    else:
        for url, platform, error in failed:
            place = html.escape(platform) if platform else "ссылка"
            reason = html.escape(_error_label(error))
            if url:
                lines.append(f"• {html.escape(url)}\n  {place}: {reason}")
            else:
                lines.append(f"• {place}: {reason}")

    mem_pct = 0
    if load["mem_total"]:
        mem_pct = round(int(load["mem_used"]) * 100 / int(load["mem_total"]))
    disk_pct = 0
    if load["disk_total"]:
        disk_pct = round(int(load["disk_used"]) * 100 / int(load["disk_total"]))

    lines += [
        "",
        "<b>Нагрузка на сервер</b>",
        f"• Процессор: <b>{load['load1']:.2f}</b> / {load['cpu_count']} {_cores(int(load['cpu_count']))}"
        f" (5 мин: {load['load5']:.2f}, 15 мин: {load['load15']:.2f})",
        f"• Память: <b>{_fmt_bytes(int(load['mem_used']))}</b> из {_fmt_bytes(int(load['mem_total']))} ({mem_pct}%)",
        f"• Диск: <b>{_fmt_bytes(int(load['disk_used']))}</b> из {_fmt_bytes(int(load['disk_total']))} ({disk_pct}%)",
        f"• Бот занимает: <b>{_fmt_bytes(int(load['bot_rss']))}</b>",
        f"• База: <b>{_fmt_bytes(int(load['db_size']))}</b>",
        f"• Временные файлы: <b>{_fmt_bytes(int(load['downloads_size']))}</b>",
    ]
    text = "\n".join(lines)
    return text[:4000]


async def send_daily_report(bot: Bot, *, force: bool = False) -> bool:
    admin_id = await get_admin_id()
    if not admin_id:
        logger.info("Daily report skipped: admin is not set")
        return False

    today = datetime.now(REPORT_TZ).date().isoformat()
    last = await db.get_setting("last_daily_report")
    if not force and last == today:
        return False

    text = await build_daily_report()
    await bot.send_message(admin_id, text)
    await db.set_setting("last_daily_report", today)
    logger.info("Daily report sent to admin %s", admin_id)
    return True


async def daily_report_loop(bot: Bot) -> None:
    while True:
        try:
            now = datetime.now(REPORT_TZ)
            last = await db.get_setting("last_daily_report")
            today = now.date().isoformat()
            due = now.hour >= REPORT_HOUR
            # Первый отчёт уходит сразу, дальше — каждый день после 09:00 МСК.
            if last != today and (last is None or due):
                await send_daily_report(bot)
        except Exception:
            logger.exception("Daily report failed")
        await asyncio.sleep(60)


def next_report_at(now: datetime | None = None) -> datetime:
    current = now or datetime.now(REPORT_TZ)
    target = current.replace(hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
    if current >= target:
        target += timedelta(days=1)
    return target
