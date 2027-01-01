from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadError as YtdlpDownloadError
from yt_dlp.utils import ExtractorError

from bot.services.urls import detect_platform
from bot.services.youtube_fallback import (
    FallbackError,
    build_fallback_qualities,
    download_youtube_format,
    extract_youtube,
)
from config import (
    COOKIES_FILE,
    DOWNLOAD_DIR,
    MAX_DOWNLOAD_BYTES,
    MAX_DURATION_SECONDS,
    MAX_GALLERY_ITEMS,
    PROXY_URL,
    TELEGRAM_FILE_LIMIT,
    YOUTUBE_EXTRACT_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class _QuietYtdlpLogger:
    def debug(self, msg: str) -> None:
        return

    def info(self, msg: str) -> None:
        return

    def warning(self, msg: str) -> None:
        logger.debug("yt-dlp warning: %s", msg)

    def error(self, msg: str) -> None:
        logger.info("yt-dlp: %s", msg)


_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ytdlp")
_SAFE_NAME = re.compile(r"[^\w\-. ]+", re.UNICODE)

ProgressCallback = Callable[[float, str], None]


class MediaError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class QualityOption:
    key: str
    label: str
    format_selector: str
    kind: str
    filesize: int | None = None
    height: int | None = None
    backend: str = "ytdlp"
    direct_url: str | None = None
    http_headers: dict[str, str] = field(default_factory=dict)
    fast: bool = False


@dataclass
class GalleryItem:
    url: str
    kind: str
    title: str


@dataclass
class MediaInfo:
    url: str
    title: str
    platform: str
    duration: int | None
    media_type: str
    qualities: list[QualityOption] = field(default_factory=list)
    gallery: list[GalleryItem] = field(default_factory=list)
    thumbnail: str | None = None
    backend: str = "ytdlp"


@dataclass
class DownloadResult:
    path: Path
    kind: str
    title: str
    duration: int | None
    width: int | None
    height: int | None
    filesize: int
    workdir: Path


def _deno_path() -> str | None:
    home_deno = Path.home() / ".deno" / "bin" / "deno"
    if home_deno.exists():
        return str(home_deno)
    found = shutil.which("deno")
    return found


def _base_opts(*, impersonate: bool = False) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": False,
        "socket_timeout": 15,
        "retries": 2,
        "fragment_retries": 2,
        "concurrent_fragment_downloads": 8,
        "extractor_retries": 1,
        "overwrites": True,
        "restrictfilenames": True,
        "windowsfilenames": True,
        "nocheckcertificate": False,
        "ignoreerrors": False,
        "max_filesize": MAX_DOWNLOAD_BYTES,
        "logger": _QuietYtdlpLogger(),
    }
    deno = _deno_path()
    if deno:
        opts["js_runtimes"] = {"deno": {"path": deno}}
    if COOKIES_FILE and Path(COOKIES_FILE).is_file():
        opts["cookiefile"] = COOKIES_FILE
    if PROXY_URL:
        opts["proxy"] = PROXY_URL
    if impersonate:
        try:
            from yt_dlp.networking.impersonate import ImpersonateTarget

            opts["impersonate"] = ImpersonateTarget.from_str("chrome")
        except Exception:
            logger.debug("Impersonate is unavailable", exc_info=True)
    return opts


def _map_error(exc: Exception) -> MediaError:
    text = str(exc).lower()
    if "sign in to confirm" in text or "not a bot" in text:
        return MediaError("youtube_blocked")
    if "login" in text or "private" in text or "cookies" in text or "only available" in text:
        return MediaError("private")
    if "playlist" in text:
        return MediaError("playlist")
    if "live" in text:
        return MediaError("live")
    if "unsupported url" in text or "no video" in text:
        return MediaError("unsupported")
    return MediaError("failed")


def _clean_title(title: str | None) -> str:
    value = (title or "media").strip() or "media"
    value = _SAFE_NAME.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:80] or "media"


def _fmt_size(num: int | None) -> str:
    if not num or num <= 0:
        return ""
    mb = num / (1024 * 1024)
    if mb >= 10:
        return f" · ~{mb:.0f} МБ"
    return f" · ~{mb:.1f} МБ"


def _has_video(fmt: dict[str, Any]) -> bool:
    vcodec = fmt.get("vcodec")
    return bool(vcodec and vcodec != "none")


