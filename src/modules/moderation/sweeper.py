import asyncio
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic

from redis.asyncio import Redis
from sqlmodel import col, or_, select

from src.db.database import async_session_maker
from src.modules.comments.models import Comment
from src.modules.reviews.models import Review
from src.schemas.moderation import ModerationPayload, ModerationType
from src.services.broker.client import Broker
from src.services.moderation_producer.client import RabbitMQModerationProducer
from src.services.moderation_producer.pending import (
    get_pending_moderation_snapshot,
    reconcile_empty_pending_snapshot,
)

logger = logging.getLogger("sweeper")


async def sweep_stale_reviews(
    broker: Broker,
    stale_minutes: int = 10,
    batch_size: int = 50,
    exchange_name: str = "moderation",
    routing_key: str = "moderation.review.check",
) -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=stale_minutes)
    producer = RabbitMQModerationProducer(broker=broker, exchange_name=exchange_name)

    async with async_session_maker() as session:
        stmt = (
            select(Review)
            .where(
                Review.moderated_version < Review.content_version,
                or_(col(Review.title).is_not(None), col(Review.content).is_not(None)),
                or_(
                    col(Review.moderation_enqueued_at).is_(None),
                    Review.moderation_enqueued_at < cutoff,
                ),
            )
            .order_by(col(Review.created_at).asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        result = await session.exec(stmt)
        reviews = result.all()

        if not reviews:
            return 0

        logger.info("[SWEEPER] Found %d stale reviews needing moderation", len(reviews))
        enqueued_count = 0

        for review in reviews:
            payload = ModerationPayload(
                id=review.id,
                version=review.content_version,
                type=ModerationType.REVIEW,
                title=review.title,
                content=review.content,
            )

            success = await producer.publish(routing_key=routing_key, payload=payload)
            if success:
                review.moderation_enqueued_at = datetime.now(UTC)
                session.add(review)
                enqueued_count += 1
                logger.info(
                    "[SWEEPER] Re-enqueued review %s (v%s)", review.id, review.content_version
                )

        await session.commit()
        return enqueued_count


async def sweep_stale_comments(
    broker: Broker,
    stale_minutes: int = 10,
    batch_size: int = 50,
    exchange_name: str = "moderation",
    routing_key: str = "moderation.comment.check",
) -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=stale_minutes)
    producer = RabbitMQModerationProducer(broker=broker, exchange_name=exchange_name)

    async with async_session_maker() as session:
        stmt = (
            select(Comment)
            .where(
                Comment.moderated_version < Comment.content_version,
                or_(
                    col(Comment.moderation_enqueued_at).is_(None),
                    Comment.moderation_enqueued_at < cutoff,
                ),
            )
            .order_by(col(Comment.created_at).asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        result = await session.exec(stmt)
        comments = result.all()

        if not comments:
            return 0

        logger.info("[SWEEPER] Found %d stale comments needing moderation", len(comments))
        enqueued_count = 0

        for comment in comments:
            payload = ModerationPayload(
                id=comment.id,
                version=comment.content_version,
                type=ModerationType.COMMENT,
                content=comment.content,
            )

            success = await producer.publish(routing_key=routing_key, payload=payload)
            if success:
                comment.moderation_enqueued_at = datetime.now(UTC)
                session.add(comment)
                enqueued_count += 1
                logger.info(
                    "[SWEEPER] Re-enqueued comment %s (v%s)", comment.id, comment.content_version
                )

        await session.commit()
        return enqueued_count


async def has_unmoderated_items() -> bool:
    async with async_session_maker() as session:
        review_stmt = (
            select(Review.id)
            .where(
                Review.moderated_version < Review.content_version,
                or_(col(Review.title).is_not(None), col(Review.content).is_not(None)),
            )
            .limit(1)
        )
        if (await session.exec(review_stmt)).first() is not None:
            return True

        comment_stmt = (
            select(Comment.id).where(Comment.moderated_version < Comment.content_version).limit(1)
        )
        return (await session.exec(comment_stmt)).first() is not None


async def run_sweeper_loop(
    broker: Broker,
    stale_minutes: int = 10,
    interval_seconds: int = 600,
    batch_size: int = 50,
    exchange_name: str = "moderation",
    review_routing_key: str = "moderation.review.check",
    comment_routing_key: str = "moderation.comment.check",
    redis_client: Redis | None = None,
    fallback_interval_seconds: int = 21600,
) -> None:
    logger.info(
        "[SWEEPER] Starting sweeper loop (interval=%ds, fallback=%ds, stale_minutes=%dm, batch_size=%d)",
        interval_seconds,
        fallback_interval_seconds,
        stale_minutes,
        batch_size,
    )
    first_run = True
    last_db_sweep = monotonic()

    while True:
        try:
            snapshot = await get_pending_moderation_snapshot(redis_client)
            if first_run:
                should_sweep = True
            elif snapshot is None:
                should_sweep = (monotonic() - last_db_sweep) >= fallback_interval_seconds
            else:
                should_sweep = bool(snapshot)

            if should_sweep:
                await sweep_stale_reviews(
                    broker=broker,
                    stale_minutes=stale_minutes,
                    batch_size=batch_size,
                    exchange_name=exchange_name,
                    routing_key=review_routing_key,
                )
                await sweep_stale_comments(
                    broker=broker,
                    stale_minutes=stale_minutes,
                    batch_size=batch_size,
                    exchange_name=exchange_name,
                    routing_key=comment_routing_key,
                )
                last_db_sweep = monotonic()
                first_run = False

                if snapshot and not await has_unmoderated_items():
                    await reconcile_empty_pending_snapshot(redis_client, snapshot)
            else:
                logger.debug("[SWEEPER] No pending moderation items; skipping database sweep")

            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            logger.info("[SWEEPER] Sweeper task cancelled; shutting down loop cleanly")
            break
        except Exception as exc:  # noqa: BLE001
            logger.error("[SWEEPER] Error in sweeper run: %s", exc)
            try:
                await asyncio.sleep(interval_seconds)
            except asyncio.CancelledError:
                logger.info("[SWEEPER] Sweeper task cancelled; shutting down loop cleanly")
                break
