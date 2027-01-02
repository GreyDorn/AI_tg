"""Dialog logic for the MAX help bot."""

from __future__ import annotations

import logging
from html import escape

from help_bot import ai, max_api, max_keyboards, max_subscription, store, texts, voice

logger = logging.getLogger(__name__)

_busy_users: set[int] = set()


def _user_from(data: dict) -> tuple[int, str, str] | None:
    user_id = data.get("user_id")
    if user_id is None:
        return None
    first = (data.get("first_name") or data.get("name") or "").strip()
    last = (data.get("last_name") or "").strip()
    name = " ".join(part for part in (first, last) if part)
    username = (data.get("username") or "").strip()
    return int(user_id), username, name


def _begin(user_id: int) -> bool:
    if user_id in _busy_users:
        return False
    _busy_users.add(user_id)
    return True


def _finish(user_id: int) -> None:
    _busy_users.discard(user_id)


async def _send(user_id: int, text: str, attachments: list[dict] | None = None) -> str:
    return await max_api.send_message(user_id, text, attachments)


async def _show_menu(user_id: int, extra: str = "") -> None:
    text = texts.WELCOME if not extra else extra
    await _send(user_id, text, max_keyboards.menu_keyboard())


async def _ask_subscribe(user_id: int, *, check_failed: bool = False) -> None:
    text = texts.MAX_SUBSCRIBE_CHECK_FAILED if check_failed else texts.MAX_SUBSCRIBE
    await _send(user_id, text, max_keyboards.subscribe_keyboard(max_subscription.channel_link()))


async def _allow_dialog(user_id: int) -> bool:
    status = await max_subscription.is_subscribed(user_id)
    if status is True:
        return True
    await _ask_subscribe(user_id, check_failed=status is None)
    return False


async def _intro_if_needed(user_id: int) -> None:
    if await store.was_greeted(user_id):
        return
    await _show_menu(user_id)
    await store.mark_greeted(user_id)


async def _answer(user_id: int, text: str) -> None:
    command = text.split()[0].lower() if text else ""
    if command in ("/start", "/help", "/menu", "меню", "старт"):
        await _show_menu(user_id)
        await store.mark_greeted(user_id)
        return

    notice_id = await _send(user_id, texts.AI_THINKING)
    profile = await store.get_or_create(user_id)
    history = await store.recent_chat(user_id)
    try:
        if not ai.is_configured():
            raise ai.AIUnavailable("нет ключа")
        answer = await ai.reply(profile, history, text)
    except Exception:
        logger.exception("Нейросеть не ответила в MAX")
        await max_api.delete_message(notice_id)
        await _send(user_id, texts.AI_FAILED, max_keyboards.menu_keyboard())
        return

    await store.add_chat(user_id, "user", text)
    await store.add_chat(user_id, "assistant", answer)
    await max_api.delete_message(notice_id)
    await _send(user_id, escape(answer))


def _audio_info(message: dict) -> tuple[str, int | None, str]:
    body = message.get("body") or {}
    attachments = body.get("attachments") or []
    if not isinstance(attachments, list):
        return "", None, ""
    for item in attachments:
        if not isinstance(item, dict) or item.get("type") != "audio":
            continue
        payload = item.get("payload") or {}
        url = payload.get("url") if isinstance(payload, dict) else ""
        duration = item.get("duration")
        if duration is None and isinstance(payload, dict):
            duration = payload.get("duration")
        transcription = item.get("transcription") or ""
        return (
            str(url or ""),
            int(duration) if isinstance(duration, int) else None,
            str(transcription).strip(),
        )
    return "", None, ""