def _has_audio(fmt: dict[str, Any]) -> bool:
    acodec = fmt.get("acodec")
    return bool(acodec and acodec != "none")


def _is_h264(fmt: dict[str, Any]) -> bool:
    vcodec = str(fmt.get("vcodec") or "").lower()
    return vcodec.startswith(("avc", "h264"))


def _attach_direct(option: QualityOption, fmt: dict[str, Any] | None) -> QualityOption:
    if not fmt:
        return option
    protocol = str(fmt.get("protocol") or "https")
    media_url = fmt.get("url")
    if media_url and protocol in {"http", "https"} and "+" not in option.format_selector:
        option.direct_url = str(media_url)
        headers = fmt.get("http_headers") or {}
        option.http_headers = {str(key): str(value) for key, value in headers.items()}
    option.fast = _is_progressive(fmt) and (_is_h264(fmt) or not fmt.get("vcodec"))
    return option


def pick_auto_quality(qualities: list[QualityOption]) -> QualityOption | None:
    """Для быстрой отправки берём готовый ролик, иначе лучшее видео без долгой склейки."""
    videos = [item for item in qualities if item.kind == "video"]
    ready = next((item for item in videos if item.key == "ready"), None)
    if ready:
        return ready
    fast = [item for item in videos if item.fast]
    if fast:
        return fast[0]
    if videos:
        return videos[0]
    audio = [item for item in qualities if item.kind == "audio"]
    return audio[0] if audio else None


def _is_progressive(fmt: dict[str, Any]) -> bool:
    """Готовый файл, где видео и звук уже лежат вместе."""
    protocol = str(fmt.get("protocol") or "https")
    if protocol not in {"https", "http"}:
        return False
    vcodec = fmt.get("vcodec")
    acodec = fmt.get("acodec")
    if vcodec == "none" or acodec == "none":
        return False
    if vcodec and acodec:
        return True
    # Instagram часто отдаёт готовый mp4 без указания кодека.
    return vcodec is None and acodec is None and str(fmt.get("ext") or "").lower() == "mp4"


def _quality_px(fmt: dict[str, Any]) -> int | None:
    width = fmt.get("width")
    height = fmt.get("height")
    try:
        if width and height:
            return min(int(width), int(height))
        if height:
            return int(height)
        if width:
            return int(width)
    except (TypeError, ValueError):
        return None
    return None


def _filesize(fmt: dict[str, Any], duration: int | None) -> int | None:
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if value:
            try:
                return int(value)
            except (TypeError, ValueError):
                pass
    tbr = fmt.get("tbr")
    if tbr and duration:
        try:
            return int(float(tbr) * 1000 / 8 * duration)
        except (TypeError, ValueError):
            return None
    return None


def _too_big_for_telegram(size: int | None) -> bool:
    return bool(size and size > TELEGRAM_FILE_LIMIT)


def _combined_size(
    video: dict[str, Any],
    audio: dict[str, Any] | None,
    duration: int | None,
) -> int | None:
    size = _filesize(video, duration)
    if _has_audio(video) or audio is None:
        return size
    audio_size = _filesize(audio, duration)
    if size and audio_size:
        return size + audio_size
    return size


def _pick_video_for_telegram(
    formats: list[dict[str, Any]],
    audio: dict[str, Any] | None,
    duration: int | None,
) -> dict[str, Any] | None:
    fitting: list[dict[str, Any]] = []
    for fmt in formats:
        size = _combined_size(fmt, audio, duration)
        if not _too_big_for_telegram(size):
            fitting.append(fmt)
    if not fitting:
        return None

    def score(fmt: dict[str, Any]) -> tuple[int, int, int, float, int]:
        known = 1 if fmt.get("filesize") or fmt.get("filesize_approx") else 0
        h264, tbr, size = _video_score(fmt)
        protocol = str(fmt.get("protocol") or "")
        https = 1 if protocol in {"https", "http"} else 0
        return (known, h264, https, tbr, size)

    return max(fitting, key=score)


def _video_score(fmt: dict[str, Any]) -> tuple[int, float, int]:
    vcodec = str(fmt.get("vcodec") or "").lower()
    h264 = 1 if vcodec.startswith(("avc", "h264")) else 0
    tbr = float(fmt.get("tbr") or 0)
    size = int(fmt.get("filesize") or fmt.get("filesize_approx") or 0)
    return (h264, tbr, size)


