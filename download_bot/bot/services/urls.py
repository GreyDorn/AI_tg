from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from urllib.parse import parse_qs, urlparse

URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)

PLATFORM_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("YouTube", ("youtube.com", "youtu.be", "youtube-nocookie.com", "m.youtube.com")),
    ("Instagram", ("instagram.com", "instagr.am")),
    ("TikTok", ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com")),
    ("X/Twitter", ("twitter.com", "x.com", "t.co")),
    ("VK", ("vk.com", "vk.ru", "vkvideo.ru")),
    ("Reddit", ("reddit.com", "redd.it")),
    ("Facebook", ("facebook.com", "fb.watch", "fb.com")),
    ("Likee", ("likee.video", "likee.com")),
    ("Pinterest", ("pinterest.com", "pin.it")),
    ("Twitch", ("twitch.tv", "clips.twitch.tv")),
]


class BadUrlError(ValueError):
    pass


def extract_url(text: str | None) -> str | None:
    if not text:
        return None
    match = URL_RE.search(text.strip())
    if not match:
        return None
    return match.group(0).rstrip(").,]>\"'")


def normalize_media_url(url: str) -> str:
    """Одинаковые ролики должны совпадать, даже если ссылка чуть отличается."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    if host == "youtu.be":
        video_id = path.lstrip("/").split("/")[0]
        if video_id:
            return f"youtube.com/watch?v={video_id}"
    if host in {"youtube.com", "m.youtube.com", "youtube-nocookie.com"}:
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        parts = [part for part in path.split("/") if part]
        if not video_id and len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
            video_id = parts[1]
        if video_id:
            return f"youtube.com/watch?v={video_id}"
    return f"{host}{path}"


def detect_platform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for name, domains in PLATFORM_RULES:
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return name.strip()
    return host or "other"


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise BadUrlError("bad_url")
    if parsed.username or parsed.password:
        raise BadUrlError("bad_url")

    host = parsed.hostname
    if not host:
        raise BadUrlError("bad_url")

    lowered = host.lower()
    if lowered in {"localhost", "localhost.localdomain"} or lowered.endswith(".local"):
        raise BadUrlError("bad_url")

    try:
        ip = ipaddress.ip_address(host)
        if _is_blocked_ip(ip):
            raise BadUrlError("bad_url")
        return
    except ValueError:
        pass

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise BadUrlError("unsupported") from exc

    if not infos:
        raise BadUrlError("unsupported")

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if _is_blocked_ip(ip):
            raise BadUrlError("bad_url")
