import time

from config import LINK_COOLDOWN_SECONDS


class CooldownStore:
    """Пауза 5 секунд начинается после того, как бот закончил текущую ссылку."""

    def __init__(self) -> None:
        self._until: dict[int, float] = {}

    def remaining(self, user_id: int) -> float:
        left = self._until.get(user_id, 0.0) - time.monotonic()
        return left if left > 0 else 0.0

    def start(self, user_id: int, seconds: int = LINK_COOLDOWN_SECONDS) -> int:
        self._until[user_id] = time.monotonic() + seconds
        return int(time.time()) + seconds


cooldown = CooldownStore()