def _audio_score(fmt: dict[str, Any]) -> tuple[int, int, float, float]:
    acodec = str(fmt.get("acodec") or "").lower()
    aac = 1 if ("mp4a" in acodec or "aac" in acodec) else 0
    abr = float(fmt.get("abr") or fmt.get("tbr") or 0)
    # Обычные ~128 кбит/с, иначе тяжёлая дорожка съедает лимит Telegram в 50 МБ.
    reasonable = 1 if 0 < abr <= 160 else 0
    closeness = -abs(abr - 128) if abr else -999.0
    return (aac, reasonable, closeness, abr)


def _is_image_entry(info: dict[str, Any]) -> bool:
    ext = str(info.get("ext") or "").lower()
    if ext in {"jpg", "jpeg", "png", "webp", "gif"}:
        return True
    formats = info.get("formats") or []
    if formats:
        return not any(_has_video(fmt) or _has_audio(fmt) for fmt in formats)
    vcodec = info.get("vcodec")
    acodec = info.get("acodec")
    if vcodec == "none" and acodec in {None, "none"} and not info.get("duration"):
        return True
    return False


def _pick_best_audio(
    formats: list[dict[str, Any]],
    duration: int | None = None,
) -> dict[str, Any] | None:
    audio_only = [fmt for fmt in formats if _has_audio(fmt) and not _has_video(fmt)]
    pool = audio_only or [fmt for fmt in formats if _has_audio(fmt)]
    fitting = [fmt for fmt in pool if not _too_big_for_telegram(_filesize(fmt, duration))]
    pool = fitting or pool
    if not pool:
        return None
    return max(pool, key=_audio_score)


def _build_qualities(info: dict[str, Any]) -> list[QualityOption]:
    formats = [fmt for fmt in (info.get("formats") or []) if fmt.get("format_id")]
    duration = info.get("duration")
    try:
        duration_int = int(duration) if duration else None
    except (TypeError, ValueError):
        duration_int = None

    video_formats = [fmt for fmt in formats if _has_video(fmt)]
    best_audio = _pick_best_audio(formats, duration_int)
    grouped: dict[int, list[dict[str, Any]]] = {}
    unknown_video: list[dict[str, Any]] = []

    for fmt in video_formats:
        px = _quality_px(fmt)
        if px:
            grouped.setdefault(px, []).append(fmt)
        else:
            unknown_video.append(fmt)

    options: list[QualityOption] = []
    # Сначала отбрасываем качество, которое не влезет в Telegram, и только потом берём до 6 кнопок.
    for px in sorted(grouped.keys(), reverse=True):
        best_video = _pick_video_for_telegram(grouped[px], best_audio, duration_int)
        if best_video is None:
            continue
        video_id = str(best_video["format_id"])
        size = _combined_size(best_video, best_audio, duration_int)
        if _has_audio(best_video):
            selector = video_id
        elif best_audio:
            selector = f"{video_id}+{best_audio['format_id']}"
        else:
            selector = f"{video_id}+bestaudio/best"
        options.append(
            _attach_direct(
                QualityOption(
                    key=str(px),
                    label=f"{px}p{_fmt_size(size)}",
                    format_selector=selector,
                    kind="video",
                    filesize=size,
                    height=px,
                ),
                best_video if "+" not in selector else None,
            )
        )
        if len(options) >= 6:
            break

    if not options and not grouped:
        best = (
            _pick_video_for_telegram(unknown_video, best_audio, duration_int)
            if unknown_video
            else None
        )
        if best:
            selector = str(best["format_id"])
            if not _has_audio(best):
                selector = f"{selector}+bestaudio/best"
            size = _combined_size(best, best_audio, duration_int)
            options.append(
                _attach_direct(
                    QualityOption(
                        key="best",
                        label=f"Лучшее качество{_fmt_size(size)}",
                        format_selector=selector,
                        kind="video",
                        filesize=size,
                    ),
                    best if "+" not in selector else None,
                )
            )
        elif not unknown_video and (info.get("url") or formats):
            options.append(
                QualityOption(
                    key="best",
                    label="Лучшее качество",
                    format_selector="best",
                    kind="video",
                    filesize=None,
                )
            )

    # Готовый mp4 без высоты: его можно сразу отдать в Telegram, без долгой перекодировки.
    progressive = [
        fmt
        for fmt in formats
        if _is_progressive(fmt) and not _quality_px(fmt)
    ]
    if progressive:
        best_ready = progressive[0]
        size = _filesize(best_ready, duration_int)
        if not _too_big_for_telegram(size):
            options.insert(
                0,
                _attach_direct(
                    QualityOption(
                        key="ready",
                        label=f"ready{_fmt_size(size)}",
                        format_selector=str(best_ready["format_id"]),
                        kind="video",
                        filesize=size,
                    ),
                    best_ready,
                ),
            )

    audio_size = _filesize(best_audio, duration_int) if best_audio else None
    if options and not _too_big_for_telegram(audio_size):
        options.append(
            _attach_direct(
                QualityOption(
                    key="audio",
                    label=f"audio{_fmt_size(audio_size)}",
                    format_selector=str(best_audio["format_id"]) if best_audio else "bestaudio/best",
                    kind="audio",
                    filesize=audio_size,
                ),
                best_audio,
            )
        )
    elif not options and best_audio and not _too_big_for_telegram(audio_size):
        options.append(
            _attach_direct(
                QualityOption(
                    key="audio",
                    label=f"audio{_fmt_size(audio_size)}",
                    format_selector=str(best_audio["format_id"]),
                    kind="audio",
                    filesize=audio_size,
                ),
                best_audio,
            )
        )
    return options


