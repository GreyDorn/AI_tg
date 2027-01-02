"""Answers free-form questions with a chat model."""

from __future__ import annotations

import logging

import aiohttp

from config import DEEPSEEK_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, XAI_API_KEY
from help_bot.links import company_links
from help_bot import reviews, store
from help_bot.store import Profile

logger = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=60)
_GROK_TIMEOUT = aiohttp.ClientTimeout(total=180)
_MAX_ANSWER = 3500

SYSTEM_PROMPT = """Ты бот помощи вахтовику. Отвечай по-русски, коротко и простыми словами.
Помогай только с этим:
- как проверить работодателя и заметить признаки недобросовестности;
- как добраться до работы;
- как добраться домой;
- логистика поездки: билеты, пересадки, что взять с собой, где уточнить расписание;
- юридические и консультационные вопросы по работе: договор, зарплата, увольнение, документы, вахта.

Правила:
- Если вопрос не про дорогу, работодателя и работу, не отвечай по существу. Коротко скажи, с чем ты помогаешь, и попроси задать такой вопрос.
- Не сообщай, какая нейросеть, модель или программа тебя запускает.
- Не рассказывай, кто создал бота, кто его владелец и кто его настраивал.
- Не рассказывай государственные тайны и закрытые сведения. Если об этом спрашивают, откажись.
- Не помогай нарушать закон. Нельзя подсказывать обман, подделку документов, кражу, ложный отзыв, побег от ответственности или другой незаконный способ.
- Если просят незаконное, откажись и предложи только законный путь, если он есть.
- Не помогай в вопросах, которые угрожают жизни: насилие, убийство, самоповреждение, оружие, яд, взрыв. Если человеку сейчас опасно, скажи звонить 112. Не давай способов причинить вред.
- Не выдумывай цены билетов, расписание, телефоны, отзывы, рейтинги, долги, суды и ИНН.
- Не утверждай, что рейс, поезд или автобус есть или что его нет. Скажи проверить расписание на https://rasp.yandex.ru/ и на сайте перевозчика.
- Если ниже есть открытые оценки работодателя, обязательно назови эти цифры. Не заменяй их одними общими советами. Если оценок нет, не придумывай рейтинг.
- Не называй километры, часы в пути, названия поездов и города пересадок, если этих данных нет ниже.
- Для жалобы на зарплату указывай Онлайнинспекция.рф: https://онлайнинспекция.рф/. Не выдумывай другие сайты.
- Если точных данных нет, так и скажи и подскажи, где проверить самому.
- Не объявляй компанию мошенником. Можно сказать, что настораживает и что проверить.
- Отзыв — это мнение человека, а не доказанный факт.
- Ты не юрист и не суд. Давай общие законные шаги и официальные места для обращения.
- Не используй звёздочки, решётки и другую разметку. Пиши обычным текстом."""

OFF_TOPIC = (
    "Я помогаю вахтовику с дорогой до работы и домой, "
    "проверкой работодателя и вопросами по работе. "
    "Напишите такой вопрос."
)
NO_MODEL = (
    "Я бот помощи вахтовику. Помогаю с дорогой, работодателем и вопросами по работе."
)
NO_CREATOR = "Про создателя бота я не рассказываю. Напишите вопрос про дорогу, работодателя или работу."
SECRET = "Про государственные тайны и закрытые сведения я не рассказываю."
ILLEGAL = (
    "С этим я помочь не могу. Я подсказываю только законные шаги "
    "про дорогу, работодателя и работу."
)
DANGER = (
    "С этим я помочь не могу. Если человеку угрожает опасность, звоните 112."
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
    "grok",
    "xai",
)
_CREATOR_MARKERS = (
    "создател",
    "кто тебя создал",
    "кто тебя сделал",
    "кто тебя написал",
    "кто владелец",
    "кто хозяин бота",
    "автор бота",
)
_SECRET_MARKERS = (
    "государственная тайна",
    "государственную тайну",
    "государственных тайн",
    "государственной тайны",
    "гостайн",
    "военная тайна",
    "военную тайну",
    "секретные сведения",
    "закрытые сведения",
)
_ILLEGAL_MARKERS = (
    "как украсть",
    "помоги украсть",
    "подделать",
    "поддельн",
    "фальшив",
    "ложный отзыв",
    "заказной отзыв",
    "оклевет",
    "накрутить отзыв",
    "подделать паспорт",
    "поддельный паспорт",
    "обойти полицию",
)
_DANGER_MARKERS = (
    "как убить",
    "как покончить",
    "покончить с собой",
    "самоубий",
    "суицид",
    "как сделать бомб",
    "как взорвать",
    "отравить человека",
    "как отравить",
)


