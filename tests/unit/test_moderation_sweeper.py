import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import RedisError

from src.modules.moderation import sweeper
from src.schemas.moderation import ModerationPayload, ModerationType
from src.services.broker.client import Broker
from src.services.moderation_producer.client import RabbitMQModerationProducer
from src.services.moderation_producer.pending import (
    MODERATION_PENDING_KEY,
    clear_moderation_pending,
    get_pending_moderation_snapshot,
    make_pending_field,
    mark_moderation_pending,
    reconcile_empty_pending_snapshot,
)


class FakeHashRedis:
    def __init__(self, should_fail: bool = False) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.should_fail = should_fail

    async def hget(self, key: str, field: str) -> str | None:
        if self.should_fail:
            raise RedisError("Simulated Redis failure")
        return self.hashes.get(key, {}).get(field)

    async def hset(self, key: str, field: str, value: str) -> int:
        if self.should_fail:
            raise RedisError("Simulated Redis failure")
        bucket = self.hashes.setdefault(key, {})
        is_new = field not in bucket
        bucket[field] = value
        return 1 if is_new else 0

    async def hdel(self, key: str, *fields: str) -> int:
        if self.should_fail:
            raise RedisError("Simulated Redis failure")
        bucket = self.hashes.get(key, {})
        removed = 0
        for field in fields:
            if field in bucket:
                del bucket[field]
                removed += 1
        return removed

    async def hgetall(self, key: str) -> dict[str, str]:
        if self.should_fail:
            raise RedisError("Simulated Redis failure")
        return dict(self.hashes.get(key, {}))


async def test_mark_and_clear_moderation_pending_respects_versions() -> None:
    redis = FakeHashRedis()
    item_id = uuid.uuid4()
    field = make_pending_field(ModerationType.REVIEW, item_id)

    await mark_moderation_pending(redis, ModerationType.REVIEW, item_id, 2)
    assert await redis.hget(MODERATION_PENDING_KEY, field) == "2"

    await mark_moderation_pending(redis, ModerationType.REVIEW, item_id, 1)
    assert await redis.hget(MODERATION_PENDING_KEY, field) == "2"

    await clear_moderation_pending(redis, ModerationType.REVIEW, item_id, 1)
    assert await redis.hget(MODERATION_PENDING_KEY, field) == "2"

    await mark_moderation_pending(redis, ModerationType.REVIEW, item_id, 3)
    assert await redis.hget(MODERATION_PENDING_KEY, field) == "3"

    await clear_moderation_pending(redis, ModerationType.REVIEW, item_id, 3)
    assert await redis.hgetall(MODERATION_PENDING_KEY) == {}


async def test_reconcile_empty_pending_snapshot_preserves_newer_or_added_entries() -> None:
    redis = FakeHashRedis()
    review_done = uuid.uuid4()
    review_bumped = uuid.uuid4()
    comment_added = uuid.uuid4()

    await mark_moderation_pending(redis, ModerationType.REVIEW, review_done, 1)
    await mark_moderation_pending(redis, ModerationType.REVIEW, review_bumped, 1)
    snapshot = await get_pending_moderation_snapshot(redis)
    assert snapshot is not None

    await mark_moderation_pending(redis, ModerationType.REVIEW, review_bumped, 2)
    await mark_moderation_pending(redis, ModerationType.COMMENT, comment_added, 1)

    await reconcile_empty_pending_snapshot(redis, snapshot)

    remaining = await redis.hgetall(MODERATION_PENDING_KEY)
    assert remaining == {
        make_pending_field(ModerationType.REVIEW, review_bumped): "2",
        make_pending_field(ModerationType.COMMENT, comment_added): "1",
    }


async def test_pending_helpers_handle_none_and_redis_errors() -> None:
    item_id = uuid.uuid4()

    await mark_moderation_pending(None, ModerationType.COMMENT, item_id, 1)
    await clear_moderation_pending(None, ModerationType.COMMENT, item_id, 1)
    assert await get_pending_moderation_snapshot(None) is None
    await reconcile_empty_pending_snapshot(None, {"comment:1": "1"})

    broken_redis = FakeHashRedis(should_fail=True)
    await mark_moderation_pending(broken_redis, ModerationType.COMMENT, item_id, 1)
    await clear_moderation_pending(broken_redis, ModerationType.COMMENT, item_id, 1)
    assert await get_pending_moderation_snapshot(broken_redis) is None
    await reconcile_empty_pending_snapshot(broken_redis, {"comment:1": "1"})


