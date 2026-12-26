from config import ADMIN_ID
from db.database import db


async def get_admin_id() -> int:
    if ADMIN_ID:
        return ADMIN_ID
    stored = await db.get_setting("admin_id")
    return int(stored) if stored and stored.isdigit() else 0


async def is_admin(user_id: int) -> bool:
    admin_id = await get_admin_id()
    return bool(admin_id) and user_id == admin_id


async def claim_admin_if_needed(user_id: int) -> bool:
    """Назначает первого пользователя админом, если ADMIN_ID не задан.

    Возвращает True только в момент первого назначения.
    """
    if ADMIN_ID:
        return False
    current = await get_admin_id()
    if current:
        return False
    await db.set_setting("admin_id", str(user_id))
    return True
