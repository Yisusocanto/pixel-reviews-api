import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel
from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel, false

from src.core.mixins import TimestampMixin
from src.schemas.config_base import ConfigBase
from src.schemas.moderation import ModerationStatus

if TYPE_CHECKING:
    from src.modules.comments.models import Comment
    from src.modules.games.models import Game
    from src.modules.likes.models import Like
    from src.modules.platforms.models import Platform
    from src.modules.review_moderation.models import ReviewModeration
    from src.modules.users.models import User


class CompletionStatus(StrEnum):
    COMPLETED = "completed"
    PLAYING = "playing"
    DROPPED = "dropped"
    PLATINUM = "platinum"


class ReviewBase(SQLModel):
    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        validate_by_alias=True,
        validate_by_name=True,
    )

    title: str | None = None
    content: str | None = None
    score: int = Field(ge=1, le=5)
    contains_spoilers: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    game_id: uuid.UUID = Field(foreign_key="game.id", ondelete="CASCADE")
    is_replay: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    hours_played: int | None = Field(default=None, ge=0, le=100000)
    completion_status: CompletionStatus | None = Field(
        default=None, sa_type=String(), nullable=True
    )
    platform_id: uuid.UUID | None = Field(
        foreign_key="platform.id", ondelete="SET NULL", nullable=True, default=None
    )


class Review(ReviewBase, TimestampMixin, table=True):
    id: uuid.UUID = Field(primary_key=True, default_factory=uuid.uuid7)
    user_id: uuid.UUID = Field(foreign_key="users.id", ondelete="CASCADE")
    moderation_status: ModerationStatus = Field(
        default=ModerationStatus.PENDING, sa_type=String(), index=True
    )
    moderation_reason: str | None = None
    content_version: int = Field(default=1)
    moderated_version: int = Field(default=0)
    moderation_enqueued_at: datetime | None = Field(
        sa_type=DateTime(timezone=True), default=None, nullable=True
    )

    user: "User" = Relationship(  # noqa: UP037
        back_populates="reviews"
    )
    game: "Game" = Relationship(  # noqa: UP037
        back_populates="reviews"
    )
    likes: list["Like"] = Relationship(  # noqa: UP037
        back_populates="review", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    comments: list["Comment"] = Relationship(  # noqa: UP037
        back_populates="review", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    moderations: list["ReviewModeration"] = Relationship(  # noqa: UP037
        back_populates="review", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    platform: Optional["Platform"] = Relationship(back_populates="reviews")  # noqa: UP037, UP045

    __table_args__ = (
        UniqueConstraint("user_id", "game_id", name="uq_user_game"),
        CheckConstraint("score >= 1 AND score <= 5", name="check_score"),
        CheckConstraint("hours_played >= 0 AND hours_played <= 100000", name="check_hours_played"),
    )


class ReviewCreate(ReviewBase):
    pass


class ReviewUpdate(ConfigBase):
    title: str | None = None
    content: str | None = None
    score: int | None = Field(ge=1, le=5, default=None)
    contains_spoilers: bool | None = None
    is_replay: bool | None = None
    hours_played: int | None = Field(default=None, ge=0, le=100000)
    platform_id: uuid.UUID | None = None
    completion_status: CompletionStatus | None = None
