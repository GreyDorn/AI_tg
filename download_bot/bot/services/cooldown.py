import time

from config import LINK_COOLDOWN_SECONDS


class CooldownStore:
    """Пауза 5 секунд начинается сразу после принятой ссылки."""

    def __init__(self) -> None:
        self._until: dict[int, float] = {}

    def remaining(self, user_id: int) -> float:
        left = self._until.get(user_id, 0.0) - time.monotonic()
        return left if left > 0 else 0.0

    def start(self, user_id: int, seconds: int = LINK_COOLDOWN_SECONDS) -> int:
        self._until[user_id] = time.monotonic() + seconds
        return int(time.time()) + seconds

    def try_start(self, user_id: int, seconds: int = LINK_COOLDOWN_SECONDS) -> float:
        """Если пауза ещё идёт, вернуть оставшиеся секунды. Иначе начать новую паузу."""
        left = self.remaining(user_id)
        if left > 0:
            return left
        self.start(user_id, seconds)
        return 0.0


cooldown = CooldownStore()