async def test_producer_publish_marks_pending_even_without_broker() -> None:
    redis = FakeHashRedis()
    item_id = uuid.uuid4()
    producer = RabbitMQModerationProducer(
        broker=None, exchange_name="moderation", redis_client=redis
    )
    payload = ModerationPayload(
        id=item_id,
        version=1,
        type=ModerationType.COMMENT,
        content="Hello world",
    )

    published = await producer.publish("moderation.comment.check", payload)

    assert published is False
    assert await redis.hgetall(MODERATION_PENDING_KEY) == {
        make_pending_field(ModerationType.COMMENT, item_id): "1"
    }


async def test_sweeper_loop_runs_on_startup_and_skips_when_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = FakeHashRedis()
    review_calls = 0
    comment_calls = 0
    sleep_calls = 0

    async def fake_sweep_reviews(**kwargs) -> int:
        nonlocal review_calls
        review_calls += 1
        return 0

    async def fake_sweep_comments(**kwargs) -> int:
        nonlocal comment_calls
        comment_calls += 1
        return 0

    async def fake_sleep(_seconds: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls >= 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(sweeper, "sweep_stale_reviews", fake_sweep_reviews)
    monkeypatch.setattr(sweeper, "sweep_stale_comments", fake_sweep_comments)
    monkeypatch.setattr(sweeper.asyncio, "sleep", fake_sleep)

    await sweeper.run_sweeper_loop(
        broker=Broker("amqp://guest:guest@localhost:5672"),
        interval_seconds=600,
        redis_client=redis,
        fallback_interval_seconds=21600,
    )

    assert review_calls == 1
    assert comment_calls == 1
    assert sleep_calls == 3


async def test_sweeper_loop_clears_or_keeps_pending_based_on_db_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = FakeHashRedis()
    item_a = uuid.uuid4()
    item_b = uuid.uuid4()
    await mark_moderation_pending(redis, ModerationType.REVIEW, item_a, 1)

    review_calls = 0
    sleep_calls = 0
    db_has_pending = True

    async def fake_sweep_reviews(**kwargs) -> int:
        nonlocal review_calls
        review_calls += 1
        return 0

    async def fake_sweep_comments(**kwargs) -> int:
        return 0

    async def fake_has_unmoderated_items() -> bool:
        return db_has_pending

    async def fake_sleep(_seconds: float) -> None:
        nonlocal sleep_calls, db_has_pending
        sleep_calls += 1
        if sleep_calls == 1:
            return
        if sleep_calls == 2:
            db_has_pending = False
            await mark_moderation_pending(redis, ModerationType.COMMENT, item_b, 1)
            return
        raise asyncio.CancelledError

    monkeypatch.setattr(sweeper, "sweep_stale_reviews", fake_sweep_reviews)
    monkeypatch.setattr(sweeper, "sweep_stale_comments", fake_sweep_comments)
    monkeypatch.setattr(sweeper, "has_unmoderated_items", fake_has_unmoderated_items)
    monkeypatch.setattr(sweeper.asyncio, "sleep", fake_sleep)

    await sweeper.run_sweeper_loop(
        broker=Broker("amqp://guest:guest@localhost:5672"),
        interval_seconds=600,
        redis_client=redis,
        fallback_interval_seconds=21600,
    )

    assert review_calls == 3
    assert await redis.hgetall(MODERATION_PENDING_KEY) == {}


async def test_sweeper_loop_respects_fallback_interval_when_redis_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken_redis = FakeHashRedis(should_fail=True)
    sweep_mock = AsyncMock(return_value=0)
    sleep_calls = 0
    monotonic_values = iter([100.0, 100.0, 200.0, 21750.0, 21750.0])

    async def fake_sleep(_seconds: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls >= 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(sweeper, "sweep_stale_reviews", sweep_mock)
    monkeypatch.setattr(sweeper, "sweep_stale_comments", AsyncMock(return_value=0))
    monkeypatch.setattr(sweeper, "monotonic", lambda: next(monotonic_values))
    monkeypatch.setattr(sweeper.asyncio, "sleep", fake_sleep)

    await sweeper.run_sweeper_loop(
        broker=Broker("amqp://guest:guest@localhost:5672"),
        interval_seconds=600,
        redis_client=broken_redis,
        fallback_interval_seconds=21600,
    )

    assert sweep_mock.await_count == 2
