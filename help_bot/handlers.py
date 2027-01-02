"""Dialog logic for the Telegram help bot."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from help_bot import ai, keyboards, store, subscription, texts, voice

logger = logging.getLogger(__name__)
router = Router()
_busy_users: set[int] = set()

_CITY_MAX = 80
Send = Callable[[str, InlineKeyboardMarkup | None], Awaitable[None]]


def _clean_city(text: str) -> str:
    city = " ".join(text.replace("\n", " ").split())
    return city[:_CITY_MAX]


def _sender_from_message(message: Message) -> Send:
    async def send(text: str, markup: InlineKeyboardMarkup | None = None) -> None:
        await message.answer(text, reply_markup=markup, disable_web_page_preview=True)

    return send


def _sender_from_callback(callback: CallbackQuery) -> Send:
    async def send(text: str, markup: InlineKeyboardMarkup | None = None) -> None:
        if callback.message:
            await callback.message.answer(text, reply_markup=markup, disable_web_page_preview=True)

    return send


def _welcome() -> str:
    return texts.WELCOME_AI if ai.is_configured() else texts.WELCOME


async def _show_menu(send: Send, extra: str = "") -> None:
    text = _welcome() if not extra else extra
    await send(text, keyboards.menu_keyboard())


def _begin_answer(user_id: int) -> bool:
    if user_id in _busy_users:
        return False
    _busy_users.add(user_id)
    return True


def _finish_answer(user_id: int) -> None:
    _busy_users.discard(user_id)


async def _reject_if_busy(user_id: int, send: Send) -> bool:
    if user_id not in _busy_users:
        return False
    await send(texts.BUSY, None)
    return True


async def _send_intro_if_needed(send: Send, user_id: int) -> None:
    if await store.was_greeted(user_id):
        return
    await _show_menu(send)
    await store.mark_greeted(user_id)


async def _start_plan(send: Send, profile: store.Profile) -> None:
    profile.waiting = "city_now"
    await store.save(profile)
    await send(texts.ASK_CITY_NOW, keyboards.back_menu_keyboard())


async def _show_urgent(send: Send, profile: store.Profile) -> None:
    await send(texts.section_with_city(texts.URGENT, profile), keyboards.urgent_keyboard(profile.current_city))


async def _show_housing(send: Send, profile: store.Profile) -> None:
    text = texts.section_with_city(texts.HOUSING, profile)
    if not profile.current_city:
        text += "\n\n" + texts.NEED_CITY
    await send(text, keyboards.housing_keyboard(profile.current_city))


async def _show_travel(send: Send, profile: store.Profile) -> None:
    text = texts.TRAVEL
    if profile.has_route:
        text += "\n\n" + texts.city_line(profile)
    else:
        text += "\n\nЧтобы открыть готовый поиск маршрута, укажите оба города в плане."
    await send(text, keyboards.travel_keyboard(profile))


async def _show_lawyer(send: Send) -> None:
    await send(texts.LAWYER, keyboards.lawyer_section_keyboard())


async def _show_prevent(send: Send) -> None:
    await send(texts.PREVENT, keyboards.lawyer_section_keyboard())


async def _show_money(send: Send, profile: store.Profile) -> None:
    await send(texts.section_with_city(texts.MONEY, profile), keyboards.money_keyboard(profile.current_city))


async def _show_plan(send: Send, profile: store.Profile) -> None:
    await send(texts.plan_text(profile), keyboards.plan_keyboard(profile))


async def _finish_plan(send: Send, profile: store.Profile) -> None:
    profile.waiting = ""
    await store.save(profile)
    await _show_plan(send, profile)


def _keyword_action(text: str) -> str | None:
    lowered = text.lower()
    mapping = (
        (("срочн", "негде", "ночев", "улиц"), "urgent"),
        (("жиль", "хостел", "комнат", "койк"), "housing"),
        (("билет", "поезд", "автобус", "уехать", "домой", "дорог"), "travel"),
        (("юрист", "уволь", "зарплат", "договор", "инспекц"), "lawyer"),
        (("денег", "деньги", "пособ", "занятост"), "money"),
        (("план",), "plan"),
        (("меню", "помощ", "старт"), "home"),
    )
    for keys, action in mapping:
        if any(key in lowered for key in keys):
            return action
    return None


async def _handle_waiting(send: Send, profile: store.Profile, text: str) -> bool:
    if not profile.waiting:
        return False

    if profile.waiting == "city_now":
        city = _clean_city(text)
        if len(city) < 2:
            await send("Напишите или скажите название города.", None)
            return True
        profile.current_city = city
        profile.waiting = "city_home"
        await store.save(profile)
        await send(texts.ASK_CITY_HOME, keyboards.back_menu_keyboard())
        return True

    if profile.waiting == "city_home":
        city = _clean_city(text)
        if len(city) < 2:
            await send("Напишите или скажите город, куда нужно вернуться.", None)
            return True
        profile.home_city = city
        profile.waiting = "budget"
        await store.save(profile)
        await send(texts.ASK_BUDGET, keyboards.budget_keyboard())
        return True

    await send("Выберите ответ кнопкой ниже или нажмите «В меню».", keyboards.back_menu_keyboard())
    return True


async def _handle_menu(send: Send, profile: store.Profile, action: str) -> None:
    profile.waiting = ""
    await store.save(profile)
    if action == "home":
        await _show_menu(send)
    elif action == "check":
        await send(texts.HOW_TO_CHECK, keyboards.back_menu_keyboard())
    elif action == "signs":
        await send(texts.RISK_SIGNS, keyboards.back_menu_keyboard())
    elif action == "travel":
        await send(texts.TRAVEL_HELP, keyboards.back_menu_keyboard())
    elif action == "legal":
        await send(texts.LEGAL_HELP, keyboards.back_menu_keyboard())
    else:
        await _show_menu(send, texts.UNKNOWN)


async def _handle_choice(send: Send, profile: store.Profile, payload: str) -> None:
    kind, _, value = payload.partition(":")
    if kind == "budget" and value in texts.BUDGET_LABELS:
        profile.budget = value
        profile.waiting = "shelter"
        await store.save(profile)
        await send(texts.ASK_SHELTER, keyboards.shelter_keyboard())
        return
    if kind == "shelter" and value in ("yes", "no"):
        profile.shelter = value
        profile.waiting = "lawyer"
        await store.save(profile)
        await send(texts.ASK_LAWYER, keyboards.lawyer_keyboard())
        return
    if kind == "lawyer" and value in ("yes", "no", "unsure"):
        profile.lawyer = value
        await _finish_plan(send, profile)
        return
    await _show_menu(send, texts.UNKNOWN)


async def _ask_subscribe(send: Send, *, check_failed: bool = False) -> None:
    text = texts.SUBSCRIBE_CHECK_FAILED if check_failed else texts.SUBSCRIBE
    await send(text, keyboards.subscribe_keyboard())


async def _allow_dialog(bot: Bot, user_id: int, send: Send) -> bool:
    status = await subscription.is_subscribed(bot, user_id)
    if status is True:
        return True
    await _ask_subscribe(send, check_failed=status is None)
    return False


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: Message, bot: Bot) -> None:
    if message.from_user is None:
        return
    send = _sender_from_message(message)
    await store.touch_user(message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    profile = await store.get_or_create(message.from_user.id)
    profile.waiting = ""
    await store.save(profile)
    if not await _allow_dialog(bot, message.from_user.id, send):
        return
    if await _reject_if_busy(message.from_user.id, send):
        return
    if not _begin_answer(message.from_user.id):
        await send(texts.BUSY, None)
        return
    try:
        await _show_menu(send)
        await store.mark_greeted(message.from_user.id)
    finally:
        _finish_answer(message.from_user.id)


@router.callback_query(F.data == "sub:check")
async def on_subscribe_check(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    if callback.from_user is None:
        return
    send = _sender_from_callback(callback)
    await store.touch_user(callback.from_user.id, callback.from_user.username or "", callback.from_user.full_name or "")
    await store.add_button(callback.from_user.id)
    if not await _allow_dialog(bot, callback.from_user.id, send):
        return
    if await _reject_if_busy(callback.from_user.id, send):
        return
    if not _begin_answer(callback.from_user.id):
        await send(texts.BUSY, None)
        return
    try:
        await _show_menu(send)
        await store.mark_greeted(callback.from_user.id)
    finally:
        _finish_answer(callback.from_user.id)


@router.callback_query(F.data.startswith("menu:"))
async def on_menu(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    if callback.from_user is None or not callback.data:
        return
    send = _sender_from_callback(callback)
    if not await _allow_dialog(bot, callback.from_user.id, send):
        return
    if await _reject_if_busy(callback.from_user.id, send):
        return
    if not _begin_answer(callback.from_user.id):
        await send(texts.BUSY, None)
        return
    try:
        await store.touch_user(callback.from_user.id, callback.from_user.username or "", callback.from_user.full_name or "")
        await store.add_button(callback.from_user.id)
        profile = await store.get_or_create(callback.from_user.id)
        await _handle_menu(send, profile, callback.data.split(":", 1)[1])
    finally:
        _finish_answer(callback.from_user.id)


@router.callback_query(F.data)
async def on_choice(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    if callback.from_user is None or not callback.data:
        return
    send = _sender_from_callback(callback)
    if not await _allow_dialog(bot, callback.from_user.id, send):
        return
    if await _reject_if_busy(callback.from_user.id, send):
        return
    await store.touch_user(callback.from_user.id, callback.from_user.username or "", callback.from_user.full_name or "")
    await store.add_button(callback.from_user.id)
    await _show_menu(send, texts.UNKNOWN)


async def _handle_user_text(message: Message, text: str) -> None:
    if message.from_user is None:
        return
    send = _sender_from_message(message)
    profile = await store.get_or_create(message.from_user.id)
    command = text.split()[0].lower() if text else ""
    if command in ("/menu", "меню", "/plan", "план"):
        profile.waiting = ""
        await store.save(profile)
        await _show_menu(send)
        return

    if ai.is_configured():
        await _answer_with_ai(message, profile, text)
        return

    await send(texts.HOW_TO_CHECK, keyboards.menu_keyboard())


async def _answer_with_ai(message: Message, profile: store.Profile, text: str) -> None:
    send = _sender_from_message(message)
    notice = await message.answer(texts.AI_THINKING)
    history = await store.recent_chat(profile.user_id)
    try:
        answer = await ai.reply(profile, history, text)
    except Exception:
        logger.exception("Нейросеть не ответила")
        await _delete_notice(notice)
        await send(texts.AI_FAILED, keyboards.menu_keyboard())
        return

    await store.add_chat(profile.user_id, "user", text)
    await store.add_chat(profile.user_id, "assistant", answer)
    await _delete_notice(notice)
    await send(escape(answer), None)


async def _delete_notice(notice: Message) -> None:
    try:
        await notice.delete()
    except Exception:
        logger.debug("Не удалось удалить служебное сообщение", exc_info=True)


@router.message(F.text)
async def on_text(message: Message, bot: Bot) -> None:
    if message.from_user is None or not message.text:
        return
    send = _sender_from_message(message)
    if not await _allow_dialog(bot, message.from_user.id, send):
        return
    if await _reject_if_busy(message.from_user.id, send):
        return
    if not _begin_answer(message.from_user.id):
        await send(texts.BUSY, None)
        return
    try:
        await store.touch_user(message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
        await store.add_request(message.from_user.id)
        await store.add_user_text(message.from_user.id, message.text.strip())
        await _send_intro_if_needed(send, message.from_user.id)
        await _handle_user_text(message, message.text.strip())
    finally:
        _finish_answer(message.from_user.id)


@router.message(F.voice | F.audio)
async def on_voice(message: Message, bot: Bot) -> None:
    if message.from_user is None:
        return
    send = _sender_from_message(message)
    if not await _allow_dialog(bot, message.from_user.id, send):
        return
    if await _reject_if_busy(message.from_user.id, send):
        return
    if not _begin_answer(message.from_user.id):
        await send(texts.BUSY, None)
        return
    try:
        await _handle_voice(message, bot, send)
    finally:
        _finish_answer(message.from_user.id)


async def _handle_voice(message: Message, bot: Bot, send: Send) -> None:
    if message.from_user is None:
        return
    await store.touch_user(message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    await store.add_request(message.from_user.id)
    await _send_intro_if_needed(send, message.from_user.id)

    media = message.voice or message.audio
    if media is None:
        return
    if voice.voice_too_long(media.duration):
        await send(texts.VOICE_TOO_LONG, keyboards.menu_keyboard())
        return

    await send(texts.VOICE_LISTENING, None)
    try:
        file = await bot.get_file(media.file_id)
        if not file.file_path:
            raise RuntimeError("empty file path")
        buffer = await bot.download_file(file.file_path)
        audio = buffer.read() if buffer is not None else b""
        text = await voice.transcribe_ogg(audio)
    except Exception:
        logger.exception("Не удалось распознать голосовое")
        await send(texts.VOICE_FAILED, keyboards.menu_keyboard())
        return

    if not text:
        await send(texts.VOICE_EMPTY, keyboards.menu_keyboard())
        return

    await store.add_user_text(message.from_user.id, text)
    await send(f"Я услышал: {text}", None)
    await _handle_user_text(message, text)
