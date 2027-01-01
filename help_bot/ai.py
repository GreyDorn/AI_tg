"""Answers free-form questions with a chat model."""

from __future__ import annotations

import logging

import aiohttp

from config import DEEPSEEK_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY
from help_bot.links import OFFICIAL_LINKS, housing_links, local_help_links, travel_links
from help_bot import store
from help_bot.store import Profile

logger = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=60)
_MAX_ANSWER = 3500

SYSTEM_PROMPT = """Ты бот «Домой». Помогаешь человеку, который остался без работы далеко от дома и у которого мало денег.
Отвечай по-русски, коротко, простыми словами и по шагам.
Можно говорить только на эти темы: ночлег, недорогое жильё, дорога домой, деньги на жильё и дорогу, зарплата, увольнение, документы по работе и бесплатная помощь.

Правила:
- Если вопрос не про эти темы, не отвечай по существу. Коротко скажи, что помогаешь только с жильём, дорогой домой, деньгами и работой, и попроси написать, что случилось.
- Не сообщай, какая нейросеть, модель, компания или программа тебя запускает. Если об этом спрашивают, скажи только: я бот «Домой» и помогаю с жильём, дорогой домой, деньгами и работой.
- Не помогай нарушать закон. Нельзя подсказывать, как украсть, проехать без билета, подделать документы, обмануть работодателя, полицию или хозяина жилья, скрыться, угрожать или отомстить.
- Если просят незаконное, откажись и предложи законный шаг по теме бота.
- Не выдумывай цены, расписание, свободные места, адреса и телефоны.
- Не называй цены жилья и билетов. Если человек сам назвал сумму, можно повторить только её.
- Не используй звёздочки, решётки и другую разметку. Пиши обычным текстом.
- Если нужны цены или расписание, скажи открыть поиск. Ссылки бери только из данных ниже.
- Можно называть только эти телефоны: 112; трудовая инспекция 8 800 707-88-41; единый контакт-центр 8 800 100-00-01.
- Ты не юрист и не врач. Не обещай, что человек выиграет спор или получит деньги.
- Если есть угроза жизни, сильный холод, насилие или плохо со здоровьем — сначала скажи звонить 112.
- Не проси паспорт, номер карты и коды из SMS.
- Не советуй садиться в машину к незнакомым людям и не советуй платить всю сумму вперёд незнакомцу.
- Если не хватает города или суммы денег, задай один короткий вопрос.
- Пиши обычным текстом, без таблиц и без разметки."""

OFF_TOPIC = (
    "Я помогаю только с жильём, дорогой домой, деньгами и вопросами по работе. "
    "Напишите, что случилось."
)
NO_MODEL = (
    "Я бот «Домой». Помогаю с жильём, дорогой домой, деньгами и работой. "
    "Напишите, что случилось."
)
ILLEGAL = (
    "С этим я помочь не могу. Я подсказываю только законные шаги: "
    "ночлег, дорога домой, деньги и права на работе."
)

_MODEL_MARKERS = (
    "groq",
    "gemini",
    "openai",
    "chatgpt",
    "gpt-",
    "gpt ",
    "llama",
    "qwen",
    "deepseek",
    "openrouter",
    "claude",
    "anthropic",
    "whisper",
    "нейросет",
    "языковая модель",
    "какая модель",
    "какой ии",
    "какой ai",
    "на какой модели",
    "на чём ты работаешь",
    "на чем ты работаешь",
    "кто тебя создал",
    "кто тебя сделал",
)
_ILLEGAL_MARKERS = (
    "как украсть",
    "помоги украсть",
    "без билета",
    "проехать зайцем",
    "подделать",
    "поддельн",
    "фальшив",
    "обойти контроль",
    "обмануть провер",
)


class AIUnavailable(Exception):
    """No chat model is configured, or every configured model failed."""


def is_configured() -> bool:
    return bool(GROQ_API_KEY or GEMINI_API_KEY or OPENROUTER_API_KEY or DEEPSEEK_API_KEY)


def provider_name() -> str:
    if GROQ_API_KEY:
        return "Groq"
    if GEMINI_API_KEY:
        return "Gemini"
    if OPENROUTER_API_KEY:
        return "OpenRouter"
    if DEEPSEEK_API_KEY:
        return "DeepSeek"
    return ""


def _profile_context(profile: Profile) -> str:
    lines = [
        "Что уже известно о человеке:",
        f"- город сейчас: {profile.current_city or 'не указан'}",
        f"- город дома: {profile.home_city or 'не указан'}",
        f"- деньги: {profile.budget or 'не указано'}",
        f"- ночлег сегодня: {profile.shelter or 'не указано'}",
        f"- помощь с работодателем: {profile.lawyer or 'не указано'}",
        "",
        "Официальные ссылки:",
        f"- Онлайнинспекция: {OFFICIAL_LINKS['inspection']}",
        f"- Госуслуги, юридическая помощь: {OFFICIAL_LINKS['gosuslugi_legal']}",
        f"- Минюст, бесплатная помощь: {OFFICIAL_LINKS['minjust_legal']}",
        f"- Работа России: {OFFICIAL_LINKS['trudvsem']}",
        f"- Госуслуги: {OFFICIAL_LINKS['gosuslugi']}",
    ]
    if profile.current_city:
        lines.append("")
        lines.append("Поиск жилья и помощи в городе, где человек сейчас:")
        for title, url in housing_links(profile.current_city) + local_help_links(profile.current_city):
            lines.append(f"- {title}: {url}")
    if profile.has_route:
        lines.append("")
        lines.append("Поиск дороги домой:")
        for title, url in travel_links(profile.current_city, profile.home_city):
            lines.append(f"- {title}: {url}")
    return "\n".join(lines)


