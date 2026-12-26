"""MAX help bot: long polling for development, webhook if URL is set."""

from __future__ import annotations

import asyncio
import hmac
import logging
import sys
from collections import OrderedDict

from aiohttp import web

from config import (
    HELP_MAX_BOT_PORT,
    HELP_MAX_BOT_TOKEN,
    HELP_MAX_WEBHOOK_SECRET,
    HELP_MAX_WEBHOOK_URL,
)
from help_bot import api, store, subscription
from help_bot.handlers import process_update

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

_seen: OrderedDict[str, None] = OrderedDict()
_SEEN_MAX = 500


def _remember_event(key: str | None) -> bool:
    if not key:
        return False
    if key in _seen:
        return True
    _seen[key] = None
    while len(_seen) > _SEEN_MAX:
        _seen.popitem(last=False)
    return False


def _event_key(update: dict) -> str | None:
    update_type = update.get("update_type") or "unknown"
    message = update.get("message") or {}
    body = message.get("body") or {}
    mid = body.get("mid")
    if mid:
        return f"{update_type}:{mid}"
    callback = update.get("callback") or {}
    callback_id = callback.get("callback_id")
    if callback_id:
        return f"{update_type}:{callback_id}"
    timestamp = update.get("timestamp")
    user = update.get("user") or {}
    user_id = user.get("user_id")
    if timestamp is not None:
        return f"{update_type}:{user_id}:{timestamp}"
    return None


async def _process_safe(update: dict) -> None:
    try:
        await process_update(update)
    except Exception:
        logger.exception("Ошибка обработки события MAX")


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


async def webhook(request: web.Request) -> web.Response:
    if request.method == "HEAD":
        return web.Response(status=200)

    if HELP_MAX_WEBHOOK_SECRET:
        got = request.headers.get("X-Max-Bot-Api-Secret", "")
        if not hmac.compare_digest(got, HELP_MAX_WEBHOOK_SECRET):
            return web.json_response({"error": "forbidden"}, status=403)

    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": True})

    if not isinstance(data, dict):
        return web.json_response({"ok": True})

    if _remember_event(_event_key(data)):
        return web.json_response({"ok": True, "duplicate": True})

    asyncio.create_task(_process_safe(data))
    return web.json_response({"ok": True})


async def run_polling() -> None:
    marker: int | None = None
    logger.info("Бот «Домой» слушает обновления MAX (long polling)")
    while True:
        try:
            data = await api.get_updates(marker)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Не удалось получить обновления MAX")
            await asyncio.sleep(3)
            continue

        updates = data.get("updates") or []
        if not isinstance(updates, list):
            updates = []
        for update in updates:
            if isinstance(update, dict) and not _remember_event(_event_key(update)):
                await _process_safe(update)

        next_marker = data.get("marker")
        if isinstance(next_marker, int):
            marker = next_marker


async def run_webhook() -> None:
    if HELP_MAX_WEBHOOK_URL:
        await api.register_webhook(HELP_MAX_WEBHOOK_URL, HELP_MAX_WEBHOOK_SECRET)
        logger.info("Webhook зарегистрирован: %s", HELP_MAX_WEBHOOK_URL)

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_route("*", "/webhook", webhook)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", HELP_MAX_BOT_PORT)
    await site.start()
    logger.info("Webhook бота «Домой» слушает порт %s", HELP_MAX_BOT_PORT)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


async def main() -> None:
    if not HELP_MAX_BOT_TOKEN:
        raise ValueError("HELP_MAX_BOT_TOKEN не задан в .env файле!")

    await store.init_db()
    me = await api.get_me()
    logger.info("Бот MAX: %s (@%s)", me.get("name"), me.get("username"))
    await subscription.ensure_bot_can_check()

    try:
        if HELP_MAX_WEBHOOK_URL:
            await run_webhook()
        else:
            await run_polling()
    finally:
        await api.close_session()


if __name__ == "__main__":
    asyncio.run(main())
