"""Public company ratings from Dream Job search pages."""

from __future__ import annotations

import html
import logging
import re
from urllib.parse import quote_plus

import aiohttp

logger = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=20)
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_SEARCH = "https://dreamjob.ru/site/search?query={query}"
_EMPLOYER = re.compile(
    r'href="(/employers/\d+)"[^>]*>(.*?)</a>',
    re.S,
)


def _plain(value: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    return re.sub(r"\s+", " ", text).strip()


_STOP_WORDS = {
    "а", "без", "бы", "в", "во", "вот", "все", "вы", "где", "да", "для", "до",
    "его", "ее", "её", "ей", "если", "есть", "еще", "ещё", "же", "за", "и",
    "или", "их", "к", "как", "какая", "какие", "какой", "компании", "компания",
    "компанию", "ли", "мне", "можно", "на", "над", "не", "нет", "но", "о",
    "об", "он", "она", "они", "отзыв", "отзывам", "отзывах", "отзывы", "по",
    "пожалуйста", "проверить", "проверка", "про", "работа", "расскажи",
    "с", "со", "так", "такая", "то", "у", "уже", "что", "чтобы", "эта",
    "это", "этот", "я", "доверять", "добросовестность", "добросовестная",
    "честная", "честность", "надежная", "надёжная", "стоит", "ли",
    "скажи", "скажешь", "скажите", "подскажи", "подскажите", "знаешь",
    "думаешь", "проверь", "проверьте", "проверить", "посмотри", "посмотрите",
    "работодатель", "работодателя", "работодателю", "работодателем", "работодателе",
    "привет", "здравствуйте", "здравствуй", "спасибо",
    "из", "мне", "нам", "вас", "тебя", "там", "тут", "здесь",
}

_ALIASES = {
    "сбербанк": "Сбер",
    "сбербанка": "Сбер",
    "сбербанке": "Сбер",
    "вайлдберриз": "Wildberries",
    "вайлдберрис": "Wildberries",
    "вилдберриз": "Wildberries",
    "wildberries": "Wildberries",
}

_CASE_ENDINGS = ("ами", "ями", "ого", "ему", "ыми", "ими", "ах", "ях", "ом", "ем", "ой", "ей", "ую", "юю", "ам", "ям", "ов", "ев", "ью", "ья", "а", "я", "у", "ю", "е", "ы", "и", "о")

_COMPANY_MARKERS = (
    "отзыв", "рейтинг", "компан", "работодател", "фирм", "организац",
    "ооо", "пао", "зао", "инн", "добросовест", "довер", "зарплат",
    "ваканси", "обман", "мошен", "провер", "честн", "надежн", "надёжн",
    "сотрудник", "егрюл", "юрлиц", "работодат",
)
_OFF_TOPIC_MARKERS = (
    "жиль", "хостел", "ночлег", "койк", "билет", "уехать", "домой",
    "поезд", "автобус", "самолет", "самолёт", "погод", "рецепт",
    "анекдот", "курс валют", "новост",
)
_GREETINGS = {
    "привет", "здравствуйте", "здравствуй", "добрый день", "добрый вечер",
    "доброе утро", "спасибо", "пока", "хай", "hello", "hi",
}


def company_query(text: str) -> str:
    words = re.findall(r"[A-Za-zА-Яа-яЁё0-9\-]+", text)
    kept = [word for word in words if word.lower() not in _STOP_WORDS]
    query = " ".join(kept).strip()
    if not query:
        return ""
    alias = _ALIASES.get(query.lower())
    if alias:
        return alias
    return query[:80]


def is_company_question(text: str) -> bool:
    lowered = " ".join(text.lower().split())
    if not lowered or lowered in _GREETINGS:
        return False
    has_company = any(marker in lowered for marker in _COMPANY_MARKERS)
    has_off_topic = any(marker in lowered for marker in _OFF_TOPIC_MARKERS)
    if has_off_topic and not has_company:
        return False
    if has_company:
        return True
    query = company_query(text)
    if re.search(r"(^|\s)про(\s|$)", lowered) and 1 <= len(query.split()) <= 4:
        return True
    words = re.findall(r"[A-Za-zА-Яа-яЁё0-9\-]+", lowered)
    if any(word in {"как", "где", "куда", "почему", "зачем", "сколько", "когда", "что"} for word in words):
        return False
    return 1 <= len(query.split()) <= 4


def _without_case(query: str) -> str:
    trimmed: list[str] = []
    changed = False
    for word in query.split():
        lower = word.lower()
        cut = word
        if len(word) > 4 and not word.isascii():
            for ending in _CASE_ENDINGS:
                if lower.endswith(ending) and len(word) - len(ending) >= 3:
                    cut = word[: -len(ending)]
                    changed = True
                    break
        trimmed.append(cut)
    return " ".join(trimmed) if changed else query


def search_url(query: str) -> str:
    return _SEARCH.format(query=quote_plus(query.strip()))


async def _get(url: str) -> str:
    async with aiohttp.ClientSession(timeout=_TIMEOUT, headers=_HEADERS) as session:
        async with session.get(url) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}")
            return await resp.text()


def _companies(page: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for path, label in _EMPLOYER.findall(page):
        title = _plain(label)
        if not title or path in seen:
            continue
        seen.add(path)
        found.append((title, "https://dreamjob.ru" + path))
        if len(found) == 5:
            break
    return found


async def _search_companies(query: str) -> list[tuple[str, str]]:
    page = await _get(search_url(query))
    return _companies(page)


async def lookup(query: str) -> tuple[str, str]:
    query = company_query(query)
    if len(query) < 2:
        return "Название компании не указано.", query
    try:
        companies = await _search_companies(query)
        if not companies:
            shorter = _without_case(query)
            if shorter != query:
                found = await _search_companies(shorter)
                if found:
                    query = shorter
                    companies = found
    except Exception:
        logger.exception("Не удалось открыть поиск отзывов")
        return (
            "Сейчас не получилось открыть открытый поиск отзывов. "
            f"Ссылка для самостоятельной проверки: {search_url(query)}"
        ), query

    if not companies:
        return (
            f"По запросу «{query}» открытый поиск не показал компанию. "
            f"Ссылка: {search_url(query)}"
        ), query

    lines = [f"Открытый поиск отзывов по запросу «{query}»:"]
    for title, url in companies:
        lines.append(f"- {title}. {url}")

    lines.append("Это открытые оценки сотрудников, а не решение суда и не гарантия.")
    return "\n".join(lines), query
