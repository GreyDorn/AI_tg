from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from bot.services.downloader import MediaInfo
from config import JOB_TTL_SECONDS


@dataclass
class Job:
    job_id: str
    user_id: int
    chat_id: int
    info: MediaInfo
    created_at: float = field(default_factory=time.monotonic)
    cancelled: bool = False


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._active_users: set[int] = set()

    def create(self, user_id: int, chat_id: int, info: MediaInfo) -> Job:
        self.cleanup()
        job = Job(
            job_id=secrets.token_hex(4),
            user_id=user_id,
            chat_id=chat_id,
            info=info,
        )
        self._jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        self.cleanup()
        return self._jobs.get(job_id)

    def drop(self, job_id: str) -> None:
        self._jobs.pop(job_id, None)

    def is_busy(self, user_id: int) -> bool:
        return user_id in self._active_users

    def has_open_job(self, user_id: int) -> bool:
        self.cleanup()
        return any(job.user_id == user_id for job in self._jobs.values())

    def is_occupied(self, user_id: int) -> bool:
        return self.is_busy(user_id) or self.has_open_job(user_id)

    def mark_busy(self, user_id: int) -> None:
        self._active_users.add(user_id)

    def mark_free(self, user_id: int) -> None:
        self._active_users.discard(user_id)

    def cancel_user(self, user_id: int) -> bool:
        found = False
        for job_id, job in list(self._jobs.items()):
            if job.user_id == user_id:
                job.cancelled = True
                self._jobs.pop(job_id, None)
                found = True
        if user_id in self._active_users:
            found = True
        return found

    def cleanup(self) -> None:
        now = time.monotonic()
        expired = [
            job_id
            for job_id, job in self._jobs.items()
            if now - job.created_at > JOB_TTL_SECONDS
        ]
        for job_id in expired:
            self._jobs.pop(job_id, None)


jobs = JobStore()
