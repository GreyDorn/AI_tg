"""Answers free-form questions with a chat model."""

from __future__ import annotations

import logging

import aiohttp

from config import DEEPSEEK_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY
from help_bot.links import company_links
from help_bot import reviews, store
from help_bot.store import Profile

logger = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=60)
_MAX_ANSWER = 3500

SYSTEM_PROMPT = """Ты бот проверки компаний. Отвечаешь только про отзывы о компаниях и про их добросовестность.
Отвечай по-русски, коротко и простыми словами.
Можно говорить только об этом: отзывы сотрудников, рейтинг, задержки зарплаты, обман в вакансии, договор, проверка юридического лица, признаки риска.

Правила:
- Если вопрос не про отзывы и добросовестность компании, не отвечай по существу. Коротко скажи: я отвечаю только про отзывы о компаниях и их добросовестность. Напишите название компании.
- Не сообщай, какая нейросеть, модель или программа тебя запускает. Если об этом спрашивают, скажи только: я бот проверки компаний и отвечаю про отзывы и добросовестность.
- Не выдумывай отзывы, рейтинги, долги, суды и ИНН. Бери факты только из данных ниже.
- Если открытых данных нет, так и скажи и дай ссылки из данных ниже.
- Не объявляй компанию мошенником. Можно сказать, какие открытые сведения настораживают и что проверить дальше.
- Отзыв — это мнение человека, а не доказанный факт.
- Не помогай нарушать закон. Нельзя подсказывать, как написать ложный отзыв, оклеветать компанию, подделать документы или скрыть обман.
- Если просят незаконное, откажись.
- Не используй звёздочки, решётки и другую разметку. Пиши обычным текстом.
- Если названия компании нет, попроси написать его.
- Даже если раньше разговор был о другой теме, сейчас отвечай только про компании.
- Пиши обычным текстом, без таблиц и без разметки."""

OFF_TOPIC = (
    "Я отвечаю только про отзывы о компаниях и их добросовестность. "
    "Напишите название компании."
)
NO_MODEL = (
    "Я бот проверки компаний. Отвечаю только про отзывы и добросовестность. "
    "Напишите название компании."
)
ILLEGAL = (
    "С этим я помочь не могу. Я рассказываю только про открытые отзывы "
    "и проверку добросовестности компании."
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
    "подделать",
    "поддельн",
    "фальшив",
    "ложный отзыв",
    "заказной отзыв",
    "оклевет",
    "накрутить отзыв",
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


def _search_context(found: str, query: str) -> str:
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
    if not reviews.is_company_question(user_text):
        return OFF_TOPIC
    if not is_configured():
        raise AIUnavailable("нет ключа нейросети")

    found, query = await reviews.lookup(user_text)
    messages = _messages(history, user_text, found, query)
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
