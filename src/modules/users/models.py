import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import ConfigDict, computed_field
from pydantic.alias_generators import to_camel
from sqlalchemy import String
from sqlmodel import Field, Relationship, SQLModel

from src.core.mixins import TimestampMixin
from src.core.settings import settings
from src.modules.fav_user_games.models import FavUserGame
from src.modules.password_reset_tokens.models import PasswordResetToken
from src.modules.review_moderation.models import ReviewModeration
from src.schemas.config_base import ConfigBase

if TYPE_CHECKING:
    from src.modules.comment_moderation.models import CommentModeration
    from src.modules.comments.models import Comment
    from src.modules.follows.models import Follow
    from src.modules.games.models import Game
    from src.modules.likes.models import Like
    from src.modules.notifications.models import Notification
    from src.modules.reports.models import Report
    from src.modules.reviews.models import Review
    from src.modules.wishlists.models import Wishlist


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"


class UserBase(SQLModel):
    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        validate_by_alias=True,
        validate_by_name=True,
    )

    email: str = Field(unique=True, index=True)
    username: str = Field(unique=True, index=True)
    bio: str | None = Field(default=None, max_length=1000)


class User(UserBase, TimestampMixin, table=True):
    __tablename__ = "users"

    id: uuid.UUID = Field(default_factory=uuid.uuid7, primary_key=True)
    hashed_password: str | None = Field(default=None, nullable=True)
    google_id: str | None = Field(default=None, unique=True, index=True)
    profile_photo_key: str | None = Field(default=None)
    role: UserRole = Field(default=UserRole.USER, sa_type=String())

    reviews: list["Review"] = Relationship(  # noqa: UP037
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    wishlist: list["Wishlist"] = Relationship(  # noqa: UP037
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    likes: list["Like"] = Relationship(  # noqa: UP037
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    comments: list["Comment"] = Relationship(  # noqa: UP037
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    password_reset_tokens: "PasswordResetToken" = Relationship(  # noqa: UP037
        back_populates="user", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    fav_games: list[Game] = Relationship(
        back_populates="in_user_fav",
        link_model=FavUserGame,
    )
    moderations: list["ReviewModeration"] = Relationship(  # noqa: UP037
        back_populates="admin",
    )
    comment_moderations: list["CommentModeration"] = Relationship(  # noqa: UP037
        back_populates="admin",
    )
    reports: list["Report"] = Relationship(  # noqa: UP037
        back_populates="reporter", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    following: list[Follow] = Relationship(
        back_populates="follower",
        sa_relationship_kwargs={
            "foreign_keys": "[Follow.follower_id]",
            "cascade": "all, delete-orphan",
        },
    )
    followers: list[Follow] = Relationship(
        back_populates="following",
        sa_relationship_kwargs={
            "foreign_keys": "[Follow.following_id]",
            "cascade": "all, delete-orphan",
        },
    )
    notifications: list[Notification] = Relationship(
        back_populates="recipient",
        sa_relationship_kwargs={
            "foreign_keys": "[Notification.recipient_id]",
            "cascade": "all, delete-orphan",
        },
    )
    events: list[Notification] = Relationship(
        back_populates="actor",
        sa_relationship_kwargs={
            "foreign_keys": "[Notification.actor_id]",
        },
    )


class UserCreate(UserBase):
    password: str


class UserResponse(UserBase):
    id: uuid.UUID
    profile_photo_key: str | None = Field(default=None, exclude=True)
    role: UserRole
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def profile_photo_url(self) -> str | None:
        if not self.profile_photo_key:
            return None
        return f"{settings.CF_PUBLIC_URL.rstrip('/')}/{self.profile_photo_key}"


class UserUpdate(ConfigBase):
    username: str | None = Field(default=None, min_length=3, max_length=50)
    bio: str | None = Field(default=None, max_length=1000)