def _gallery_from_playlist(info: dict[str, Any]) -> list[GalleryItem]:
    items: list[GalleryItem] = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        url = entry.get("webpage_url") or entry.get("url") or entry.get("original_url")
        if not url:
            continue
        kind = "photo" if _is_image_entry(entry) else "video"
        items.append(
            GalleryItem(
                url=str(url),
                kind=kind,
                title=_clean_title(entry.get("title") or info.get("title")),
            )
        )
        if len(items) >= MAX_GALLERY_ITEMS:
            break
    return items


def _extract_sync(
    url: str,
    *,
    impersonate: bool = False,
    youtube_client: str | None = None,
) -> dict[str, Any]:
    opts = _base_opts(impersonate=impersonate)
    opts["skip_download"] = True
    if youtube_client:
        opts["extractor_args"] = {"youtube": {"player_client": [youtube_client]}}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise MediaError("unsupported")
    return ydl.sanitize_info(info)


def _normalize_info(url: str, raw: dict[str, Any]) -> MediaInfo:
    platform = detect_platform(url)
    title = _clean_title(raw.get("title") or raw.get("fulltitle"))
    duration = raw.get("duration")
    try:
        duration_int = int(duration) if duration else None
    except (TypeError, ValueError):
        duration_int = None

    if raw.get("is_live") or raw.get("live_status") in {"is_live", "is_upcoming"}:
        raise MediaError("live")
    if duration_int and duration_int > MAX_DURATION_SECONDS:
        raise MediaError("too_long")

    if raw.get("_type") == "playlist":
        entries = [entry for entry in (raw.get("entries") or []) if entry]
        gallery = _gallery_from_playlist(raw)
        extractor = str(raw.get("extractor_key") or raw.get("extractor") or "").lower()
        looks_like_post = any(
            key in extractor for key in ("instagram", "twitter", "facebook", "vk", "pinterest")
        )
        if gallery and (looks_like_post or len(entries) <= MAX_GALLERY_ITEMS):
            if len(entries) > MAX_GALLERY_ITEMS and not looks_like_post:
                raise MediaError("playlist")
            return MediaInfo(
                url=url,
                title=title,
                platform=platform,
                duration=duration_int,
                media_type="gallery",
                gallery=gallery,
                thumbnail=raw.get("thumbnail"),
            )
        if len(entries) == 1:
            return _normalize_info(url, entries[0])
        raise MediaError("playlist")

    if _is_image_entry(raw):
        image_url = raw.get("webpage_url") or raw.get("url") or url
        return MediaInfo(
            url=url,
            title=title,
            platform=platform,
            duration=None,
            media_type="gallery",
            gallery=[GalleryItem(url=str(image_url), kind="photo", title=title)],
            thumbnail=raw.get("thumbnail") or raw.get("url"),
        )

    qualities = _build_qualities(raw)
    if not qualities:
        if raw.get("formats"):
            raise MediaError("too_large")
        raise MediaError("unsupported")
    media_type = "audio" if all(item.kind == "audio" for item in qualities) else "video"
    return MediaInfo(
        url=raw.get("webpage_url") or url,
        title=title,
        platform=platform,
        duration=duration_int,
        media_type=media_type,
        qualities=qualities,
        thumbnail=raw.get("thumbnail"),
    )


