from __future__ import annotations

import asyncio
import html
import logging
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, InputMediaVideo, Message

from bot.i18n import cooldown_text, t
from bot.services.downloader import (
    DownloadResult,
    MediaError,
    QualityOption,
    cleanup_result,
    download_gallery_item,
    download_quality,
    extract_media,
    pick_auto_quality,
)
from bot.services.jobs import jobs
from bot.services.link_queue import link_queue
from bot.services.urls import BadUrlError, assert_public_url, extract_url, normalize_media_url
from config import LINK_COOLDOWN_SECONDS, MAX_CONCURRENT_DOWNLOADS
from db.database import db

router = Router()
logger = logging.getLogger(__name__)
download_slots = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)
_bot_username: str | None = None


async def _bot_link(message: Message) -> str:
    global _bot_username
    if not _bot_username:
        me = await message.bot.get_me()
        _bot_username = me.username or "senddownload_bot"
    return f'<a href="https://t.me/{html.escape(_bot_username)}">@{html.escape(_bot_username)}</a>'


async def _caption(message: Message, title: str, extra: str | None = None) -> str:
    lines = [f"<b>{html.escape(title)}</b>"]
    if extra:
        lines.append(html.escape(extra))
    lines.append(await _bot_link(message))
    return "\n".join(lines)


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


async def _keep_upload_action(message: Message, stop: asyncio.Event, kind: str) -> None:
    action = "upload_video" if kind == "video" else "upload_document"
    while not stop.is_set():
        try:
            await message.bot.send_chat_action(message.chat.id, action)
        except Exception:
            logger.debug("Could not send chat action", exc_info=True)
        try:
            await asyncio.wait_for(stop.wait(), timeout=4)
        except TimeoutError:
            continue


async def _show_cooldown(message: Message, lang: str) -> None:
    notice = await message.answer(cooldown_text(lang, LINK_COOLDOWN_SECONDS))
    await asyncio.sleep(LINK_COOLDOWN_SECONDS)
    try:
        await notice.delete()
    except Exception:
        logger.debug("Could not delete cooldown message", exc_info=True)
        try:
            # Если удалить нельзя, убираем живой таймер, чтобы он не считал дальше 5 секунд.
            await notice.edit_text(t("cooldown_done", lang))
        except Exception:
            logger.debug("Could not stop cooldown timer", exc_info=True)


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
        videos.sort(key=lambda item: (not item.fast, -(item.height or 0)))
    audio = [item for item in qualities if item.kind == "audio" and item.key != failed.key]
    return videos + audio


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, lang: str = "ru") -> None:
    if not message.from_user:
        return
    link_queue.cancel(message.from_user.id)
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

    asyncio.create_task(_show_cooldown(message, lang))
    user_id = message.from_user.id
    await link_queue.submit(user_id, lambda: _process_queued_link(message, url, lang, user_id))


async def _process_queued_link(message: Message, url: str, lang: str, user_id: int) -> None:
    if link_queue.is_cancelled(user_id):
        return

    jobs.mark_busy(user_id)
    stop_action = asyncio.Event()
    action_task = asyncio.create_task(_keep_upload_action(message, stop_action, "video"))
    try:
        await _handle_link(message, url, lang)
    finally:
        stop_action.set()
        action_task.cancel()
        jobs.mark_free(user_id)


async def _handle_link(message: Message, url: str, lang: str) -> None:
    assert message.from_user is not None
    cache_key = normalize_media_url(url)
    await db.add_event(message.from_user.id, "link", url=url)
    cached = await db.get_sent_media(cache_key)
    if cached and await _send_cached(message, cached, cache_key):
        await db.add_event(
            message.from_user.id,
            "download_ok",
            quality="cache",
            file_size=cached.get("file_size") if isinstance(cached.get("file_size"), int) else None,
            url=url,
        )
        return

    try:
        await assert_public_url(url)
        info = await extract_media(url)
    except BadUrlError as exc:
        code = exc.args[0] if exc.args else "bad_url"
        await db.add_event(message.from_user.id, "download_fail", platform=None, url=url, error=str(code))
        await message.answer(_error_text(str(code), lang))
        return
    except MediaError as exc:
        await db.add_event(message.from_user.id, "download_fail", url=url, error=exc.code)
        await message.answer(_error_text(exc.code, lang))
        return
    except Exception:
        logger.exception("Unexpected extract error")
        await db.add_event(message.from_user.id, "download_fail", url=url, error="failed")
        await message.answer(t("failed", lang))
        return

    cache_key = normalize_media_url(info.url or url)
    hidden = await db.get_oversized_qualities(cache_key)
    if hidden:
        info.qualities = [item for item in info.qualities if item.key not in hidden]
    if info.media_type != "gallery" and not info.qualities:
        await db.add_event(
            message.from_user.id,
            "download_fail",
            platform=info.platform,
            url=url,
            error="too_large",
        )
        await message.answer(t("too_large", lang))
        return

    job = jobs.create(message.from_user.id, message.chat.id, info)
    try:
        if info.media_type == "gallery":
            await _run_gallery(message, job, lang)
            return
        option = pick_auto_quality(info.qualities)
        if option is None:
            await db.add_event(
                message.from_user.id,
                "download_fail",
                platform=info.platform,
                url=url,
                error="too_large",
            )
            await message.answer(t("too_large", lang))
            return
        await db.add_event(
            message.from_user.id,
            "quality",
            platform=info.platform,
            quality=option.key,
        )
        await _run_download(message, info.url, option, job, lang, cache_key)
    finally:
        jobs.drop(job.job_id)


