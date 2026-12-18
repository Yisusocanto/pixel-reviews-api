import uuid

from pydantic import Field

from src.core.mixins import TimestampMixin
from src.modules.games.models import Game
from src.modules.platforms.models import Platform
from src.modules.reviews.models import ReviewBase
from src.modules.users.models import UserResponse
from src.schemas.moderation import ModerationInfo
from src.schemas.pagination import Pagination


class ReviewAuthor(UserResponse):
    follows_you: bool = False
    is_following: bool = Field(
        default=False,
        validation_alias="is_following",
        serialization_alias="following",
    )


class ReviewResponse(ReviewBase, TimestampMixin):
    id: uuid.UUID
    user_id: uuid.UUID
    likes_count: int = 0
    liked_by_user: bool = False
    preview_likers: list[UserResponse] = Field(default_factory=list)
    comments_count: int = 0
    moderation: ModerationInfo | None = None

    user: ReviewAuthor
    game: Game
    platform: Platform | None = None


class ReviewPagination(Pagination):
    items: list[ReviewResponse]