def _youtube_fallback_info(url: str, data: dict[str, Any]) -> MediaInfo:
    qualities = [
        QualityOption(
            key=item["key"],
            label=item["label"],
            format_selector=item["key"],
            kind=item["kind"],
            filesize=item["filesize"],
            height=item["height"],
            backend="youtube_fallback",
            fast=item["kind"] == "video",
        )
        for item in build_fallback_qualities(data)
    ]
    if not qualities:
        raise MediaError("too_large")
    duration = data.get("duration")
    try:
        duration_int = int(duration) if duration else None
    except (TypeError, ValueError):
        duration_int = None
    return MediaInfo(
        url=url,
        title=_clean_title(data.get("title")),
        platform="YouTube",
        duration=duration_int,
        media_type="video",
        qualities=qualities,
        thumbnail=data.get("thumbnail"),
        backend="youtube_fallback",
    )


async def _extract_youtube_fallback(url: str) -> MediaInfo:
    try:
        data = await extract_youtube(url)
        return _youtube_fallback_info(url, data)
    except FallbackError as exc:
        raise MediaError(exc.code) from exc


async def _extract_with_ytdlp(
    url: str,
    *,
    impersonate: bool = False,
    youtube_client: str | None = None,
) -> MediaInfo:
    loop = asyncio.get_running_loop()
    raw = await loop.run_in_executor(
        _EXECUTOR,
        lambda: _extract_sync(url, impersonate=impersonate, youtube_client=youtube_client),
    )
    return _normalize_info(url, raw)


async def extract_media(url: str) -> MediaInfo:
    is_youtube = detect_platform(url) == "YouTube"
    try:
        if is_youtube:
            # Обычные клиенты YouTube сейчас часто отвечают проверкой «я не бот».
            # JS-проверка ролика на сервере занимает около 30 секунд, поэтому ждём дольше.
            return await asyncio.wait_for(
                _extract_with_ytdlp(url, youtube_client="web_embedded"),
                timeout=YOUTUBE_EXTRACT_TIMEOUT_SECONDS,
            )
        try:
            return await _extract_with_ytdlp(url)
        except Exception:
            logger.info("Fast extract failed for %s, retrying with browser impersonation", url)
            return await _extract_with_ytdlp(url, impersonate=True)
    except asyncio.TimeoutError as exc:
        if is_youtube:
            logger.info("YouTube extract timed out, trying fallback")
            return await _extract_youtube_fallback(url)
        raise MediaError("failed") from exc
    except MediaError as exc:
        if is_youtube and exc.code in {
            "youtube_blocked",
            "failed",
            "unsupported",
            "private",
        }:
            logger.info("yt-dlp could not open YouTube, trying fallback")
            return await _extract_youtube_fallback(url)
        raise
    except (YtdlpDownloadError, ExtractorError, OSError) as exc:
        logger.info("Extract failed for %s: %s", url, exc)
        if is_youtube:
            try:
                return await _extract_with_ytdlp(url)
            except Exception:
                return await _extract_youtube_fallback(url)
        raise _map_error(exc) from exc


def _ffprobe(path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        str(path),
    ]
    try:
        output = subprocess.check_output(cmd, stderr=subprocess.STDOUT, timeout=20)
        return json.loads(output.decode("utf-8", errors="replace"))
    except Exception:
        logger.debug("ffprobe failed for %s", path, exc_info=True)
        return {}


def _probe_media(path: Path) -> tuple[int | None, int | None, int | None, str | None, str | None]:
    data = _ffprobe(path)
    duration = None
    width = None
    height = None
    vcodec = None
    acodec = None
    fmt = data.get("format") or {}
    if fmt.get("duration"):
        try:
            duration = int(float(fmt["duration"]))
        except (TypeError, ValueError):
            duration = None
    for stream in data.get("streams") or []:
        if stream.get("codec_type") == "video" and vcodec is None:
            vcodec = stream.get("codec_name")
            width = stream.get("width")
            height = stream.get("height")
        elif stream.get("codec_type") == "audio" and acodec is None:
            acodec = stream.get("codec_name")
    return duration, width, height, vcodec, acodec