async def _send_cached(message: Message, cached: dict[str, object], cache_key: str) -> bool:
    file_id = str(cached["file_id"])
    kind = str(cached["kind"])
    caption = await _caption(message, str(cached.get("title") or "media"))
    try:
        if kind == "audio":
            await message.answer_audio(audio=file_id, caption=caption, title=str(cached.get("title") or "audio"))
        elif kind == "photo":
            await message.answer_photo(photo=file_id, caption=caption)
        else:
            await message.answer_video(
                video=file_id,
                caption=caption,
                duration=cached.get("duration") if isinstance(cached.get("duration"), int) else None,
                width=cached.get("width") if isinstance(cached.get("width"), int) else None,
                height=cached.get("height") if isinstance(cached.get("height"), int) else None,
                supports_streaming=True,
            )
        return True
    except Exception:
        logger.info("Cached Telegram file is no longer available")
        await db.forget_sent_media(cache_key)
        return False


async def _run_download(
    status: Message,
    url: str,
    option: QualityOption,
    job,
    lang: str,
    cache_key: str,
) -> None:
    result: DownloadResult | None = None
    sent_option = option
    try:
        async with download_slots:
            result, sent_option = await _download_fitting_quality(url, option, job)
        sent = await _send_result(status, result, sent_option.key, job.info.platform)
        file_id = _file_id_from_message(sent, result.kind)
        if file_id:
            await db.remember_sent_media(
                cache_key,
                file_id,
                result.kind,
                title=result.title,
                duration=result.duration,
                width=result.width,
                height=result.height,
                file_size=result.filesize,
            )
        await db.add_event(
            job.user_id,
            "download_ok",
            platform=job.info.platform,
            quality=sent_option.key,
            file_size=result.filesize,
            url=url,
        )
    except MediaError as exc:
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality=sent_option.key,
            url=url,
            error=exc.code,
        )
        await status.answer(_error_text(exc.code, lang))
    except Exception:
        logger.exception("Download crashed")
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality=sent_option.key,
            url=url,
            error="failed",
        )
        await status.answer(t("failed", lang))
    finally:
        cleanup_result(result)


async def _download_fitting_quality(
    url: str,
    option: QualityOption,
    job,
) -> tuple[DownloadResult, QualityOption]:
    current = option
    tried: set[str] = set()
    cache_url = normalize_media_url(job.info.url or url)
    while True:
        tried.add(current.key)
        try:
            result = await download_quality(
                url,
                current,
                job.info.title,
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
            current = candidates[0]


async def _run_gallery(status: Message, job, lang: str) -> None:
    results: list[DownloadResult] = []
    try:
        async with download_slots:
            for item in job.info.gallery:
                if job.cancelled:
                    raise MediaError("cancelled")
                results.append(await download_gallery_item(item))

        if len(results) == 1:
            sent = await _send_result(status, results[0], "post", job.info.platform)
            file_id = _file_id_from_message(sent, results[0].kind)
            if file_id:
                await db.remember_sent_media(
                    normalize_media_url(job.info.url),
                    file_id,
                    results[0].kind,
                    title=results[0].title,
                    duration=results[0].duration,
                    width=results[0].width,
                    height=results[0].height,
                    file_size=results[0].filesize,
                )
        else:
            media = []
            gallery_caption = await _caption(status, job.info.title)
            for index, result in enumerate(results):
                caption = gallery_caption if index == 0 else None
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
            url=job.info.url,
        )
    except MediaError as exc:
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality="post",
            url=job.info.url,
            error=exc.code,
        )
        await status.answer(_error_text(exc.code, lang))
    except Exception:
        logger.exception("Gallery download crashed")
        await db.add_event(
            job.user_id,
            "download_fail",
            platform=job.info.platform,
            quality="post",
            url=job.info.url,
            error="failed",
        )
        await status.answer(t("failed", lang))
    finally:
        for result in results:
            cleanup_result(result)


def _file_id_from_message(message: Message | None, kind: str) -> str | None:
    if message is None:
        return None
    if kind == "audio" and message.audio:
        return message.audio.file_id
    if kind == "photo" and message.photo:
        return message.photo[-1].file_id
    if message.video:
        return message.video.file_id
    if message.document:
        return message.document.file_id
    return None


async def _send_result(
    status: Message,
    result: DownloadResult,
    quality: str,
    platform: str,
) -> Message:
    quality_caption = f"{quality}p" if quality.isdigit() else quality
    caption = await _caption(status, result.title, f"{platform} · {quality_caption}")
    file = FSInputFile(result.path)
    if result.kind == "audio":
        return await status.answer_audio(audio=file, caption=caption, title=result.title)
    if result.kind == "photo":
        return await status.answer_photo(photo=file, caption=caption)
    try:
        return await status.answer_video(
            video=file,
            caption=caption,
            duration=result.duration,
            width=result.width,
            height=result.height,
            supports_streaming=True,
        )
    except Exception:
        logger.info("send_video failed, sending as document")
        return await status.answer_document(document=FSInputFile(result.path), caption=caption)


@router.callback_query(F.data.startswith("x:"))
async def cb_cancel(callback: CallbackQuery, lang: str = "ru") -> None:
    job_id = (callback.data or "").split(":")[1]
    job = jobs.get(job_id)
    if job and callback.from_user and job.user_id == callback.from_user.id:
        link_queue.cancel(callback.from_user.id)
        job.cancelled = True
        jobs.drop(job_id)
        jobs.mark_free(callback.from_user.id)
    elif callback.from_user:
        link_queue.cancel(callback.from_user.id)
        jobs.cancel_user(callback.from_user.id)
        jobs.mark_free(callback.from_user.id)
    if callback.message:
        await _safe_edit(callback.message, t("cancelled", lang))
    await callback.answer()