async def _handle_audio(user_id: int, message: dict) -> None:
    url, duration, transcription = _audio_info(message)
    if transcription:
        await store.add_user_text(user_id, transcription)
        await _send(user_id, f"Я услышал: {escape(transcription)}")
        await _answer(user_id, transcription)
        return
    if not url:
        await _send(user_id, texts.VOICE_FAILED, max_keyboards.menu_keyboard())
        return
    if voice.voice_too_long(duration):
        await _send(user_id, texts.VOICE_TOO_LONG, max_keyboards.menu_keyboard())
        return
    await _send(user_id, texts.VOICE_LISTENING)
    try:
        audio = await max_api.download_bytes(url)
        text = await voice.transcribe_ogg(audio)
    except Exception:
        logger.exception("Не удалось распознать голосовое MAX")
        await _send(user_id, texts.VOICE_FAILED, max_keyboards.menu_keyboard())
        return
    if not text:
        await _send(user_id, texts.VOICE_EMPTY, max_keyboards.menu_keyboard())
        return
    await store.add_user_text(user_id, text)
    await _send(user_id, f"Я услышал: {escape(text)}")
    await _answer(user_id, text)


async def _handle_message(update: dict) -> None:
    message = update.get("message") or {}
    sender = message.get("sender") or {}
    if sender.get("is_bot"):
        return
    person = _user_from(sender)
    if person is None:
        return
    user_id, username, name = person
    await store.touch_user(user_id, username, name)
    if not await _allow_dialog(user_id):
        return
    if user_id in _busy_users:
        await _send(user_id, texts.BUSY)
        return
    if not _begin(user_id):
        await _send(user_id, texts.BUSY)
        return
    try:
        await store.add_request(user_id)
        body = message.get("body") or {}
        text = (body.get("text") or "").strip()
        command = text.split()[0].lower() if text else ""
        if command in ("/start", "/help", "старт"):
            await _show_menu(user_id)
            await store.mark_greeted(user_id)
            return
        await _intro_if_needed(user_id)
        if text:
            await store.add_user_text(user_id, text)
            await _answer(user_id, text)
            return
        audio_url, _duration, transcription = _audio_info(message)
        if audio_url or transcription:
            await _handle_audio(user_id, message)
            return
        await _send(user_id, texts.UNKNOWN, max_keyboards.menu_keyboard())
    finally:
        _finish(user_id)


async def _handle_callback(update: dict) -> None:
    callback = update.get("callback") or {}
    callback_id = callback.get("callback_id")
    payload = str(callback.get("payload") or "")
    person = _user_from(callback.get("user") or {})
    if callback_id:
        await max_api.answer_callback(str(callback_id))
    if person is None:
        return
    user_id, username, name = person
    await store.touch_user(user_id, username, name)
    if payload == "sub:check":
        if await _allow_dialog(user_id):
            await _show_menu(user_id)
            await store.mark_greeted(user_id)
        return
    if not await _allow_dialog(user_id):
        return
    if user_id in _busy_users:
        await _send(user_id, texts.BUSY)
        return
    if not _begin(user_id):
        await _send(user_id, texts.BUSY)
        return
    try:
        await store.add_button(user_id)
        if payload == "menu:home":
            await _show_menu(user_id)
        elif payload == "menu:check":
            await _send(user_id, texts.HOW_TO_CHECK, max_keyboards.back_menu_keyboard())
        elif payload == "menu:travel":
            await _send(user_id, texts.TRAVEL_HELP, max_keyboards.back_menu_keyboard())
        elif payload == "menu:legal":
            await _send(user_id, texts.LEGAL_HELP, max_keyboards.back_menu_keyboard())
        else:
            await _show_menu(user_id, texts.UNKNOWN)
        await store.mark_greeted(user_id)
    finally:
        _finish(user_id)


async def _handle_started(update: dict) -> None:
    person = _user_from(update.get("user") or {})
    if person is None:
        return
    user_id, username, name = person
    await store.touch_user(user_id, username, name)
    if not await _allow_dialog(user_id):
        return
    if not _begin(user_id):
        await _send(user_id, texts.BUSY)
        return
    try:
        await _show_menu(user_id)
        await store.mark_greeted(user_id)
    finally:
        _finish(user_id)


async def process_update(update: dict) -> None:
    update_type = update.get("update_type")
    if update_type == "bot_started":
        await _handle_started(update)
    elif update_type == "message_callback":
        await _handle_callback(update)
    elif update_type == "message_created":
        if not update.get("message"):
            logger.warning("MAX прислал пустое сообщение без текста и голоса")
            return
        await _handle_message(update)