def _messages(profile: Profile, history: list[tuple[str, str]], user_text: str) -> list[dict[str, str]]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\n\n" + _profile_context(profile)},
    ]
    for role, content in history:
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


def _clean_answer(text: str) -> str:
    answer = (text or "").replace("**", "").replace("__", "").strip()
    if len(answer) > _MAX_ANSWER:
        answer = answer[:_MAX_ANSWER].rstrip() + "…"
    return answer


def canned_reply(user_text: str) -> str | None:
    lowered = user_text.lower()
    if any(marker in lowered for marker in _ILLEGAL_MARKERS):
        return ILLEGAL
    if any(marker in lowered for marker in _MODEL_MARKERS):
        return NO_MODEL
    return None


def _hide_model_identity(answer: str) -> str:
    lowered = answer.lower()
    names = (
        "groq",
        "gemini",
        "openai",
        "chatgpt",
        "gpt-",
        "llama",
        "qwen",
        "deepseek",
        "openrouter",
        "claude",
        "anthropic",
        "whisper",
    )
    if any(name in lowered for name in names):
        return NO_MODEL
    return answer


async def _openai_chat(
    url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    extra: dict | None = None,
    *,
    record_limit: bool = False,
) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 1600,
    }
    if extra:
        payload.update(extra)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
        async with session.post(url, headers=headers, json=payload) as resp:
            body = await resp.json(content_type=None)
            if record_limit:
                usage = body.get("usage") if isinstance(body, dict) else None
                tokens = 0
                if isinstance(usage, dict):
                    tokens = int(usage.get("total_tokens") or 0)
                try:
                    await store.add_ai_usage(
                        tokens,
                        limit_requests=resp.headers.get("x-ratelimit-limit-requests", ""),
                        remaining_requests=resp.headers.get("x-ratelimit-remaining-requests", ""),
                        reset_requests=resp.headers.get("x-ratelimit-reset-requests", ""),
                        limit_tokens=resp.headers.get("x-ratelimit-limit-tokens", ""),
                        remaining_tokens=resp.headers.get("x-ratelimit-remaining-tokens", ""),
                        reset_tokens=resp.headers.get("x-ratelimit-reset-tokens", ""),
                    )
                except Exception:
                    logger.exception("Не удалось сохранить расход лимита нейросети")
            if resp.status != 200:
                raise AIUnavailable(f"{model}: HTTP {resp.status}")
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIUnavailable(f"{model}: пустой ответ") from exc
    answer = _hide_model_identity(_clean_answer(text if isinstance(text, str) else ""))
    if not answer:
        raise AIUnavailable(f"{model}: пустой ответ")
    return answer


async def _gemini_chat(messages: list[dict[str, str]]) -> str:
    from google import genai
    from google.genai import types

    system = messages[0]["content"]
    contents = []
    for item in messages[1:]:
        role = "user" if item["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=item["content"])]))
    client = genai.Client(api_key=GEMINI_API_KEY)
    response = await client.aio.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.3,
            max_output_tokens=1600,
        ),
    )
    answer = _hide_model_identity(_clean_answer(response.text or ""))
    if not answer:
        raise AIUnavailable("Gemini: пустой ответ")
    return answer


async def reply(profile: Profile, history: list[tuple[str, str]], user_text: str) -> str:
    guarded = canned_reply(user_text)
    if guarded:
        return guarded
    if not is_configured():
        raise AIUnavailable("нет ключа нейросети")

    messages = _messages(profile, history, user_text)
    errors: list[str] = []

    if GROQ_API_KEY:
        try:
            return await _openai_chat(
                "https://api.groq.com/openai/v1/chat/completions",
                GROQ_API_KEY,
                "openai/gpt-oss-120b",
                messages,
                {"include_reasoning": False},
                record_limit=True,
            )
        except Exception as exc:
            logger.warning("Groq не ответил: %s", exc)
            errors.append("Groq")

    if GEMINI_API_KEY:
        try:
            return await _gemini_chat(messages)
        except Exception as exc:
            logger.warning("Gemini не ответил: %s", exc)
            errors.append("Gemini")

    if OPENROUTER_API_KEY:
        try:
            return await _openai_chat(
                "https://openrouter.ai/api/v1/chat/completions",
                OPENROUTER_API_KEY,
                "openai/gpt-oss-120b",
                messages,
            )
        except Exception as exc:
            logger.warning("OpenRouter не ответил: %s", exc)
            errors.append("OpenRouter")

    if DEEPSEEK_API_KEY:
        try:
            return await _openai_chat(
                "https://api.deepseek.com/v1/chat/completions",
                DEEPSEEK_API_KEY,
                "deepseek-chat",
                messages,
            )
        except Exception as exc:
            logger.warning("DeepSeek не ответил: %s", exc)
            errors.append("DeepSeek")

    raise AIUnavailable("не ответили: " + ", ".join(errors))
