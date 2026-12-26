from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from bot.i18n import t
from bot.keyboards.main import main_menu
from bot.services.admin import claim_admin_if_needed
from db.database import db

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, lang: str = "ru") -> None:
    name = message.from_user.first_name if message.from_user else "друг"
    await message.answer(
        t("start", lang, name=name),
        reply_markup=main_menu(lang),
    )
    if message.from_user:
        await db.add_event(message.from_user.id, "start")
        if await claim_admin_if_needed(message.from_user.id):
            await message.answer(t("admin_claimed", lang))


@router.message(Command("help"))
@router.message(F.text.in_({"Как пользоваться", "How to use"}))
async def cmd_help(message: Message, lang: str = "ru") -> None:
    await message.answer(t("help", lang), reply_markup=main_menu(lang))
