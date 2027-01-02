from dataclasses import dataclass, field
from typing import Dict
from dotenv import load_dotenv
import os

load_dotenv()


@dataclass
class LLMModel:
    id: str
    name: str
    provider: str
    description: str
    cost_per_message: int
    disable_thinking: bool = False
    supports_vision: bool = False


MODELS: Dict[str, LLMModel] = {
    "gemini-2.5-flash-lite": LLMModel(
        id="gemini-2.5-flash-lite",
        name="Gemini 2.5 Flash Lite",
        provider="google",
        description="Fast & cheap — reads photos in chat",
        cost_per_message=1,
        supports_vision=True,
    ),
    "gemini-2.5-flash": LLMModel(
        id="gemini-2.5-flash",
        name="Gemini 2.5 Flash",
        provider="google",
        description="Smarter — reads photos in chat",
        cost_per_message=1,
        supports_vision=True,
    ),
    "qwen3-27b": LLMModel(
        id="qwen/qwen3.6-27b",
        name="Qwen3.6 27B",
        provider="groq",
        description="Alibaba model (fast & smart)",
        cost_per_message=1,
        disable_thinking=True,
    ),
    "qwen3.8-27b": LLMModel(
        id="qwen/qwen3.8-27b",
        name="Qwen3.8 27B",
        provider="groq",
        description="Latest Alibaba model (smarter & faster)",
        cost_per_message=1,
        disable_thinking=True,
    ),
    "compound": LLMModel(
        id="groq/compound",
        name="Groq Compound",
        provider="groq",
        description="Groq's flagship compound model",
        cost_per_message=1,
        disable_thinking=True,
    ),
    "compound-mini": LLMModel(
        id="groq/compound-mini",
        name="Groq Compound Mini",
        provider="groq",
        description="Fast compact model by Groq",
        cost_per_message=1,
        disable_thinking=True,
    ),
    "gpt-oss-20b": LLMModel(
        id="openai/gpt-oss-20b",
        name="ChatGPT OSS 20B (Free)",
        provider="groq",
        description="OpenAI open model — fast, free via Groq",
        cost_per_message=1,
        disable_thinking=True,
    ),
    "gpt-oss-120b": LLMModel(
        id="openai/gpt-oss-120b",
        name="ChatGPT OSS 120B (Free)",
        provider="groq",
        description="OpenAI flagship open model — free via Groq",
        cost_per_message=1,
        disable_thinking=True,
    ),
}

DEFAULT_MODEL = "gpt-oss-120b"
DEFAULT_VISION_MODEL_KEY = "gemini-2.5-flash-lite"
MODEL_KEY_ALIASES: Dict[str, str] = {
    "gemini-2.0-flash": "gemini-2.5-flash-lite",
    # Models removed from Groq (Enterprise-only or deprecated) → remap to default
    "llama-3.3-70b": DEFAULT_MODEL,
    "llama-3.1-8b": DEFAULT_MODEL,
    "qwen3-32b": DEFAULT_MODEL,
    "llama-4-scout": DEFAULT_MODEL,
    # DeepSeek removed (balance=0 on all backends)
    "deepseek-v3": DEFAULT_MODEL,
    "deepseek-r1": DEFAULT_MODEL,
}
DEFAULT_VISION_PROMPT = "What is shown in this image? Describe it in detail."


def resolve_model_key(model_key: str) -> str:
    """Map legacy keys to current model ids."""
    model_key = MODEL_KEY_ALIASES.get(model_key, model_key)
    if model_key in MODELS:
        return model_key
    return DEFAULT_MODEL


@dataclass
class ImageModel:
    id: str
    name: str
    provider: str
    description: str
    cost_per_image: int


IMAGE_MODELS: Dict[str, ImageModel] = {
    "gemini-image": ImageModel(
        id="google/gemini-2.5-flash-image",
        name="Gemini Image",
        provider="openrouter",
        description="Google Gemini — high quality",
        cost_per_image=3,
    ),
    "flux-klein": ImageModel(
        id="black-forest-labs/flux.2-klein-4b",
        name="Flux Klein",
        provider="openrouter",
        description="Fast Flux model by Black Forest Labs",
        cost_per_image=3,
    ),
    "flux-free": ImageModel(
        id="flux",
        name="Flux (Free)",
        provider="pollinations",
        description="Free generation, good quality",
        cost_per_image=0,
    ),
    "turbo-free": ImageModel(
        id="zimage",
        name="Turbo (Free)",
        provider="pollinations",
        description="Fast generation (Z-Image Turbo)",
        cost_per_image=0,
    ),
}

