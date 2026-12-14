import logging
import uuid

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.services.moderation_producer.schemas import ModerationType

logger = logging.getLogger("moderation_pending")

MODERATION_PENDING_KEY = "moderation:sweeper:pending"


def make_pending_field(item_type: ModerationType, item_id: uuid.UUID) -> str:
    return f"{item_type.value}:{item_id}"


async def mark_moderation_pending(
    redis_client: Redis | None,
    item_type: ModerationType,
    item_id: uuid.UUID,
    version: int,
) -> None:
    if redis_client is None:
        return

    field = make_pending_field(item_type, item_id)
    try:
        current = await redis_client.hget(MODERATION_PENDING_KEY, field)
        if current is None or int(current) < version:
            await redis_client.hset(MODERATION_PENDING_KEY, field, str(version))
    except (RedisError, ValueError) as exc:
        logger.warning("[MODERATION] Failed to mark pending key '%s': %s", field, exc)


async def clear_moderation_pending(
    redis_client: Redis | None,
    item_type: ModerationType,
    item_id: uuid.UUID,
    version: int,
) -> None:
    if redis_client is None:
        return

    field = make_pending_field(item_type, item_id)
    try:
        current = await redis_client.hget(MODERATION_PENDING_KEY, field)
        if current is not None and int(current) <= version:
            await redis_client.hdel(MODERATION_PENDING_KEY, field)
    except (RedisError, ValueError) as exc:
        logger.warning("[MODERATION] Failed to clear pending key '%s': %s", field, exc)


async def get_pending_moderation_snapshot(
    redis_client: Redis | None,
) -> dict[str, str] | None:
    if redis_client is None:
        return None

    try:
        return await redis_client.hgetall(MODERATION_PENDING_KEY)
    except RedisError as exc:
        logger.warning("[MODERATION] Failed to read pending moderation snapshot: %s", exc)
        return None


async def reconcile_empty_pending_snapshot(
    redis_client: Redis | None,
    snapshot: dict[str, str],
) -> None:
    if redis_client is None or not snapshot:
        return

    try:
        for field, version_str in snapshot.items():
            if await redis_client.hget(MODERATION_PENDING_KEY, field) == version_str:
                await redis_client.hdel(MODERATION_PENDING_KEY, field)
    except RedisError as exc:
        logger.warning("[MODERATION] Failed to reconcile pending snapshot: %s", exc)
