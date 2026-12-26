from __future__ import annotations

import asyncio
import html
import logging
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, InputMediaVideo, Message

from bot.i18n import t
from bot.keyboards.main import gallery_keyboard, quality_keyboard
from bot.services.downloader import (
    DownloadResult,
    MediaError,
    QualityOption,
    cleanup_result,
    download_gallery_item,
    download_quality,
    extract_media,
)
from bot.services.jobs import jobs
from bot.services.urls import BadUrlError, assert_public_url, extract_url, normalize_media_url
from config import MAX_CONCURRENT_DOWNLOADS
from db.database import db

router = Router()
logger = logging.getLogger(__name__)
download_slots = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)


def _format_duration(seconds: int | None) -> str:
    if not seconds:
        return "—"
    minutes, sec = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{sec:02d}"
    return f"{minutes}:{sec:02d}"


def _progress_bar(percent: int) -> str:
    filled = max(0, min(10, percent // 10))
    return "▓" * filled + "░" * (10 - filled)


def _error_text(code: str, lang: str) -> str:
    mapping = {
        "bad_url": "bad_url",
        "too_large": "too_large",
        "too_long": "too_long",
        "live": "live",
        "playlist": "playlist",
        "private": "private",
        "youtube_blocked": "youtube_blocked",
        "unsupported": "unsupported",
        "cancelled": "cancelled",
        "failed": "failed",
        "no_audio": "no_audio",
    }
    return t(mapping.get(code, "failed"), lang)


async def _safe_edit(message: Message, text: str, **kwargs: Any) -> None:
    try:
        await message.edit_text(text, **kwargs)
    except Exception:
        logger.debug("Could not edit status message", exc_info=True)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, lang: str = "ru") -> None:
    if not message.from_user:
        return
    jobs.cancel_user(message.from_user.id)
    jobs.mark_free(message.from_user.id)
    await message.answer(t("cancelled", lang))


@router.message(F.text | F.caption)
async def on_link(message: Message, lang: str = "ru") -> None:
    if not message.from_user:
        return
    text = message.text or message.caption
    if text and text.startswith("/"):
        return
    if text in {"Как пользоваться", "How to use"}:
        return

    url = extract_url(text)
    if not url:
        await message.answer(t("need_link", lang))
        return

    if jobs.is_occupied(message.from_user.id):
        await message.answer(t("busy", lang))
        return

    jobs.mark_busy(message.from_user.id)
    status = await message.answer(t("looking", lang))
    try:
        await assert_public_url(url)
        info = await extract_media(url)
    except BadUrlError as exc:
        jobs.mark_free(message.from_user.id)
        await db.add_event(message.from_user.id, "download_fail", platform=None)
        await _safe_edit(status, _error_text(exc.args[0] if exc.args else "bad_url", lang))
        return
    except MediaError as exc:
        jobs.mark_free(message.from_user.id)
        await db.add_event(message.from_user.id, "download_fail")
        await _safe_edit(status, _error_text(exc.code, lang))
        return
    except Exception:
        jobs.mark_free(message.from_user.id)
        logger.exception("Unexpected extract error")
        await db.add_event(message.from_user.id, "download_fail")
        await _safe_edit(status, t("failed", lang))
        return

    hidden = await db.get_oversized_qualities(normalize_media_url(info.url))
    if hidden:
        info.qualities = [item for item in info.qualities if item.key not in hidden]
    if info.media_type != "gallery" and not info.qualities:
        jobs.mark_free(message.from_user.id)
        await db.add_event(message.from_user.id, "download_fail", platform=info.platform)
        await _safe_edit(status, t("too_large", lang))
        return

    await db.add_event(message.from_user.id, "link", platform=info.platform)
    job = jobs.create(message.from_user.id, message.chat.id, info)
    jobs.mark_free(message.from_user.id)
    title = html.escape(info.title)
    duration = _format_duration(info.duration)

    if info.media_type == "gallery":
        await _safe_edit(
            status,
            t(
                "gallery_ready",
                lang,
                title=title,
                platform=html.escape(info.platform),
                count=len(info.gallery),
            ),
            reply_markup=gallery_keyboard(job.job_id, lang),
        )
        return

    meta = ""
    if info.duration or info.platform:
        meta = t(
            "meta_line",
            lang,
            platform=html.escape(info.platform),
            duration=duration,
        )
    await _safe_edit(
        status,
        t("choose_quality", lang, title=title, meta=meta),
        reply_markup=quality_keyboard(job.job_id, info, lang),
    )


@router.callback_query(F.data.startswith("x:"))
async def cb_cancel(callback: CallbackQuery, lang: str = "ru") -> None:
    job_id = (callback.data or "").split(":")[1]
    job = jobs.get(job_id)
    if job and callback.from_user and job.user_id == callback.from_user.id:
        job.cancelled = True
        jobs.drop(job_id)
        jobs.mark_free(callback.from_user.id)
    elif callback.from_user:
        jobs.cancel_user(callback.from_user.id)
        jobs.mark_free(callback.from_user.id)
    if callback.message:
        await _safe_edit(callback.message, t("cancelled", lang))
    await callback.answer()


@router.callback_query(F.data.startswith("q:"))
async def cb_quality(callback: CallbackQuery, lang: str = "ru") -> None:
    if not callback.from_user or not callback.message:
        await callback.answer()
        return
    parts = (callback.data or "").split(":")
    if len(parts) != 3:
        await callback.answer()
        return
    _, job_id, quality_key = parts
    job = jobs.get(job_id)
    if job is None or job.user_id != callback.from_user.id:
        await callback.answer(t("expired", lang), show_alert=True)
        return
    if jobs.is_busy(callback.from_user.id):
        await callback.answer(t("busy", lang), show_alert=True)
        return

    option = next((item for item in job.info.qualities if item.key == quality_key), None)
    if option is None:
        await callback.answer(t("expired", lang), show_alert=True)
        return

    await callback.answer()
    jobs.mark_busy(callback.from_user.id)
    await db.add_event(
        callback.from_user.id,
        "quality",
        platform=job.info.platform,
        quality=option.key,
    )
    try:
        await _run_download(callback.message, job.info.url, option, job, lang)
    finally:
        jobs.mark_free(callback.from_user.id)
        jobs.drop(job_id)


@router.callback_query(F.data.startswith("g:"))
async def cb_gallery(callback: CallbackQuery, lang: str = "ru") -> None:
    if not callback.from_user or not callback.message:
        await callback.answer()
        return
    job_id = (callback.data or "").split(":")[1]
    job = jobs.get(job_id)
    if job is None or job.user_id != callback.from_user.id:
        await callback.answer(t("expired", lang), show_alert=True)
        return
    if jobs.is_busy(callback.from_user.id):
        await callback.answer(t("busy", lang), show_alert=True)
        return

    await callback.answer()
    jobs.mark_busy(callback.from_user.id)
    try:
        await _run_gallery(callback.message, job, lang)
    finally:
        jobs.mark_free(callback.from_user.id)
        jobs.drop(job_id)


async def _run_download(
    status: Message,
    url: str,
    option: QualityOption,
    job,
    lang: str,
) -> None:
    if option.key == "ready":
        quality_label = t("btn_ready", lang)
    elif option.kind == "video":
        quality_label = option.label
    else:
        quality_label = t("btn_audio", lang)
    progress_state = {"percent": 0, "stage": "download", "done": False}

    def on_progress(percent: float, stage: str) -> None:
        progress_state["percent"] = int(percent)
        progress_state["stage"] = stage

    async def watch_progress() -> None:
        last_sent = -1
        last_stage = ""
        while not progress_state["done"]:
            value = int(progress_state["percent"])
            stage = str(progress_state["stage"])
            if stage == "convert" and last_stage != "convert":
                last_stage = stage
                await _safe_edit(status, t("converting", lang))
            elif stage != "convert" and (
                value >= last_sent + 8 or (value == 100 and last_sent != 100)
            ):
                last_sent = value
                last_stage = stage
                await _safe_edit(
                    status,
                    t(
                        "downloading",
                        lang,
                        quality=html.escape(quality_label),
                        bar=_progress_bar(value),
                        percent=value,
                    ),
                )
            await asyncio.sleep(1.2)

    await _safe_edit(
        status,
        t(
            "downloading",
            lang,
            quality=html.escape(quality_label),
            bar=_progress_bar(0),
            percent=0,
        ),
    )

    result: DownloadResult | None = None
    watcher = asyncio.create_task(watch_progress())
    sent_option = option
    try:
        async with download_slots:
            result, sent_option = await _download_fitting_quality(
                status,
                url,
                option,
                job,
                lang,
                on_progress,
                progress_state,
            )
        await _safe_edit(status, t("sending", lang))
        await _send_result(status, result, sent_option.key, job.info.platform, lang)
        await db.add_event(
            job.user_id,
            "download_ok",
            platform=job.info.platform,
            quality=sent_option.key,
            file_size=result.filesize,
        )
        await _safe_edit(status, t("done", lang))
    except MediaError as exc:
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality=sent_option.key,
        )
        await _safe_edit(status, _error_text(exc.code, lang))
    except Exception:
        logger.exception("Download crashed")
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality=sent_option.key,
        )
        await _safe_edit(status, t("failed", lang))
    finally:
        progress_state["done"] = True
        watcher.cancel()
        cleanup_result(result)


