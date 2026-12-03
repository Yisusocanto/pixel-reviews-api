import uuid
from datetime import UTC, datetime

from pydantic import computed_field

from src.modules.notifications.models import NotificationBase
from src.modules.users.models import UserResponse
from src.schemas.config_base import ConfigBase


class ReadAllRequest(ConfigBase):
    last_noti_id: uuid.UUID | None = None


class UnreadCountResponse(ConfigBase):
    unread_count: int


class ReadAllResponse(ConfigBase):
    updated_count: int


class NotificationResponse(NotificationBase):
    id: uuid.UUID
    read_at: datetime | None = None
    dedupe_key: str | None = None

    recipient: UserResponse
    actor: UserResponse | None = None

    @computed_field
    @property
    def created_at(self) -> datetime:
        timestamp_ms = self.id.int >> 80
        return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)


class NotificationCursorPagination(ConfigBase):
    notifications: list[NotificationResponse]
    next_cursor: uuid.UUID | None = None
    has_more: bool
