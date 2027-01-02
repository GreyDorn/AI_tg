"""Inline keyboards for the MAX help bot."""

from __future__ import annotations


def inline_keyboard(buttons: list[list[dict]]) -> list[dict]:
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]


def _cb(text: str, payload: str) -> dict:
    return {"type": "callback", "text": text, "payload": payload}


def menu_keyboard() -> list[dict]:
    return inline_keyboard([
        [_cb("Проверить работодателя", "menu:check")],
        [_cb("Как добраться", "menu:travel")],
        [_cb("Юридический вопрос", "menu:legal")],
    ])


def back_menu_keyboard() -> list[dict]:
    return inline_keyboard([[_cb("В меню", "menu:home")]])


def subscribe_keyboard(channel_url: str) -> list[dict]:
    return inline_keyboard([
        [{"type": "link", "text": "Открыть канал", "url": channel_url}],
        [_cb("Я подписался", "sub:check")],
    ])
