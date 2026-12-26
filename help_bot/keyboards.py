"""Inline keyboards for the help bot."""

from __future__ import annotations

from help_bot.links import OFFICIAL_LINKS, housing_links, local_help_links, travel_links
from help_bot.store import Profile


def inline_keyboard(buttons: list[list[dict]]) -> list[dict]:
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]


def _cb(text: str, payload: str) -> dict:
    return {"type": "callback", "text": text, "payload": payload}


def _link(text: str, url: str) -> dict:
    return {"type": "link", "text": text, "url": url}


def _clip(text: str, payload: str) -> dict:
    return {"type": "clipboard", "text": text, "payload": payload}


def subscribe_keyboard() -> list[dict]:
    from help_bot.subscription import channel_link

    return inline_keyboard([
        [_link("Открыть канал", channel_link())],
        [_cb("Я подписался", "sub:check")],
    ])


def menu_keyboard() -> list[dict]:
    return inline_keyboard([
        [_cb("Составить план", "menu:plan")],
        [_cb("Срочно: негде ночевать", "menu:urgent")],
        [_cb("Жильё недорого", "menu:housing"), _cb("Как уехать", "menu:travel")],
        [_cb("Юрист и работа", "menu:lawyer")],
        [_cb("Если денег почти нет", "menu:money")],
        [_cb("Мой план", "menu:myplan")],
    ])


def back_menu_keyboard() -> list[dict]:
    return inline_keyboard([[_cb("В меню", "menu:home")]])


def budget_keyboard() -> list[dict]:
    return inline_keyboard([
        [_cb("Почти нет денег", "budget:none")],
        [_cb("До 3 000 ₽", "budget:low")],
        [_cb("До 10 000 ₽", "budget:mid")],
        [_cb("Больше 10 000 ₽", "budget:ok")],
        [_cb("В меню", "menu:home")],
    ])


def shelter_keyboard() -> list[dict]:
    return inline_keyboard([
        [_cb("Да, есть где ночевать", "shelter:yes")],
        [_cb("Нет, сегодня негде", "shelter:no")],
        [_cb("В меню", "menu:home")],
    ])


def lawyer_keyboard() -> list[dict]:
    return inline_keyboard([
        [_cb("Да, нужна помощь", "lawyer:yes")],
        [_cb("Нет, не нужна", "lawyer:no")],
        [_cb("Не знаю", "lawyer:unsure")],
        [_cb("В меню", "menu:home")],
    ])


def urgent_keyboard(city: str) -> list[dict]:
    rows: list[list[dict]] = [
        [_clip("Скопировать 112", "112")],
        [_cb("Жильё недорого", "menu:housing")],
        [_cb("Если денег почти нет", "menu:money")],
    ]
    if city:
        for title, url in local_help_links(city)[:2]:
            rows.append([_link(title, url)])
        rows.append([_link("2ГИС: ночлег", housing_links(city)[-1][1])])
    rows.append([_cb("В меню", "menu:home")])
    return inline_keyboard(rows)


def housing_keyboard(city: str) -> list[dict]:
    rows: list[list[dict]] = []
    if city:
        links = housing_links(city)
        for title, url in links:
            rows.append([_link(title, url)])
    else:
        rows.append([_cb("Указать город", "menu:plan")])
    rows.append([_cb("В меню", "menu:home")])
    return inline_keyboard(rows)


def travel_keyboard(profile: Profile) -> list[dict]:
    rows: list[list[dict]] = []
    if profile.has_route:
        links = travel_links(profile.current_city, profile.home_city)
        rows.append([_link(links[0][0], links[0][1])])
        for title, url in links[1:]:
            rows.append([_link(title, url)])
    else:
        rows.append([_cb("Указать города", "menu:plan")])
        rows.append([_link("Яндекс Расписания", "https://rasp.yandex.ru/")])
        rows.append([_link("Поезда Туту", "https://www.tutu.ru/poezda/")])
        rows.append([_link("РЖД", "https://ticket.rzd.ru/")])
    rows.append([_cb("В меню", "menu:home")])
    return inline_keyboard(rows)


def lawyer_section_keyboard() -> list[dict]:
    return inline_keyboard([
        [_link("Онлайнинспекция", OFFICIAL_LINKS["inspection"])],
        [_link("Госуслуги: юрист", OFFICIAL_LINKS["gosuslugi_legal"])],
        [_link("Минюст: бесплатно", OFFICIAL_LINKS["minjust_legal"])],
        [_clip("Скопировать телефон Роструда", "88007078841")],
        [_cb("Как не попасть снова", "menu:prevent")],
        [_cb("В меню", "menu:home")],
    ])


def money_keyboard(city: str) -> list[dict]:
    rows: list[list[dict]] = [
        [_link("Работа России", OFFICIAL_LINKS["trudvsem"])],
        [_link("Госуслуги", OFFICIAL_LINKS["gosuslugi"])],
        [_clip("Скопировать 8-800-1000-001", "88001000001")],
    ]
    if city:
        for title, url in local_help_links(city):
            rows.append([_link(title, url)])
    rows.append([_cb("Юрист и работа", "menu:lawyer")])
    rows.append([_cb("В меню", "menu:home")])
    return inline_keyboard(rows)


def plan_keyboard(profile: Profile) -> list[dict]:
    rows: list[list[dict]] = []
    if profile.shelter == "no":
        rows.append([_cb("Срочно: негде ночевать", "menu:urgent")])
    rows.append([_cb("Жильё недорого", "menu:housing"), _cb("Как уехать", "menu:travel")])
    if profile.lawyer in ("yes", "unsure"):
        rows.append([_cb("Юрист и работа", "menu:lawyer")])
    if profile.budget in ("none", "low"):
        rows.append([_cb("Если денег почти нет", "menu:money")])
    rows.append([_cb("Изменить ответы", "menu:plan")])
    rows.append([_cb("В меню", "menu:home")])
    return inline_keyboard(rows)
