"""Search links built from the user's cities. Prices are not stored here."""

from __future__ import annotations

from urllib.parse import quote, urlencode


def _q(value: str) -> str:
    return quote(value.strip(), safe="")


def housing_links(city: str) -> list[tuple[str, str]]:
    city = city.strip()
    query = urlencode({"q": f"койко место {city}"})
    rooms = urlencode({"q": f"комната {city}"})
    hostel = _q(f"хостел {city}")
    shelter = _q(f"социальная гостиница ночлежка {city}")
    daily = urlencode({"q": f"жильё посуточно недорого {city}"})
    return [
        ("Авито: койко-место", f"https://www.avito.ru/all?{query}"),
        ("Авито: комната", f"https://www.avito.ru/all?{rooms}"),
        ("Авито: посуточно", f"https://www.avito.ru/all?{daily}"),
        ("2ГИС: хостелы", f"https://2gis.ru/search/{hostel}"),
        ("2ГИС: ночлег и соцжильё", f"https://2gis.ru/search/{shelter}"),
    ]


def travel_links(current_city: str, home_city: str) -> list[tuple[str, str]]:
    params = urlencode(
        {"fromName": current_city.strip(), "toName": home_city.strip()},
        quote_via=quote,
    )
    return [
        ("Яндекс Расписания", f"https://rasp.yandex.ru/search/?{params}"),
        ("Поезда Туту", "https://www.tutu.ru/poezda/"),
        ("Автобусы Туту", "https://bus.tutu.ru/"),
        ("РЖД", "https://ticket.rzd.ru/"),
        ("Авиабилеты", "https://www.aviasales.ru/"),
    ]


def local_help_links(city: str) -> list[tuple[str, str]]:
    city = city.strip()
    return [
        ("Центр занятости", f"https://2gis.ru/search/{_q(f'центр занятости {city}')}"),
        ("Соцзащита", f"https://2gis.ru/search/{_q(f'соцзащита {city}')}"),
        ("Администрация", f"https://2gis.ru/search/{_q(f'администрация {city}')}"),
    ]


def company_links(query: str) -> list[tuple[str, str]]:
    query = query.strip()
    encoded = quote(query, safe="")
    search = urlencode({"query": query})
    text = urlencode({"text": query})
    return [
        ("Отзывы Dream Job", f"https://dreamjob.ru/site/search?{search}"),
        ("Поиск на hh.ru", f"https://hh.ru/search/vacancy?{text}"),
        ("Rusprofile", f"https://www.rusprofile.ru/search?{search}"),
        ("ЕГРЮЛ", "https://egrul.nalog.ru/index.html"),
        ("Арбитражные дела", "https://kad.arbitr.ru/"),
        ("Прозрачный бизнес", f"https://pb.nalog.ru/search.html?query={encoded}"),
    ]


OFFICIAL_LINKS = {
    "inspection": "https://онлайнинспекция.рф/",
    "gosuslugi_legal": "https://www.gosuslugi.ru/legal_assistance",
    "minjust_legal": "https://www.minjust.gov.ru/ru/pages/besplatnaya-yuridicheskaya-pomosh/",
    "trudvsem": "https://trudvsem.ru/",
    "gosuslugi": "https://www.gosuslugi.ru/",
    "rostrud": "https://rostrud.gov.ru/",
}
