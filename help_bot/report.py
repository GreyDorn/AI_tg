"""Daily admin report for the help bot."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from aiogram import Bot

from config import HELP_ADMIN_ID, HELP_MAX_BOT_DB, HELP_REPORT_HOUR_UTC
from help_bot import store

logger = logging.getLogger(__name__)


def _server_memory() -> str:
    path = Path("/proc/meminfo")
    if not path.exists():
        return "нет данных"
    values: dict[str, int] = {}
    for line in path.read_text().splitlines():
        key, _, rest = line.partition(":")
        number = rest.strip().split()[0]
        if number.isdigit():
            values[key] = int(number)
    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", 0)
    if total <= 0:
        return "нет данных"
    used_pct = round((total - available) * 100 / total)
    state = "память сервера почти закончилась" if used_pct >= 90 else "память сервера в норме"
    return f"{state}: занято {used_pct}%"


def _ai_limit_lines(usage: dict | None) -> list[str]:
    lines = ["", "<b>Бесплатный лимит нейросети</b>"]
    if not usage:
        lines.append("Пока нет данных: после обновления бот ещё не получал ответ нейросети.")
        return lines

    lines.append(f"Запросов этого бота сегодня: {usage['requests']}.")
    lines.append(f"Токенов этого бота сегодня: {usage['tokens']}.")
    limit_requests = int(usage["limit_requests"] or 0)
    remaining_requests = int(usage["remaining_requests"] or 0)
    if limit_requests:
        used_requests = max(0, limit_requests - remaining_requests)
        lines.append(
            f"Лимит запросов: использовано {used_requests} из {limit_requests}, осталось {remaining_requests}."
        )
        if usage["reset_requests"]:
            lines.append(f"Лимит запросов обновится через {usage['reset_requests']}.")
    limit_tokens = int(usage["limit_tokens"] or 0)
    remaining_tokens = int(usage["remaining_tokens"] or 0)
    if limit_tokens:
        used_tokens = max(0, limit_tokens - remaining_tokens)
        lines.append(
            f"Лимит токенов в текущую минуту: использовано {used_tokens} из {limit_tokens}, осталось {remaining_tokens}."
        )
    lines.append("Токен — это маленький кусочек текста. В лимит входят вопрос и ответ.")
    return lines


def _request_lines(requests: list[dict]) -> list[str]:
    lines = ["", "<b>Запросы пользователей сегодня</b>"]
    if not requests:
        lines.append("Сегодня пользователи ещё не писали вопросы.")
        return lines
    for item in requests:
        name = item.get("full_name") or "без имени"
        username = f" @{item['username']}" if item.get("username") else ""
        text = str(item.get("text") or "")
        if len(text) > 300:
            text = text[:300].rstrip() + "…"
        lines.append(
            f"{escape(str(item.get('created_at') or ''))} "
            f"{escape(str(name))}{escape(username)}: {escape(text)}"
        )
    return lines


def build_report(
    rows: list[dict],
    usage: dict | None = None,
    requests: list[dict] | None = None,
    *,
    title: str = "Отчёт бота помощи вахтовику",
) -> str:
    limit = store.history_limit()
    full_users = [row for row in rows if int(row["memory_full"]) or int(row["stored_messages"]) >= limit]
    today_requests = sum(int(row["requests_today"]) for row in rows)
    total_requests = sum(int(row["requests_total"]) for row in rows)
    lines = [
        f"<b>{escape(title)}</b>",
        "",
        f"Пользователей: {len(rows)}",
        f"Запросов сегодня: {today_requests}",
        f"Запросов всего: {total_requests}",
        f"Память разговора: хранится до {limit} сообщений на человека.",
    ]
    if full_users:
        lines.append(f"Память разговора превышена у {len(full_users)} чел.: старые сообщения удалялись.")
    else:
        lines.append("Память разговора не превышена: старые сообщения ещё не удалялись.")
    lines.extend(_ai_limit_lines(usage))
    lines.extend(_request_lines(requests or []))
    lines.append("")
    if not rows:
        lines.append("Пока никто не писал боту.")
        return "\n".join(lines)

    lines.append("<b>Пользователи</b>")
    for row in rows:
        name = row["full_name"] or "без имени"
        username = f" @{row['username']}" if row["username"] else ""
        city = row["current_city"] or "город не указан"
        home = row["home_city"] or "дом не указан"
        seen = row["last_seen"] or "ещё не отмечено"
        memory = "да" if int(row["memory_full"]) or int(row["stored_messages"]) >= limit else "нет"
        lines.extend([
            "",
            f"{escape(name)}{escape(username)}",
            f"id: {row['user_id']}",
            f"Сейчас: {escape(city)}. Домой: {escape(home)}.",
            f"Запросов сегодня: {row['requests_today']}. Всего: {row['requests_total']}.",
            f"Нажатий кнопок: {row['buttons_total']}.",
            f"В памяти сейчас: {row['stored_messages']} из {limit}. Память превышалась: {memory}.",
            f"Удалено старых сообщений: {row['dropped_messages']}.",
            f"Последний раз писал: {escape(seen)} UTC.",
        ])
    return "\n".join(lines)


def split_report(text: str, limit: int = 3500) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.splitlines():
        candidate = line if not current else current + "\n" + line
        if len(candidate) > limit and current:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


async def _bot_report(title: str, db_path: str | None = None) -> str:
    if db_path and not Path(db_path).exists():
        return f"<b>{escape(title)}</b>\n\nЭтот бот ещё не запускался, статистики пока нет."
    if db_path:
        await store.init_db(db_path)
    rows = await store.report_rows(db_path)
    usage = await store.ai_usage_today(db_path)
    requests = await store.requests_today(db_path)
    return build_report(rows, usage, requests, title=title)


async def send_daily_report(bot: Bot) -> None:
    if not HELP_ADMIN_ID:
        logger.warning("Ежедневный отчёт не отправлен: не задан HELP_ADMIN_ID")
        return
    telegram = await _bot_report("Telegram-бот помощи вахтовику")
    maximum = await _bot_report("MAX-бот помощи вахтовику", HELP_MAX_BOT_DB)
    text = telegram + "\n\n" + maximum + "\n\n" + _server_memory()
    for part in split_report(text):
        await bot.send_message(HELP_ADMIN_ID, part, disable_web_page_preview=True)
    logger.info("Ежедневный отчёт отправлен администратору")


async def report_loop(bot: Bot) -> None:
    while True:
        now = datetime.now(timezone.utc)
        target = now.replace(hour=HELP_REPORT_HOUR_UTC, minute=0, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        await asyncio.sleep((target - now).total_seconds())
        try:
            await send_daily_report(bot)
        except Exception:
            logger.exception("Не удалось отправить ежедневный отчёт")
