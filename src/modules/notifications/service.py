import logging
import uuid

from fastapi import HTTPException, status

from src.modules.notifications.models import CreateNotification, Notification, NotificationType
from src.modules.notifications.repository import NotificationRepository
from src.modules.notifications.schemas import (
    NotificationCursorPagination,
    NotificationResponse,
    ReadAllResponse,
    UnreadCountResponse,
)

logger = logging.getLogger("notification_service")


class NotificationService:
    def __init__(self, repo: NotificationRepository):
        self.repo = repo

    async def add(self, data: CreateNotification) -> None:
        if data.actor_id is not None and data.actor_id == data.recipient_id:
            return

        try:
            dedupe_key = self._create_dedupe_key(data)
            noti = Notification(**data.model_dump(), dedupe_key=dedupe_key)
            await self.repo.add(noti)
        except Exception:
            logger.exception(
                "[NOTIFICATION] Error creating notification for user %s (type=%s)",
                data.recipient_id,
                data.type,
            )

    async def read_one(
        self, current_user_id: uuid.UUID, noti_id: uuid.UUID
    ) -> NotificationResponse:
        noti = await self.repo.get_by_id(noti_id)
        if not noti:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found"
            )

        if current_user_id != noti.recipient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have the required permissions",
            )

        updated = await self.repo.mark_as_read(noti)
        return NotificationResponse.model_validate(updated)

    async def read_all(
        self, current_user_id: uuid.UUID, last_noti_id: uuid.UUID | None = None
    ) -> ReadAllResponse:
        updated_count = await self.repo.read_all(
            recipient_id=current_user_id, last_noti_id=last_noti_id
        )
        return ReadAllResponse(updated_count=updated_count)

    async def unread_count(self, current_user_id: uuid.UUID) -> UnreadCountResponse:
        count = await self.repo.count_unread(recipient_id=current_user_id)
        return UnreadCountResponse(unread_count=count)

    async def get_all(
        self,
        current_user_id: uuid.UUID,
        cursor: uuid.UUID | None = None,
        limit: int = 20,
        unread_only: bool = False,
    ) -> NotificationCursorPagination:
        rows = await self.repo.get_all(
            recipient_id=current_user_id,
            cursor=cursor,
            limit=limit,
            unread_only=unread_only,
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = page_rows[-1].id if has_more and page_rows else None

        notifications = [NotificationResponse.model_validate(row) for row in page_rows]

        return NotificationCursorPagination(
            notifications=notifications, next_cursor=next_cursor, has_more=has_more
        )

    @staticmethod
    def _create_dedupe_key(noti: CreateNotification) -> str | None:
        if noti.type == NotificationType.NEW_FOLLOWER:
            return f"follower:{noti.actor_id}:{noti.recipient_id}"
        if noti.type == NotificationType.REVIEW_LIKE and noti.entity_id is not None:
            return f"like:{noti.actor_id}:{noti.entity_id}"
        if noti.type == NotificationType.REVIEW_COMMENT and noti.entity_id is not None:
            return f"comment:{noti.entity_id}"
        return None
