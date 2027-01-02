"""MAX help bot: long polling."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections import OrderedDict

from config import HELP_MAX_BOT_TOKEN
from help_bot import ai, max_api, max_subscription, store
from help_bot.max_handlers import process_update

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

_seen: OrderedDict[str, None] = OrderedDict()
_SEEN_MAX = 500


def _remember(key: str | None) -> bool:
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


async def main() -> None:
    if not HELP_MAX_BOT_TOKEN:
        raise ValueError("HELP_MAX_BOT_TOKEN не задан в .env файле!")

    await store.init_db()
    me = await max_api.get_me()
    logger.info("Бот MAX: %s (@%s)", me.get("name"), me.get("username"))
    await max_api.set_commands()
    await max_subscription.ensure_bot_can_check()
    if ai.is_configured():
        logger.info("Нейросеть подключена: %s", ai.provider_name())
    else:
        logger.warning("Нейросеть не подключена")

    marker: int | None = None
    logger.info("Бот помощи вахтовику слушает MAX")
    try:
        while True:
            try:
                data = await max_api.get_updates(marker)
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
                if isinstance(update, dict) and not _remember(_event_key(update)):
                    await _process_safe(update)

            next_marker = data.get("marker")
            if isinstance(next_marker, int):
                marker = next_marker
    finally:
        await max_api.close_session()