def _quality_label(option: QualityOption, lang: str) -> str:
    if option.key == "ready":
        return t("btn_ready", lang)
    if option.kind == "audio":
        return t("btn_audio", lang)
    return option.label


def fallback_qualities(
    qualities: list[QualityOption],
    failed: QualityOption,
) -> list[QualityOption]:
    """Сначала более низкое видео, затем остальные варианты и звук."""
    videos = [item for item in qualities if item.kind == "video" and item.key != failed.key]
    if failed.height:
        lower = [item for item in videos if item.height and item.height < failed.height]
        lower.sort(key=lambda item: item.height or 0, reverse=True)
        rest = [item for item in videos if item not in lower]
        rest.sort(key=lambda item: item.height or 0, reverse=True)
        videos = lower + rest
    else:
        videos.sort(key=lambda item: item.height or 0, reverse=True)
    audio = [item for item in qualities if item.kind == "audio" and item.key != failed.key]
    return videos + audio


async def _download_fitting_quality(
    status: Message,
    url: str,
    option: QualityOption,
    job,
    lang: str,
    on_progress,
    progress_state: dict[str, Any],
) -> tuple[DownloadResult, QualityOption]:
    current = option
    tried: set[str] = set()
    cache_url = normalize_media_url(job.info.url or url)
    while True:
        tried.add(current.key)
        progress_state["percent"] = 0
        progress_state["stage"] = "download"
        try:
            result = await download_quality(
                url,
                current,
                job.info.title,
                progress=on_progress,
                cancelled=lambda: job.cancelled,
            )
            return result, current
        except MediaError as exc:
            if exc.code != "too_large" or job.cancelled:
                raise
            await db.remember_oversized(cache_url, current.key)
            hidden = await db.get_oversized_qualities(cache_url)
            candidates = [
                item
                for item in fallback_qualities(job.info.qualities, current)
                if item.key not in tried and item.key not in hidden
            ]
            if not candidates:
                raise
            next_option = candidates[0]
            await _safe_edit(
                status,
                t(
                    "fallback_quality",
                    lang,
                    quality=html.escape(_quality_label(current, lang)),
                    fallback=html.escape(_quality_label(next_option, lang)),
                ),
            )
            current = next_option


