import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, func
from sqlmodel import CheckConstraint, Field, Relationship, UniqueConstraint
from sqlmodel.main import SQLModel

if TYPE_CHECKING:
    from src.modules.users.models import User


class FollowsBase(SQLModel):
    following_id: uuid.UUID = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now(), "nullable": False},
        index=True,
    )


class Follow(FollowsBase, table=True):
    id: uuid.UUID = Field(primary_key=True, default_factory=uuid.uuid7)
    follower_id: uuid.UUID = Field(foreign_key="users.id", ondelete="CASCADE", index=True)

    following: "User" = Relationship(  # noqa: UP037
        back_populates="followers",
        sa_relationship_kwargs={"foreign_keys": "[Follow.following_id]"},
    )
    follower: "User" = Relationship(  # noqa: UP037
        back_populates="following",
        sa_relationship_kwargs={"foreign_keys": "[Follow.follower_id]"},
    )

    __table_args__ = (
        UniqueConstraint("follower_id", "following_id", name="uq_follower_following"),
        CheckConstraint("follower_id != following_id"),
    )


class CreateFollow(FollowsBase):
    pass
