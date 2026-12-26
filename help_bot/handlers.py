"""Dialog logic for the MAX help bot."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from help_bot import api, keyboards, store, subscription, texts

logger = logging.getLogger(__name__)

_CITY_MAX = 80


@dataclass
class Sender:
    user_id: int
    name: str


def _sender_from_dict(data: dict) -> Sender | None:
    user_id = data.get("user_id")
    if user_id is None:
        return None
    name = (data.get("name") or data.get("first_name") or "друг").strip()
    return Sender(int(user_id), name)


def _extract_message(update: dict) -> tuple[Sender | None, str]:
    if update.get("update_type") != "message_created":
        return None, ""
    message = update.get("message") or {}
    sender = message.get("sender") or {}
    if sender.get("is_bot"):
        return None, ""
    person = _sender_from_dict(sender)
    if person is None:
        return None, ""
    body = message.get("body") or {}
    text = (body.get("text") or "").strip()
    return person, text


def _extract_callback(update: dict) -> tuple[str | None, str | None, Sender | None]:
    if update.get("update_type") != "message_callback":
        return None, None, None
    callback = update.get("callback") or {}
    message = update.get("message") or {}
    sender = callback.get("user") or message.get("sender") or {}
    return (
        callback.get("callback_id"),
        callback.get("payload"),
        _sender_from_dict(sender),
    )


def _extract_bot_started(update: dict) -> Sender | None:
    if update.get("update_type") != "bot_started":
        return None
    return _sender_from_dict(update.get("user") or {})


def _clean_city(text: str) -> str:
    city = " ".join(text.replace("\n", " ").split())
    return city[:_CITY_MAX]


async def _reply(user_id: int, text: str, attachments: list[dict] | None = None) -> None:
    await api.send_message(user_id, text, attachments)


async def _show_menu(user_id: int, extra: str = "") -> None:
    text = texts.WELCOME if not extra else extra
    await _reply(user_id, text, keyboards.menu_keyboard())


async def _start_plan(profile: store.Profile) -> None:
    profile.waiting = "city_now"
    await store.save(profile)
    await _reply(profile.user_id, texts.ASK_CITY_NOW, keyboards.back_menu_keyboard())


async def _show_urgent(profile: store.Profile) -> None:
    text = texts.section_with_city(texts.URGENT, profile)
    await _reply(profile.user_id, text, keyboards.urgent_keyboard(profile.current_city))


async def _show_housing(profile: store.Profile) -> None:
    text = texts.section_with_city(texts.HOUSING, profile)
    if not profile.current_city:
        text += "\n\n" + texts.NEED_CITY
    await _reply(profile.user_id, text, keyboards.housing_keyboard(profile.current_city))


async def _show_travel(profile: store.Profile) -> None:
    text = texts.TRAVEL
    if profile.has_route:
        text += "\n\n" + texts.city_line(profile)
    else:
        text += "\n\nЧтобы открыть готовый поиск маршрута, укажите оба города в плане."
    await _reply(profile.user_id, text, keyboards.travel_keyboard(profile))


async def _show_lawyer(profile: store.Profile) -> None:
    await _reply(profile.user_id, texts.LAWYER, keyboards.lawyer_section_keyboard())


async def _show_prevent(profile: store.Profile) -> None:
    await _reply(profile.user_id, texts.PREVENT, keyboards.lawyer_section_keyboard())


async def _show_money(profile: store.Profile) -> None:
    text = texts.section_with_city(texts.MONEY, profile)
    await _reply(profile.user_id, text, keyboards.money_keyboard(profile.current_city))


async def _show_plan(profile: store.Profile) -> None:
    await _reply(profile.user_id, texts.plan_text(profile), keyboards.plan_keyboard(profile))


async def _finish_plan(profile: store.Profile) -> None:
    profile.waiting = ""
    await store.save(profile)
    await _show_plan(profile)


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


async def _handle_waiting(profile: store.Profile, text: str) -> bool:
    if not profile.waiting:
        return False

    if profile.waiting == "city_now":
        city = _clean_city(text)
        if len(city) < 2:
            await _reply(profile.user_id, "Напишите название города текстом.")
            return True
        profile.current_city = city
        profile.waiting = "city_home"
        await store.save(profile)
        await _reply(profile.user_id, texts.ASK_CITY_HOME, keyboards.back_menu_keyboard())
        return True

    if profile.waiting == "city_home":
        city = _clean_city(text)
        if len(city) < 2:
            await _reply(profile.user_id, "Напишите город, куда нужно вернуться.")
            return True
        profile.home_city = city
        profile.waiting = "budget"
        await store.save(profile)
        await _reply(profile.user_id, texts.ASK_BUDGET, keyboards.budget_keyboard())
        return True

    await _reply(
        profile.user_id,
        "Выберите ответ кнопкой ниже или нажмите «В меню».",
        keyboards.back_menu_keyboard(),
    )
    return True


async def _handle_menu(profile: store.Profile, action: str) -> None:
    profile.waiting = ""
    await store.save(profile)
    if action == "home":
        await _show_menu(profile.user_id)
    elif action == "plan":
        await _start_plan(profile)
    elif action == "urgent":
        await _show_urgent(profile)
    elif action == "housing":
        await _show_housing(profile)
    elif action == "travel":
        await _show_travel(profile)
    elif action == "lawyer":
        await _show_lawyer(profile)
    elif action == "prevent":
        await _show_prevent(profile)
    elif action == "money":
        await _show_money(profile)
    elif action == "myplan":
        await _show_plan(profile)
    else:
        await _show_menu(profile.user_id, texts.UNKNOWN)


async def _handle_choice(profile: store.Profile, payload: str) -> None:
    kind, _, value = payload.partition(":")
    if kind == "budget" and value in texts.BUDGET_LABELS:
        profile.budget = value
        profile.waiting = "shelter"
        await store.save(profile)
        await _reply(profile.user_id, texts.ASK_SHELTER, keyboards.shelter_keyboard())
        return
    if kind == "shelter" and value in ("yes", "no"):
        profile.shelter = value
        profile.waiting = "lawyer"
        await store.save(profile)
        await _reply(profile.user_id, texts.ASK_LAWYER, keyboards.lawyer_keyboard())
        return
    if kind == "lawyer" and value in ("yes", "no", "unsure"):
        profile.lawyer = value
        await _finish_plan(profile)
        return
    await _show_menu(profile.user_id, texts.UNKNOWN)


async def _ask_subscribe(user_id: int, *, check_failed: bool = False) -> None:
    text = texts.SUBSCRIBE_CHECK_FAILED if check_failed else texts.SUBSCRIBE
    await _reply(user_id, text, keyboards.subscribe_keyboard())


async def _allow_dialog(user_id: int) -> bool:
    status = await subscription.is_subscribed(user_id)
    if status is True:
        return True
    await _ask_subscribe(user_id, check_failed=status is None)
    return False


def _extract_bot_added(update: dict) -> dict | None:
    if update.get("update_type") != "bot_added":
        return None
    chat = update.get("chat")
    return chat if isinstance(chat, dict) else update


async def process_update(update: dict) -> None:
    added = _extract_bot_added(update)
    if added is not None:
        chat_id = added.get("chat_id") or update.get("chat_id")
        if chat_id is None:
            return
        chat = added if subscription.channel_matches(added) else await api.get_chat(int(chat_id))
        if chat and subscription.channel_matches(chat):
            subscription.remember_chat_id(int(chat_id))
            logger.info("Бот добавлен в канал подписки, chat_id=%s", chat_id)
        return

    started = _extract_bot_started(update)
    if started is not None:
        await store.get_or_create(started.user_id)
        if await _allow_dialog(started.user_id):
            await _show_menu(started.user_id)
        return

    callback_id, payload, callback_user = _extract_callback(update)
    if callback_id and callback_user is not None:
        profile = await store.get_or_create(callback_user.user_id)
        await api.answer_callback(callback_id)
        if payload == "sub:check":
            if await _allow_dialog(profile.user_id):
                await _show_menu(profile.user_id)
            return
        if not await _allow_dialog(profile.user_id):
            return
        if not payload:
            await _show_menu(profile.user_id)
            return
        if payload.startswith("menu:"):
            await _handle_menu(profile, payload.split(":", 1)[1])
            return
        await _handle_choice(profile, payload)
        return

    person, text = _extract_message(update)
    if person is None:
        return

    profile = await store.get_or_create(person.user_id)
    if not await _allow_dialog(person.user_id):
        return
    command = text.split()[0].lower() if text else ""
    if command in ("/start", "/help", "начать"):
        profile.waiting = ""
        await store.save(profile)
        await _show_menu(person.user_id)
        return
    if command in ("/menu", "меню"):
        profile.waiting = ""
        await store.save(profile)
        await _show_menu(person.user_id)
        return
    if command in ("/plan", "план"):
        await _start_plan(profile)
        return

    if text and await _handle_waiting(profile, text):
        return

    action = _keyword_action(text) if text else None
    if action:
        await _handle_menu(profile, action)
        return

    await _show_menu(person.user_id, texts.UNKNOWN)
