from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

import aiohttp

from config import MAX_DOWNLOAD_BYTES, MAX_DURATION_SECONDS, TELEGRAM_FILE_LIMIT

logger = logging.getLogger(__name__)

EXTRACT_URL = "https://gendownload.com/api/extract"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
ProgressCallback = Callable[[float, str], None]
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL = 120.0


class FallbackError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json,video/mp4,audio/mpeg,*/*",
    }


def _quality_key(label: str, media_type: str) -> str:
    if media_type == "audio" or label.strip().lower() == "audio":
        return "audio"
    match = re.search(r"(\d{3,4})", label)
    return match.group(1) if match else label.strip().lower()


def _fmt_size(num: int | None) -> str:
    if not num or num <= 0:
        return ""
    mb = num / (1024 * 1024)
    if mb >= 10:
        return f" · ~{mb:.0f} МБ"
    return f" · ~{mb:.1f} МБ"


async def extract_youtube(url: str) -> dict[str, Any]:
    cached = _CACHE.get(url)
    if cached and time.monotonic() - cached[0] < _CACHE_TTL:
        return cached[1]

    timeout = aiohttp.ClientTimeout(total=45)
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=_headers()) as session:
            async with session.post(EXTRACT_URL, json={"url": url}) as response:
                if response.status >= 400:
                    logger.info("YouTube fallback extract HTTP %s", response.status)
                    raise FallbackError("youtube_blocked")
                data = await response.json(content_type=None)
    except FallbackError:
        raise
    except Exception as exc:
        logger.info("YouTube fallback extract failed: %s", exc)
        raise FallbackError("youtube_blocked") from exc

    if not isinstance(data, dict) or not data.get("formats"):
        raise FallbackError("unsupported")

    duration = data.get("duration")
    try:
        duration_int = int(duration) if duration else None
    except (TypeError, ValueError):
        duration_int = None
    if duration_int and duration_int > MAX_DURATION_SECONDS:
        raise FallbackError("too_long")
    _CACHE[url] = (time.monotonic(), data)
    return data


def build_fallback_qualities(data: dict[str, Any]) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in data.get("formats") or []:
        media_type = str(item.get("type") or "video")
        label = str(item.get("label") or "")
        key = _quality_key(label, media_type)
        if key in seen:
            continue
        seen.add(key)
        filesize = item.get("filesize")
        try:
            size = int(filesize) if filesize else None
        except (TypeError, ValueError):
            size = None
        # Размер от сервиса часто приблизительный, поэтому кнопку не прячем.
        if size and size > MAX_DOWNLOAD_BYTES:
            size = None
        height = int(key) if key.isdigit() else None
        if media_type == "audio" or key == "audio":
            options.append(
                {
                    "key": "audio",
                    "label": f"audio{_fmt_size(size)}",
                    "kind": "audio",
                    "filesize": size,
                    "height": None,
                }
            )
        else:
            pretty = f"{height}p" if height else label
            text = f"{pretty}{_fmt_size(size)}"
            if size and size > TELEGRAM_FILE_LIMIT:
                text += " · большой файл"
            options.append(
                {
                    "key": key,
                    "label": text,
                    "kind": "video",
                    "filesize": size,
                    "height": height,
                }
            )
    options.sort(key=lambda item: (item["kind"] != "video", -(item["height"] or 0)))
    return options


async def download_youtube_format(
    url: str,
    quality_key: str,
    workdir: Path,
    progress: ProgressCallback | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    last_error: Exception | None = None
    for attempt in range(2):
        if attempt:
            _CACHE.pop(url, None)
        data = await extract_youtube(url)
        chosen = None
        for item in data.get("formats") or []:
            key = _quality_key(str(item.get("label") or ""), str(item.get("type") or "video"))
            if key == quality_key:
                chosen = item
                break
        if chosen is None or not chosen.get("url"):
            raise FallbackError("failed")

        ext = str(chosen.get("ext") or ("mp3" if quality_key == "audio" else "mp4"))
        target = workdir / f"youtube.{ext}"
        timeout = aiohttp.ClientTimeout(total=300, sock_connect=20, sock_read=120)
        cancel_flag = cancelled or (lambda: False)
        try:
            async with aiohttp.ClientSession(timeout=timeout, headers=_headers()) as session:
                async with session.get(str(chosen["url"])) as response:
                    if response.status >= 400:
                        raise FallbackError("failed")
                    total = int(response.headers.get("Content-Length") or 0)
                    if total and total > MAX_DOWNLOAD_BYTES:
                        raise FallbackError("too_large")
                    downloaded = 0
                    last_percent = -1
                    with target.open("wb") as handle:
                        async for chunk in response.content.iter_chunked(64 * 1024):
                            if cancel_flag():
                                raise FallbackError("cancelled")
                            handle.write(chunk)
                            downloaded += len(chunk)
                            if downloaded > MAX_DOWNLOAD_BYTES:
                                raise FallbackError("too_large")
                            if progress and total:
                                percent = int(downloaded * 100 / total)
                                if percent >= last_percent + 5 or percent == 100:
                                    last_percent = percent
                                    progress(float(percent), "download")
            last_error = None
            break
        except FallbackError:
            raise
        except Exception as exc:
            last_error = exc
            logger.info("YouTube fallback download attempt %s failed: %s", attempt + 1, exc)
            target.unlink(missing_ok=True)
    if last_error is not None:
        raise FallbackError("failed") from last_error

    if not target.exists() or target.stat().st_size == 0:
        raise FallbackError("failed")
    if progress:
        progress(100.0, "download")
    return target