async def _run_gallery(status: Message, job, lang: str) -> None:
    await _safe_edit(status, t("sending", lang))
    results: list[DownloadResult] = []
    try:
        async with download_slots:
            for item in job.info.gallery:
                if job.cancelled:
                    raise MediaError("cancelled")
                results.append(await download_gallery_item(item))

        if len(results) == 1:
            await _send_result(status, results[0], "post", job.info.platform, lang)
        else:
            media = []
            for index, result in enumerate(results):
                caption = html.escape(job.info.title) if index == 0 else None
                file = FSInputFile(result.path)
                if result.kind == "photo":
                    media.append(InputMediaPhoto(media=file, caption=caption))
                else:
                    media.append(
                        InputMediaVideo(
                            media=file,
                            caption=caption,
                            duration=result.duration,
                            width=result.width,
                            height=result.height,
                            supports_streaming=True,
                        )
                    )
            await status.answer_media_group(media)

        total_size = sum(item.filesize for item in results)
        await db.add_event(
            job.user_id,
            "download_ok",
            platform=job.info.platform,
            quality="post",
            file_size=total_size,
        )
        await _safe_edit(status, t("done", lang))
    except MediaError as exc:
        await db.add_event(job.user_id, "download_fail", platform=job.info.platform, quality="post")
        await _safe_edit(status, _error_text(exc.code, lang))
    except Exception:
        logger.exception("Gallery download crashed")
        await db.add_event(job.user_id, "download_fail", platform=job.info.platform, quality="post")
        await _safe_edit(status, t("failed", lang))
    finally:
        for result in results:
            cleanup_result(result)


async def _send_result(
    status: Message,
    result: DownloadResult,
    quality: str,
    platform: str,
    lang: str,
) -> None:
    quality_caption = f"{quality}p" if quality.isdigit() else quality
    caption = (
        f"<b>{html.escape(result.title)}</b>\n"
        f"{html.escape(platform)} · {html.escape(quality_caption)}"
    )
    file = FSInputFile(result.path)
    if result.kind == "audio":
        await status.answer_audio(audio=file, caption=caption, title=result.title)
        return
    if result.kind == "photo":
        await status.answer_photo(photo=file, caption=caption)
        return
    try:
        await status.answer_video(
            video=file,
            caption=caption,
            duration=result.duration,
            width=result.width,
            height=result.height,
            supports_streaming=True,
        )
    except Exception:
        logger.info("send_video failed, sending as document")
        await status.answer_document(document=FSInputFile(result.path), caption=caption)