def _run_ffmpeg(args: list[str]) -> None:
    subprocess.check_call(
        ["ffmpeg", "-y", *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=300,
    )


def _extract_mp3(path: Path, workdir: Path) -> Path:
    _, _, _, _, acodec = _probe_media(path)
    if not acodec:
        raise MediaError("no_audio")
    target = workdir / "audio.mp3"
    try:
        _run_ffmpeg(
            [
                "-i",
                str(path),
                "-vn",
                "-acodec",
                "libmp3lame",
                "-b:a",
                "192k",
                str(target),
            ]
        )
    except Exception as exc:
        raise MediaError("no_audio") from exc
    if not target.exists() or target.stat().st_size == 0:
        raise MediaError("no_audio")
    return target


def _ensure_telegram_video(path: Path, workdir: Path) -> Path:
    duration, width, height, vcodec, acodec = _probe_media(path)
    suffix = path.suffix.lower()
    compatible = (
        suffix == ".mp4"
        and (vcodec in {None, "h264"})
        and (acodec in {None, "aac", "mp3"})
    )
    target = workdir / "telegram.mp4"
    if compatible and suffix == ".mp4":
        # Файл уже подходит Telegram, повторная сборка только замедляет отправку.
        return path
    if compatible:
        try:
            _run_ffmpeg(["-i", str(path), "-c", "copy", "-movflags", "+faststart", str(target)])
            if target.exists() and target.stat().st_size > 0:
                return target
        except Exception:
            logger.debug("Remux failed, will transcode", exc_info=True)

    _run_ffmpeg(
        [
            "-i",
            str(path),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-threads",
            "2",
            "-movflags",
            "+faststart",
            "-pix_fmt",
            "yuv420p",
            str(target),
        ]
    )
    return target


def _find_downloaded_file(workdir: Path) -> Path:
    files = [
        path
        for path in workdir.iterdir()
        if path.is_file() and path.suffix.lower() not in {".part", ".ytdl", ".json"}
    ]
    if not files:
        raise MediaError("failed")
    files.sort(key=lambda item: item.stat().st_size, reverse=True)
    return files[0]


def _download_sync(
    url: str,
    option: QualityOption,
    workdir: Path,
    progress: ProgressCallback | None,
    cancelled: Callable[[], bool],
) -> Path:
    last_percent = {"value": -1}

    def hook(status: dict[str, Any]) -> None:
        if cancelled():
            raise MediaError("cancelled")
        if status.get("status") != "downloading" or progress is None:
            return
        total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        downloaded = status.get("downloaded_bytes") or 0
        percent = int(downloaded * 100 / total) if total else 0
        if percent >= last_percent["value"] + 5 or percent == 100:
            last_percent["value"] = percent
            progress(float(percent), "download")

    opts = _base_opts(impersonate=True)
    opts.update(
        {
            "format": option.format_selector,
            "outtmpl": str(workdir / "%(id)s.%(ext)s"),
            "progress_hooks": [hook],
            "noprogress": True,
        }
    )
    if detect_platform(url) == "YouTube":
        opts["extractor_args"] = {"youtube": {"player_client": ["web_embedded"]}}
    if option.kind == "video":
        opts["merge_output_format"] = "mp4"
    else:
        # Берём лучший доступный поток: у части сайтов отдельной аудиодорожки нет
        opts["format"] = "bestaudio/best"

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    return _find_downloaded_file(workdir)


def _download_direct_url(
    media_url: str,
    headers: dict[str, str],
    workdir: Path,
    cancelled: Callable[[], bool],
) -> Path:
    from curl_cffi import requests

    target = workdir / "source.mp4"
    response = requests.get(
        media_url,
        headers=headers or None,
        impersonate="chrome",
        timeout=60,
        stream=True,
    )
    try:
        if response.status_code >= 400:
            raise MediaError("failed")
        downloaded = 0
        with target.open("wb") as handle:
            for chunk in response.iter_content(256 * 1024):
                if cancelled():
                    raise MediaError("cancelled")
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                if downloaded > MAX_DOWNLOAD_BYTES:
                    raise MediaError("too_large")
    finally:
        response.close()
    if not target.exists() or target.stat().st_size == 0:
        raise MediaError("failed")
    return target


def _download_direct_file(url: str, workdir: Path, kind: str) -> Path:
    opts = _base_opts()
    opts.update(
        {
            "outtmpl": str(workdir / "%(id)s.%(ext)s"),
            "skip_download": False,
        }
    )
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    path = _find_downloaded_file(workdir)
    if kind == "photo" and path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
        # Иногда Instagram отдаёт превью как видео без звука — оставляем исходный файл.
        return path
    return path


async def download_quality(
    url: str,
    option: QualityOption,
    title: str,
    progress: ProgressCallback | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> DownloadResult:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="job_", dir=DOWNLOAD_DIR))
    cancel_flag = cancelled or (lambda: False)
    loop = asyncio.get_running_loop()
    try:
        if option.backend == "youtube_fallback":
            try:
                raw_path = await download_youtube_format(
                    url,
                    option.key,
                    workdir,
                    progress=progress,
                    cancelled=cancel_flag,
                )
            except FallbackError as exc:
                raise MediaError(exc.code) from exc
        elif option.direct_url:
            try:
                raw_path = await loop.run_in_executor(
                    _EXECUTOR,
                    _download_direct_url,
                    option.direct_url,
                    option.http_headers,
                    workdir,
                    cancel_flag,
                )
            except MediaError as exc:
                if exc.code in {"cancelled", "too_large"}:
                    raise
                logger.info("Direct download failed, using yt-dlp for %s", url)
                raw_path = await loop.run_in_executor(
                    _EXECUTOR,
                    _download_sync,
                    url,
                    option,
                    workdir,
                    progress,
                    cancel_flag,
                )
            except Exception:
                logger.info("Direct download failed, using yt-dlp for %s", url)
                raw_path = await loop.run_in_executor(
                    _EXECUTOR,
                    _download_sync,
                    url,
                    option,
                    workdir,
                    progress,
                    cancel_flag,
                )
        else:
            raw_path = await loop.run_in_executor(
                _EXECUTOR,
                _download_sync,
                url,
                option,
                workdir,
                progress,
                cancel_flag,
            )
        if cancel_flag():
            raise MediaError("cancelled")

        if option.kind == "audio":
            if raw_path.suffix.lower() == ".mp3":
                final_path = raw_path
            else:
                final_path = await loop.run_in_executor(
                    _EXECUTOR, _extract_mp3, raw_path, workdir
                )
            kind = "audio"
        else:
            if progress:
                progress(100.0, "convert")
            final_path = await loop.run_in_executor(
                _EXECUTOR, _ensure_telegram_video, raw_path, workdir
            )
            kind = "video"

        size = final_path.stat().st_size
        if size > TELEGRAM_FILE_LIMIT:
            raise MediaError("too_large")

        # Размеры не обязательны для отправки, а лишний ffprobe только добавляет ожидание.
        duration = width = height = None
        return DownloadResult(
            path=final_path,
            kind=kind,
            title=title,
            duration=duration,
            width=width,
            height=height,
            filesize=size,
            workdir=workdir,
        )
    except MediaError:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        logger.info("Download failed for %s: %s", url, exc)
        raise _map_error(exc) from exc


