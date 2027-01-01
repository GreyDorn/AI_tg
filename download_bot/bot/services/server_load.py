from __future__ import annotations

import os
import shutil
from pathlib import Path

from config import BASE_DIR, DOWNLOAD_DIR


def _read_meminfo() -> tuple[int, int]:
    total = 0
    available = 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                available = int(line.split()[1]) * 1024
    except OSError:
        return 0, 0
    used = max(0, total - available)
    return used, total


def _bot_rss() -> int:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except OSError:
        return 0
    return 0


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def collect_server_load() -> dict[str, float | int]:
    load1, load5, load15 = os.getloadavg()
    mem_used, mem_total = _read_meminfo()
    disk = shutil.disk_usage("/")
    db_path = BASE_DIR / "bot.db"
    return {
        "cpu_count": os.cpu_count() or 1,
        "load1": load1,
        "load5": load5,
        "load15": load15,
        "mem_used": mem_used,
        "mem_total": mem_total,
        "disk_used": disk.used,
        "disk_total": disk.total,
        "bot_rss": _bot_rss(),
        "db_size": db_path.stat().st_size if db_path.exists() else 0,
        "downloads_size": _dir_size(DOWNLOAD_DIR),
    }
