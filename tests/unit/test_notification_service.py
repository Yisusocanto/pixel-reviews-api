import uuid
from unittest.mock import AsyncMock

from src.modules.notifications.models import CreateNotification, EntityType, NotificationType
from src.modules.notifications.service import NotificationService


async def test_notification_service_skips_self_notifications() -> None:
    repo = AsyncMock()
    service = NotificationService(repo=repo)
    user_id = uuid.uuid7()

    await service.add(
        CreateNotification(
            recipient_id=user_id,
            actor_id=user_id,
            type=NotificationType.NEW_FOLLOWER,
            entity_type=EntityType.FOLLOW,
            entity_id=uuid.uuid7(),
        )
    )

    repo.add.assert_not_awaited()


async def test_notification_service_swallows_repository_errors() -> None:
    repo = AsyncMock()
    repo.add.side_effect = RuntimeError("db unavailable")
    service = NotificationService(repo=repo)

    await service.add(
        CreateNotification(
            recipient_id=uuid.uuid7(),
            actor_id=uuid.uuid7(),
            type=NotificationType.REVIEW_LIKE,
            entity_type=EntityType.REVIEW,
            entity_id=uuid.uuid7(),
        )
    )

    repo.add.assert_awaited_once()


def test_notification_dedupe_key_generation() -> None:
    actor_id = uuid.uuid7()
    recipient_id = uuid.uuid7()
    entity_id = uuid.uuid7()

    follow_key = NotificationService._create_dedupe_key(
        CreateNotification(
            recipient_id=recipient_id,
            actor_id=actor_id,
            type=NotificationType.NEW_FOLLOWER,
            entity_type=EntityType.FOLLOW,
            entity_id=entity_id,
        )
    )
    assert follow_key == f"follower:{actor_id}:{recipient_id}"

    like_key = NotificationService._create_dedupe_key(
        CreateNotification(
            recipient_id=recipient_id,
            actor_id=actor_id,
            type=NotificationType.REVIEW_LIKE,
            entity_type=EntityType.REVIEW,
            entity_id=entity_id,
        )
    )
    assert like_key == f"like:{actor_id}:{entity_id}"

    comment_key = NotificationService._create_dedupe_key(
        CreateNotification(
            recipient_id=recipient_id,
            actor_id=actor_id,
            type=NotificationType.REVIEW_COMMENT,
            entity_type=EntityType.COMMENT,
            entity_id=entity_id,
        )
    )
    assert comment_key == f"comment:{entity_id}"

    moderation_key = NotificationService._create_dedupe_key(
        CreateNotification(
            recipient_id=recipient_id,
            actor_id=None,
            type=NotificationType.MODERATION_VERDICT,
            entity_type=EntityType.REVIEW,
            entity_id=entity_id,
        )
    )
    assert moderation_key is None
