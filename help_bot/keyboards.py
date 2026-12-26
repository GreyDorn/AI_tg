"""Inline keyboards for the Telegram help bot."""

from __future__ import annotations

from aiogram.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup

from help_bot.links import OFFICIAL_LINKS, housing_links, local_help_links, travel_links
from help_bot.store import Profile
from help_bot.subscription import channel_link


def _markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _cb(text: str, payload: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=payload)


def _link(text: str, url: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, url=url)


def _copy(text: str, value: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, copy_text=CopyTextButton(text=value))


def subscribe_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_link("Открыть канал", channel_link())],
        [_cb("Я подписался", "sub:check")],
    ])


def menu_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_cb("Составить план", "menu:plan")],
        [_cb("Срочно: негде ночевать", "menu:urgent")],
        [_cb("Жильё недорого", "menu:housing"), _cb("Как уехать", "menu:travel")],
        [_cb("Юрист и работа", "menu:lawyer")],
        [_cb("Если денег почти нет", "menu:money")],
        [_cb("Мой план", "menu:myplan")],
    ])


def back_menu_keyboard() -> InlineKeyboardMarkup:
    return _markup([[_cb("В меню", "menu:home")]])


def budget_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_cb("Почти нет денег", "budget:none")],
        [_cb("До 3 000 ₽", "budget:low")],
        [_cb("До 10 000 ₽", "budget:mid")],
        [_cb("Больше 10 000 ₽", "budget:ok")],
        [_cb("В меню", "menu:home")],
    ])


def shelter_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_cb("Да, есть где ночевать", "shelter:yes")],
        [_cb("Нет, сегодня негде", "shelter:no")],
        [_cb("В меню", "menu:home")],
    ])


def lawyer_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_cb("Да, нужна помощь", "lawyer:yes")],
        [_cb("Нет, не нужна", "lawyer:no")],
        [_cb("Не знаю", "lawyer:unsure")],
        [_cb("В меню", "menu:home")],
    ])


def urgent_keyboard(city: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [_copy("Скопировать 112", "112")],
        [_cb("Жильё недорого", "menu:housing")],
        [_cb("Если денег почти нет", "menu:money")],
    ]
    if city:
        for title, url in local_help_links(city)[:2]:
            rows.append([_link(title, url)])
        rows.append([_link("2ГИС: ночлег", housing_links(city)[-1][1])])
    rows.append([_cb("В меню", "menu:home")])
    return _markup(rows)


def housing_keyboard(city: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if city:
        for title, url in housing_links(city):
            rows.append([_link(title, url)])
    else:
        rows.append([_cb("Указать город", "menu:plan")])
    rows.append([_cb("В меню", "menu:home")])
    return _markup(rows)


def travel_keyboard(profile: Profile) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if profile.has_route:
        links = travel_links(profile.current_city, profile.home_city)
        for title, url in links:
            rows.append([_link(title, url)])
    else:
        rows.append([_cb("Указать города", "menu:plan")])
        rows.append([_link("Яндекс Расписания", "https://rasp.yandex.ru/")])
        rows.append([_link("Поезда Туту", "https://www.tutu.ru/poezda/")])
        rows.append([_link("РЖД", "https://ticket.rzd.ru/")])
    rows.append([_cb("В меню", "menu:home")])
    return _markup(rows)


def lawyer_section_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_link("Онлайнинспекция", OFFICIAL_LINKS["inspection"])],
        [_link("Госуслуги: юрист", OFFICIAL_LINKS["gosuslugi_legal"])],
        [_link("Минюст: бесплатно", OFFICIAL_LINKS["minjust_legal"])],
        [_copy("Скопировать телефон Роструда", "88007078841")],
        [_cb("Как не попасть снова", "menu:prevent")],
        [_cb("В меню", "menu:home")],
    ])


def money_keyboard(city: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [_link("Работа России", OFFICIAL_LINKS["trudvsem"])],
        [_link("Госуслуги", OFFICIAL_LINKS["gosuslugi"])],
        [_copy("Скопировать 8-800-1000-001", "88001000001")],
    ]
    if city:
        for title, url in local_help_links(city):
            rows.append([_link(title, url)])
    rows.append([_cb("Юрист и работа", "menu:lawyer")])
    rows.append([_cb("В меню", "menu:home")])
    return _markup(rows)


def plan_keyboard(profile: Profile) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if profile.shelter == "no":
        rows.append([_cb("Срочно: негде ночевать", "menu:urgent")])
    rows.append([_cb("Жильё недорого", "menu:housing"), _cb("Как уехать", "menu:travel")])
    if profile.lawyer in ("yes", "unsure"):
        rows.append([_cb("Юрист и работа", "menu:lawyer")])
    if profile.budget in ("none", "low"):
        rows.append([_cb("Если денег почти нет", "menu:money")])
    rows.append([_cb("Изменить ответы", "menu:plan")])
    rows.append([_cb("В меню", "menu:home")])
    return _markup(rows)
