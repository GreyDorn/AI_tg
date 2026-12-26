"""Speech-to-text for Telegram voice messages."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

from config import GROQ_API_KEY

logger = logging.getLogger(__name__)

_local_model = None
_MAX_SECONDS = 90


def voice_too_long(duration: int | None) -> bool:
    return bool(duration and duration > _MAX_SECONDS)


async def transcribe_ogg(audio: bytes) -> str:
    if GROQ_API_KEY:
        try:
            return await _transcribe_groq(audio)
        except Exception:
            logger.exception("Groq не распознал голос, пробую локальную модель")
    return await asyncio.to_thread(_transcribe_local, audio)


async def _transcribe_groq(audio: bytes) -> str:
    from groq import AsyncGroq

    client = AsyncGroq(api_key=GROQ_API_KEY)
    try:
        result = await client.audio.transcriptions.create(
            file=("voice.ogg", audio),
            model="whisper-large-v3-turbo",
            language="ru",
            response_format="text",
            temperature=0,
        )
    finally:
        await client.close()
    text = result if isinstance(result, str) else getattr(result, "text", "")
    return (text or "").strip()


def _get_local_model():
    global _local_model
    if _local_model is None:
        from faster_whisper import WhisperModel

        _local_model = WhisperModel("small", device="cpu", compute_type="int8")
    return _local_model


def _transcribe_local(audio: bytes) -> str:
    model = _get_local_model()
    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
        tmp.write(audio)
        path = Path(tmp.name)
    try:
        segments, _info = model.transcribe(str(path), language="ru", vad_filter=True)
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        return text.strip()
    finally:
        path.unlink(missing_ok=True)
