import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks

from src.core.exceptions import DatabaseError
from src.modules.comments.models import Comment, CommentCreate, CommentUpdate
from src.modules.comments.service import CommentService
from src.modules.reviews.models import Review, ReviewCreate, ReviewUpdate
from src.modules.reviews.service import ReviewService
from src.modules.users.models import User, UserRole
from src.modules.users.service import UserService
from src.schemas.moderation import ModerationStatus, ModerationType
from src.services.task_scheduler.fastapi_adapter import FastApiTaskScheduler
from tests.conftest import FakeMailerService, FakeModerationProducer, FakeStorageService


class FakeTaskScheduler:
    def __init__(self, events: list[str] | None = None) -> None:
        self.scheduled: list[tuple[Callable[..., Any], tuple[Any, ...], dict[str, Any]]] = []
        self.events = events

    def schedule(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        if self.events is not None:
            self.events.append("schedule")
        self.scheduled.append((func, args, kwargs))


def test_fastapi_task_scheduler_forwards_to_background_tasks() -> None:
    bg_tasks = BackgroundTasks()
    scheduler = FastApiTaskScheduler(bg_tasks)

    def sample_job(item_id: int, label: str = "ok") -> None:
        pass

    scheduler.schedule(sample_job, 42, label="test")

    assert len(bg_tasks.tasks) == 1
    task = bg_tasks.tasks[0]
    assert task.func is sample_job
    assert task.args == (42,)
    assert task.kwargs == {"label": "test"}


async def test_review_service_create_schedules_only_text_reviews() -> None:
    user_id = uuid.uuid7()
    game_id = uuid.uuid7()
    repo = AsyncMock()
    repo.add.side_effect = lambda review: review
    game_service = AsyncMock()
    moderation_publisher = FakeModerationProducer()
    scheduler = FakeTaskScheduler()

    service = ReviewService(
        repo=repo,
        game_service=game_service,
        moderation_publisher=moderation_publisher,
        task_scheduler=scheduler,
    )

    rating_only = await service.create(
        ReviewCreate(game_id=game_id, score=4, contains_spoilers=True),
        user_id=user_id,
    )
    assert rating_only.moderation_status == ModerationStatus.APPROVED
    assert scheduler.scheduled == []

    with_text = await service.create(
        ReviewCreate(
            game_id=game_id,
            score=5,
            title="Masterpiece",
            content="Loved every chapter.",
        ),
        user_id=user_id,
    )
    assert with_text.moderation_status == ModerationStatus.PENDING
    assert len(scheduler.scheduled) == 1
    func, args, kwargs = scheduler.scheduled[0]
    assert func == moderation_publisher.publish
    assert args == ()
    assert kwargs["routing_key"] == "moderation.review.check"
    assert kwargs["payload"].id == with_text.id
    assert kwargs["payload"].type == ModerationType.REVIEW


async def test_review_service_update_persists_before_scheduling_and_skips_on_error() -> None:
    user_id = uuid.uuid7()
    game_id = uuid.uuid7()
    review = Review(
        id=uuid.uuid7(),
        user_id=user_id,
        game_id=game_id,
        score=4,
        title="Initial",
        content="Initial content",
        moderation_status=ModerationStatus.APPROVED,
        moderated_version=1,
    )

    events: list[str] = []
    repo = AsyncMock()
    repo.get_by_id.return_value = review

    async def persist_review(item: Review) -> Review:
        events.append("repo.add")
        return item

    repo.add.side_effect = persist_review
    scheduler = FakeTaskScheduler(events=events)
    moderation_publisher = FakeModerationProducer()
    service = ReviewService(
        repo=repo,
        game_service=AsyncMock(),
        moderation_publisher=moderation_publisher,
        task_scheduler=scheduler,
    )

    await service.update(
        review_id=review.id,
        user_id=user_id,
        data=ReviewUpdate(content="Edited content"),
    )
    assert events == ["repo.add", "schedule"]
    assert len(scheduler.scheduled) == 1
    assert scheduler.scheduled[0][2]["payload"].version == 2

    repo.add.side_effect = DatabaseError("db failure")
    with pytest.raises(DatabaseError):
        await service.update(
            review_id=review.id,
            user_id=user_id,
            data=ReviewUpdate(content="Failed edit"),
        )
    assert len(scheduler.scheduled) == 1


async def test_comment_service_create_and_update_persist_before_scheduling() -> None:
    now = datetime.now(UTC)
    user_id = uuid.uuid7()
    review_id = uuid.uuid7()
    author = User(
        id=user_id,
        email="commenter@example.com",
        username="commenter",
        role=UserRole.USER,
        created_at=now,
        updated_at=now,
    )
    parent_review = Review(
        id=review_id,
        user_id=uuid.uuid7(),
        game_id=uuid.uuid7(),
        score=5,
        title="Review",
        content="Body",
        created_at=now,
        updated_at=now,
    )

    events: list[str] = []
    repo = AsyncMock()

    async def persist_comment(item: Comment) -> Comment:
        events.append("repo.add")
        item.user = author
        item.review = parent_review
        item.created_at = now
        item.updated_at = now
        return item

    repo.add.side_effect = persist_comment
    scheduler = FakeTaskScheduler(events=events)
    moderation_publisher = FakeModerationProducer()
    service = CommentService(
        repo=repo,
        review_service=AsyncMock(),
        moderation_publisher=moderation_publisher,
        task_scheduler=scheduler,
    )

    created = await service.create(
        CommentCreate(review_id=review_id, content="Great take!"),
        user_id=user_id,
    )
    assert events == ["repo.add", "schedule"]
    assert created.content == "Great take!"

    stored_comment = Comment(
        id=created.id,
        review_id=review_id,
        user_id=user_id,
        content="Great take!",
        moderation_status=ModerationStatus.APPROVED,
        moderated_version=1,
        created_at=now,
        updated_at=now,
        user=author,
        review=parent_review,
    )
    repo.get_by_id.return_value = stored_comment
    events.clear()

    updated = await service.update(
        comment_id=stored_comment.id,
        user_id=user_id,
        new_data=CommentUpdate(content="Updated take!"),
    )
    assert events == ["repo.add", "schedule"]
    assert updated.content == "Updated take!"
    assert scheduler.scheduled[-1][2]["payload"].version == 2


async def test_user_service_forgot_password_schedules_email_only_when_user_exists() -> None:
    user = User(
        id=uuid.uuid7(),
        email="player@example.com",
        username="player1",
        role=UserRole.USER,
    )
    repo = AsyncMock()
    repo.get_by_email.side_effect = [None, user]
    token_service = AsyncMock()
    mailer = FakeMailerService()
    scheduler = FakeTaskScheduler()

    service = UserService(
        repo=repo,
        review_service=AsyncMock(),
        wishlist_service=AsyncMock(),
        password_reset_token_service=token_service,
        storage=FakeStorageService(),
        mailer=mailer,
        task_scheduler=scheduler,
    )

    missing_res = await service.forgot_password("unknown@example.com")
    assert missing_res == {"message": "Check your inbox to reset your password."}
    assert scheduler.scheduled == []
    token_service.create.assert_not_awaited()

    found_res = await service.forgot_password("player@example.com")
    assert found_res == {"message": "Check your inbox to reset your password."}
    token_service.delete_all.assert_awaited_once_with(user.id)
    token_service.create.assert_awaited_once()
    assert len(scheduler.scheduled) == 1
    func, args, kwargs = scheduler.scheduled[0]
    assert func == mailer.send_forgot_password_email
    assert args == ()
    assert kwargs["email"] == "player@example.com"
    assert kwargs["username"] == "player1"
    assert "/reset-password?token=" in kwargs["reset_url"]