async def download_gallery_item(item: GalleryItem) -> DownloadResult:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="gal_", dir=DOWNLOAD_DIR))
    loop = asyncio.get_running_loop()
    try:
        path = await loop.run_in_executor(
            _EXECUTOR, _download_direct_file, item.url, workdir, item.kind
        )
        size = path.stat().st_size
        if size > TELEGRAM_FILE_LIMIT:
            raise MediaError("too_large")
        duration, width, height, vcodec, _ = _probe_media(path)
        kind = item.kind
        if vcodec and path.suffix.lower() in {".mp4", ".webm", ".mkv", ".mov"}:
            kind = "video"
            path = await loop.run_in_executor(_EXECUTOR, _ensure_telegram_video, path, workdir)
            size = path.stat().st_size
            if size > TELEGRAM_FILE_LIMIT:
                raise MediaError("too_large")
            duration, width, height, _, _ = _probe_media(path)
        elif path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            kind = "photo"
        return DownloadResult(
            path=path,
            kind=kind,
            title=item.title,
            duration=duration,
            width=width,
            height=height,
            filesize=size,
            workdir=workdir,
        )
    except MediaError:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        raise _map_error(exc) from exc


def cleanup_result(result: DownloadResult | None) -> None:
    if result is None:
        return
    shutil.rmtree(result.workdir, ignore_errors=True)


def cleanup_old_downloads(max_age_seconds: int = 3600) -> None:
    if not DOWNLOAD_DIR.exists():
        return
    import time

    current = time.time()
    for path in DOWNLOAD_DIR.iterdir():
        try:
            if current - path.stat().st_mtime > max_age_seconds:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
        except OSError:
            continue
