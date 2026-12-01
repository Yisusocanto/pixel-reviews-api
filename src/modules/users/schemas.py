import uuid

from pydantic import EmailStr

from src.modules.users.models import UserResponse
from src.schemas.config_base import ConfigBase
from src.schemas.pagination import Pagination


class UserPagination(Pagination):
    items: list[UserResponse]


class UserReviewStats(ConfigBase):
    avg_rating: float
    total_reviews: int
    total_ratings: int
    rating_distribution: list[dict[str, float]]


class UserStats(UserReviewStats):
    total_likes: int


class SimpleUserWithFollow(ConfigBase):
    id: uuid.UUID
    username: str
    profile_photo_url: str | None = None
    follows_you: bool
    following: bool


class UserCursorPagination(ConfigBase):
    users: list[SimpleUserWithFollow]
    next_cursor: uuid.UUID | None = None
    has_more: bool


class UpdatePasswordRequest(ConfigBase):
    old_password: str
    new_password: str


class ForgotPasswordRequest(ConfigBase):
    email: EmailStr


class ResetPasswordRequest(ConfigBase):
    token: str
    new_password: str