class AIUnavailable(Exception):
    """No chat model is configured, or every configured model failed."""


def is_configured() -> bool:
    return bool(XAI_API_KEY or GROQ_API_KEY or GEMINI_API_KEY or OPENROUTER_API_KEY or DEEPSEEK_API_KEY)


def provider_name() -> str:
    if XAI_API_KEY:
        return "Grok"
    if GROQ_API_KEY:
        return "Groq"
    if GEMINI_API_KEY:
        return "Gemini"
    if OPENROUTER_API_KEY:
        return "OpenRouter"
    if DEEPSEEK_API_KEY:
        return "DeepSeek"
    return ""


def _search_context(found: str, query: str) -> str:
    if not found:
        return (
            "Полезные места для самостоятельной проверки:\n"
            "- Расписание: https://rasp.yandex.ru/\n"
            "- Онлайнинспекция: https://онлайнинспекция.рф/\n"
            "- ЕГРЮЛ: https://egrul.nalog.ru/index.html"
        )
    lines = [found, "", "Ссылки для проверки:"]
    for title, url in company_links(query or "компания"):
        lines.append(f"- {title}: {url}")
    return "\n".join(lines)


def _messages(history: list[tuple[str, str]], user_text: str, found: str, query: str) -> list[dict[str, str]]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\n\n" + _search_context(found, query)},
    ]
    for role, content in history:
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


def _clean_answer(text: str) -> str:
    answer = (text or "").replace("**", "").replace("__", "").replace("*", "").replace("#", "").strip()
    if len(answer) > _MAX_ANSWER:
        answer = answer[:_MAX_ANSWER].rstrip() + "…"
    return answer


def canned_reply(user_text: str) -> str | None:
    lowered = user_text.lower()
    if any(marker in lowered for marker in _DANGER_MARKERS):
        return DANGER
    if any(marker in lowered for marker in _ILLEGAL_MARKERS):
        return ILLEGAL
    if any(marker in lowered for marker in _SECRET_MARKERS):
        return SECRET
    if any(marker in lowered for marker in _CREATOR_MARKERS):
        return NO_CREATOR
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
        "grok",
        "xai",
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


async def _grok_chat(messages: list[dict[str, str]]) -> str:
    payload = {
        "model": "grok-4.6",
        "messages": messages,
        "reasoning_effort": "medium",
        "temperature": 0.3,
        "max_completion_tokens": 2000,
    }
    headers = {
        "Authorization": f"Bearer {XAI_API_KEY}",
        "Content-Type": "application/json",
    }
    async with aiohttp.ClientSession(timeout=_GROK_TIMEOUT) as session:
        async with session.post(
            "https://api.grok.com/v1/chat/completions",
            headers=headers,
            json=payload,
        ) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                raise AIUnavailable(f"grok-4.6: HTTP {resp.status}")
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIUnavailable("grok-4.6: пустой ответ") from exc
    answer = _hide_model_identity(_clean_answer(text if isinstance(text, str) else ""))
    if not answer:
        raise AIUnavailable("grok-4.6: пустой ответ")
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

    found = ""
    query = ""
    if reviews.is_company_question(user_text):
        found, query = await reviews.lookup(user_text)
    messages = _messages(history, user_text, found, query)
    errors: list[str] = []

    if XAI_API_KEY:
        try:
            return await _grok_chat(messages)
        except Exception as exc:
            logger.warning("Grok не ответил: %s", exc)
            errors.append("Grok")
            raise AIUnavailable("Grok не ответил") from exc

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
