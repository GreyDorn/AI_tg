from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.i18n import t
from bot.keyboards.main import stats_keyboard
from bot.services.admin import is_admin
from db.database import Stats, db

router = Router()


def _fmt_bytes(num: int) -> str:
    if num < 1024:
        return f"{num} Б"
    if num < 1024 * 1024:
        return f"{num / 1024:.1f} КБ"
    if num < 1024 * 1024 * 1024:
        return f"{num / (1024 * 1024):.1f} МБ"
    return f"{num / (1024 * 1024 * 1024):.2f} ГБ"


def _period_title(days: int) -> str:
    if days == 1:
        return "сегодня"
    if days == 7:
        return "7 дней"
    return "всё время"


def format_stats(stats: Stats, days: int) -> str:
    lines = [
        f"📊 <b>Статистика бота</b> · {_period_title(days)}",
        "",
        "<b>Посещаемость</b>",
        f"• Всего пользователей: <b>{stats.total_users}</b>",
        f"• Новые: <b>{stats.new_users}</b>",
        f"• Активные: <b>{stats.active_users}</b>",
        f"• Визиты: <b>{stats.visits}</b>",
        "",
        "<b>Скачивания</b>",
        f"• Ссылок: <b>{stats.links}</b>",
        f"• Успешно: <b>{stats.downloads_ok}</b>",
        f"• Ошибки: <b>{stats.downloads_fail}</b>",
        f"• Отправлено: <b>{_fmt_bytes(stats.bytes_sent)}</b>",
    ]
    if stats.platforms:
        lines += ["", "<b>Площадки</b>"]
        lines += [f"• {name}: <b>{count}</b>" for name, count in stats.platforms]
    if stats.qualities:
        lines += ["", "<b>Качество</b>"]
        lines += [f"• {name}: <b>{count}</b>" for name, count in stats.qualities]
    if stats.top_users:
        lines += ["", "<b>Кто скачивает чаще</b>"]
        lines += [
            f"• {name} (<code>{user_id}</code>): <b>{count}</b>"
            for user_id, name, count in stats.top_users
        ]
    return "\n".join(lines)


@router.message(Command("stats"))
async def cmd_stats(message: Message, lang: str = "ru") -> None:
    if not message.from_user or not await is_admin(message.from_user.id):
        await message.answer(t("stats_denied", lang))
        return
    stats = await db.get_stats(days=1)
    await message.answer(format_stats(stats, 1), reply_markup=stats_keyboard())


@router.callback_query(F.data.startswith("st:"))
async def cb_stats(callback: CallbackQuery, lang: str = "ru") -> None:
    if not callback.from_user or not await is_admin(callback.from_user.id):
        await callback.answer(t("stats_denied", lang), show_alert=True)
        return
    days = int((callback.data or "st:1").split(":")[1])
    stats = await db.get_stats(days=None if days == 0 else days)
    if callback.message:
        await callback.message.edit_text(
            format_stats(stats, days),
            reply_markup=stats_keyboard(),
        )
    await callback.answer()