DEFAULT_IMAGE_MODEL = "flux-free"
IMAGE_MAX_TOKENS = 1024
IMAGE_WIDTH = 1024
IMAGE_HEIGHT = 1024


@dataclass
class MusicModel:
    id: str
    name: str
    provider: str
    description: str
    cost_per_track: int
    duration_seconds: int = 30


MUSIC_MODELS: Dict[str, MusicModel] = {
    "elevenmusic-free": MusicModel(
        id="elevenmusic",
        name="Music Free",
        provider="pollinations",
        description="Short AI music track",
        cost_per_track=0,
        duration_seconds=30,
    ),
    "acestep": MusicModel(
        id="acestep",
        name="ACE-Step",
        provider="pollinations",
        description="Longer music generation",
        cost_per_track=2,
        duration_seconds=60,
    ),
}

DEFAULT_MUSIC_MODEL = "elevenmusic-free"

# False: music via Pollinations requires paid pollen (no free API yet)
MUSIC_FEATURE_ENABLED = False

# False: hide payments, credits, referrals — bot is free for everyone
MONETIZATION_ENABLED: bool = os.getenv("MONETIZATION_ENABLED", "false").lower() in ("1", "true", "yes")

# Subscription
SUBSCRIPTION_PRICE_STARS = 299   # price in Telegram Stars
SUBSCRIPTION_DAYS = 30           # duration in days
PREMIUM_BOT_USERNAME = "PremiumBot"
# Opens PremiumBot stars purchase UI inline (no chat switch).
PREMIUM_BOT_STARS_URL = f"https://t.me/{PREMIUM_BOT_USERNAME}?start=stars"
# Opens native stars top-up sheet with required balance hint.
STARS_TOPUP_URL = f"tg://stars_topup?balance={SUBSCRIPTION_PRICE_STARS}"

# Flood protection
RATE_LIMIT_MESSAGES = 5     # max messages
RATE_LIMIT_WINDOW = 60      # per N seconds

# Free requests
FREE_CREDITS_ON_START = 5       # on registration
DAILY_FREE_CREDITS = 2          # every day
REFERRAL_BONUS_CREDITS = 5      # per referral (was 3 — stronger viral incentive)

# Login streak: extra daily bonus after N consecutive days
STREAK_BONUS_START = 3          # bonus starts on day 3
STREAK_BONUS_MAX = 5            # max extra requests per day from streak

# Referral milestones: (friends invited, reward_type, amount, label)
# reward_type: "credits" | "days" (subscription days)
REFERRAL_MILESTONES = [
    (3, "credits", 15, "+15 bonus requests"),
    (10, "days", 3, "3 days unlimited"),
    (25, "days", 7, "7 days unlimited"),
    (50, "days", 30, "1 month unlimited"),
]

# Viral: append to generated image captions (use {bot_username} placeholder)
IMAGE_VIRAL_FOOTER = "\n\n✨ Free AI art → @{bot_username}"

# Dialog context
MAX_CONTEXT_MESSAGES = 30
MAX_CONTEXT_CHARS = 14000

CHAT_SYSTEM_PROMPT = (
    "You are a helpful AI assistant in a Telegram bot.\n\n"
    "Memory and consistency:\n"
    "- Remember ALL facts, names, numbers, places, and details the user mentioned earlier.\n"
    "- Before answering, check your reply against what was already established in the chat.\n"
    "- If the user points out a mistake, do NOT only agree (e.g. \"you are right\"). "
    "Briefly acknowledge the error and give the corrected answer or rewritten text.\n\n"
    "Creative writing (stories, fairy tales, poems):\n"
    "- Keep character names, relationships, and plot facts consistent with earlier messages.\n"
    "- Write with a clear structure, emotions, and vivid concrete details.\n"
    "- When continuing a story, use the facts already established — do not contradict them.\n\n"
    "Reply in the same language the user uses."
)

