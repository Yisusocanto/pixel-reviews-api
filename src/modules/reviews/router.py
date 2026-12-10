import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query

from src.modules.auth.dependencies import CurrentUserDep, OptionalCurrentUserDep
from src.modules.comments.dependencies import CommentServiceDep
from src.modules.comments.schemas import CommentPagination
from src.modules.feed.dependencies import FeedServiceDep
from src.modules.feed.schemas import FeedType
from src.modules.likes.dependencies import LikeServiceDep
from src.modules.likes.schema import LikeToggleResponse
from src.modules.reviews.dependencies import ReviewServiceDep
from src.modules.reviews.models import Review, ReviewCreate, ReviewUpdate
from src.modules.reviews.schemas import ReviewPagination, ReviewResponse
from src.modules.users.schemas import UserCursorPagination

router = APIRouter(
    prefix="/reviews",
    tags=["Reviews"],
)


@router.get("", response_model=ReviewPagination)
async def get_all(
    feed_service: FeedServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1)] = 10,
    current_user: OptionalCurrentUserDep = None,
    feed: Annotated[FeedType, Query()] = FeedType.COMMUNITY,
):
    current_user_id = current_user.id if current_user else None
    return await feed_service.get_feed(
        page=page, limit=limit, current_user_id=current_user_id, feed_type=feed
    )


@router.post("", response_model=ReviewResponse)
async def create(
    data: ReviewCreate,
    service: ReviewServiceDep,
    current_user: CurrentUserDep,
    bg_tasks: BackgroundTasks,
):
    return await service.create(data, current_user.id, bg_tasks)


@router.get("/user-review/{game_id}", response_model=ReviewResponse)
async def get_user_game_review(service: ReviewServiceDep, game_id: uuid.UUID, user: CurrentUserDep):
    return await service.get_user_game_review(game_id, user.id)


@router.get("/{review_id}", response_model=ReviewResponse)
async def get_by_id(
    review_id: uuid.UUID,
    feed_service: FeedServiceDep,
    current_user: OptionalCurrentUserDep = None,
):
    current_user_id = current_user.id if current_user else None
    return await feed_service.get_review_detail(review_id, current_user_id=current_user_id)


@router.delete("/{review_id}", response_model=Review)
async def delete(review_id: uuid.UUID, user: CurrentUserDep, service: ReviewServiceDep):
    return await service.delete(review_id, user_id=user.id)


@router.patch("/{review_id}", response_model=ReviewResponse)
async def update(
    service: ReviewServiceDep,
    review_id: uuid.UUID,
    user: CurrentUserDep,
    data: ReviewUpdate,
    bg_tasks: BackgroundTasks,
):
    return await service.update(review_id=review_id, user_id=user.id, data=data, bg_tasks=bg_tasks)


@router.post("/{review_id}/appeal", response_model=ReviewResponse)
async def appeal_review(
    review_id: uuid.UUID,
    service: ReviewServiceDep,
    current_user: CurrentUserDep,
):
    return await service.appeal(review_id=review_id, user_id=current_user.id)


@router.post("/{review_id}/like", response_model=LikeToggleResponse)
async def toggle_like(
    review_id: uuid.UUID,
    like_service: LikeServiceDep,
    current_user: CurrentUserDep,
):
    liked, likes_count = await like_service.toggle(review_id=review_id, user_id=current_user.id)
    return LikeToggleResponse(liked=liked, likes_count=likes_count)


@router.get("/{review_id}/likes", response_model=UserCursorPagination)
async def get_review_likers(
    review_id: uuid.UUID,
    feed_service: FeedServiceDep,
    cursor: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    current_user: OptionalCurrentUserDep = None,
):
    current_user_id = current_user.id if current_user else None
    return await feed_service.get_review_likers(
        review_id=review_id,
        current_user_id=current_user_id,
        cursor=cursor,
        limit=limit,
    )


@router.get("/{review_id}/comments", response_model=CommentPagination)
async def get_review_comments(
    service: ReviewServiceDep,
    comments_service: CommentServiceDep,
    review_id: uuid.UUID,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1)] = 10,
    current_user: OptionalCurrentUserDep = None,
):
    review = await service.get_by_id(review_id)
    current_user_id = current_user.id if current_user else None
    return await comments_service.get_all(
        page=page,
        limit=limit,
        review_id=review.id,
        current_user_id=current_user_id,
    )
