import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel
from sqlalchemy import JSON, Column, DateTime, String
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from src.modules.users.models import User


class EntityType(StrEnum):
    REVIEW = "review"
    COMMENT = "comment"
    LIKE = "like"
    FOLLOW = "follow"


class NotificationType(StrEnum):
    NEW_FOLLOWER = "new follower"
    REVIEW_LIKE = "review like"
    REVIEW_COMMENT = "review comment"
    MODERATION_VERDICT = "moderation verdict"


class NotificationBase(SQLModel):
    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        validate_by_alias=True,
        validate_by_name=True,
    )
    recipient_id: uuid.UUID = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    actor_id: uuid.UUID | None = Field(
        foreign_key="users.id", ondelete="SET NULL", nullable=True, default=None
    )
    type: NotificationType = Field(sa_type=String())
    entity_type: EntityType = Field(sa_type=String())
    entity_id: uuid.UUID | None = None
    metadata_info: dict[str, str] = Field(
        sa_column=Column(JSON, server_default="{}", nullable=False), default_factory=dict
    )


class Notification(NotificationBase, table=True):
    id: uuid.UUID = Field(primary_key=True, default_factory=uuid.uuid7)
    read_at: datetime | None = Field(index=True, sa_type=DateTime(timezone=True), default=None)
    dedupe_key: str | None = Field(unique=True, default=None, nullable=True)

    recipient: "User" = Relationship(  # noqa: UP037
        back_populates="notifications",
        sa_relationship_kwargs={"foreign_keys": "[Notification.recipient_id]"},
    )
    actor: Optional["User"] = Relationship(  # noqa: UP037, UP045
        back_populates="events",
        sa_relationship_kwargs={"foreign_keys": "[Notification.actor_id]"},
    )


class CreateNotification(NotificationBase):
    pass