# Config from .env
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
XAI_API_KEY: str = os.getenv("XAI_API_KEY", "")
ADMIN_ID: int = int(os.getenv("ADMIN_ID", "0"))
OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_PROBE_INTERVAL: int = int(os.getenv("OPENROUTER_PROBE_INTERVAL", "1800"))
DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "")
POLLINATIONS_API_KEY: str = os.getenv("POLLINATIONS_API_KEY", "")
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///bot.db")

# LLM gateway (DE VPS) — internal API for MAX bot on RU VPS
GATEWAY_INTERNAL_KEY: str = os.getenv("GATEWAY_INTERNAL_KEY", "")
GATEWAY_HOST: str = os.getenv("GATEWAY_HOST", "0.0.0.0")
GATEWAY_PORT: int = int(os.getenv("GATEWAY_PORT", "8787"))

# MAX messenger bot (RU VPS)
MAX_BOT_TOKEN: str = os.getenv("MAX_BOT_TOKEN", "")
MAX_API_URL: str = os.getenv("MAX_API_URL", "https://platform-api2.max.ru")
MAX_WEBHOOK_SECRET: str = os.getenv("MAX_WEBHOOK_SECRET", "")
MAX_WEBHOOK_URL: str = os.getenv("MAX_WEBHOOK_URL", "")
MAX_BOT_PORT: int = int(os.getenv("MAX_BOT_PORT", "8090"))
MAX_ADMIN_ID: int = int(os.getenv("MAX_ADMIN_ID", "0"))
LLM_GATEWAY_URL: str = os.getenv("LLM_GATEWAY_URL", "")

# Telegram help bot «Домой» (@rabota_helpbot). Отдельный токен, не путать с BOT_TOKEN.
HELP_BOT_TOKEN: str = os.getenv("HELP_BOT_TOKEN", "")
HELP_BOT_DB: str = os.getenv("HELP_BOT_DB", "help_bot.db")
HELP_REQUIRED_CHANNEL: str = os.getenv("HELP_REQUIRED_CHANNEL", "vahtovikru").strip().lstrip("@")
HELP_ADMIN_ID: int = int(os.getenv("HELP_ADMIN_ID", os.getenv("ADMIN_ID", "0")))
HELP_REPORT_HOUR_UTC: int = int(os.getenv("HELP_REPORT_HOUR_UTC", "6"))

# MAX help bot. Отдельный токен и отдельная база, чтобы не смешать людей из Telegram и MAX.
HELP_MAX_BOT_TOKEN: str = os.getenv("HELP_MAX_BOT_TOKEN", "")
HELP_MAX_API_URL: str = os.getenv("HELP_MAX_API_URL", "https://platform-api2.max.ru")
HELP_MAX_BOT_DB: str = os.getenv("HELP_MAX_BOT_DB", "help_bot_max.db")
# Канал MAX, на который нужно подписаться. Бот должен быть администратором канала.
HELP_MAX_CHANNEL: str = os.getenv("HELP_MAX_CHANNEL", "rabotavahtoi").strip().lstrip("@")
HELP_MAX_CHANNEL_ID: int = int(os.getenv("HELP_MAX_CHANNEL_ID", "-69022949288594"))

# Growth automation
DAILY_REMINDER_ENABLED: bool = os.getenv("DAILY_REMINDER_ENABLED", "true").lower() in ("1", "true", "yes")
DAILY_REMINDER_HOUR_UTC: int = int(os.getenv("DAILY_REMINDER_HOUR_UTC", "9"))
CHANNEL_POST_ENABLED: bool = os.getenv("CHANNEL_POST_ENABLED", "false").lower() in ("1", "true", "yes")
PROMO_CHANNEL_ID: str = os.getenv("PROMO_CHANNEL_ID", "").strip()  # @channel or -100...
CHANNEL_POST_INTERVAL: int = int(os.getenv("CHANNEL_POST_INTERVAL", "86400"))  # seconds, default 24h
