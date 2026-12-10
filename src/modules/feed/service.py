import uuid

from fastapi import HTTPException, status

from src.modules.feed.schemas import FeedType
from src.modules.follows.service import FollowService
from src.modules.likes.service import LikeService
from src.modules.reviews.schemas import ReviewPagination, ReviewResponse
from src.modules.reviews.service import ReviewService
from src.modules.users.models import UserResponse
from src.modules.users.schemas import SimpleUserWithFollow, UserCursorPagination


class FeedService:
    def __init__(
        self,
        review_service: ReviewService,
        follow_service: FollowService,
        like_service: LikeService,
    ):
        self.review_service = review_service
        self.follow_service = follow_service
        self.like_service = like_service

    async def get_feed(
        self,
        page: int,
        limit: int,
        current_user_id: uuid.UUID | None = None,
        feed_type: FeedType = FeedType.COMMUNITY,
    ) -> ReviewPagination:
        author_ids: list[uuid.UUID] | None = None
        preloaded_following_ids: list[uuid.UUID] | None = None

        if feed_type == FeedType.FOLLOWING:
            if current_user_id is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Authentication required for following feed",
                )
            following_ids = await self.follow_service.get_all_user_following_ids(
                target_user_id=current_user_id
            )
            if not following_ids:
                return ReviewPagination(items=[], page=page, total=0, total_pages=0)
            author_ids = following_ids
            preloaded_following_ids = following_ids

        pagination = await self.review_service.get_all(
            page=page,
            limit=limit,
            current_user_id=current_user_id,
            author_ids=author_ids,
        )
        enriched_items = await self._enrich_reviews(
            reviews=pagination.items,
            current_user_id=current_user_id,
            preloaded_following_ids=preloaded_following_ids,
        )

        return pagination.model_copy(update={"items": enriched_items})

    async def get_game_reviews(
        self,
        page: int,
        limit: int,
        game_id: uuid.UUID,
        current_user_id: uuid.UUID | None = None,
    ) -> ReviewPagination:
        pagination = await self.review_service.get_all(
            page=page,
            limit=limit,
            game_id=game_id,
            current_user_id=current_user_id,
        )
        enriched_items = await self._enrich_reviews(
            reviews=pagination.items,
            current_user_id=current_user_id,
        )
        return pagination.model_copy(update={"items": enriched_items})

    async def get_user_reviews(
        self,
        page: int,
        limit: int,
        user_id: uuid.UUID,
        current_user_id: uuid.UUID | None = None,
    ) -> ReviewPagination:
        pagination = await self.review_service.get_all(
            page=page,
            limit=limit,
            user_id=user_id,
            current_user_id=current_user_id,
        )
        enriched_items = await self._enrich_reviews(
            reviews=pagination.items,
            current_user_id=current_user_id,
        )
        return pagination.model_copy(update={"items": enriched_items})

    async def get_review_detail(
        self,
        review_id: uuid.UUID,
        current_user_id: uuid.UUID | None = None,
    ) -> ReviewResponse:
        review = await self.review_service.get_by_id_with_likes(
            review_id=review_id,
            current_user_id=current_user_id,
        )
        enriched = await self._enrich_reviews(
            reviews=[review],
            current_user_id=current_user_id,
        )
        return enriched[0]

    async def get_review_likers(
        self,
        review_id: uuid.UUID,
        current_user_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = 20,
    ) -> UserCursorPagination:
        users, next_cursor, has_more = await self.like_service.get_review_likers(
            review_id=review_id,
            cursor=cursor,
            limit=limit,
        )

        following_ids: set[uuid.UUID] = set()
        follower_ids: set[uuid.UUID] = set()
        if current_user_id and users:
            following_ids, follower_ids = await self.follow_service.get_relationships(
                viewer_id=current_user_id,
                target_ids=[user.id for user in users],
            )

        items = [
            SimpleUserWithFollow(
                id=user.id,
                username=user.username,
                profile_photo_url=UserResponse.model_validate(user).profile_photo_url,
                follows_you=user.id in follower_ids,
                following=user.id in following_ids,
            )
            for user in users
        ]
        return UserCursorPagination(users=items, next_cursor=next_cursor, has_more=has_more)

    async def _enrich_reviews(
        self,
        reviews: list[ReviewResponse],
        current_user_id: uuid.UUID | None,
        preloaded_following_ids: list[uuid.UUID] | None = None,
    ) -> list[ReviewResponse]:
        if not reviews:
            return reviews

        following_ids: set[uuid.UUID] = set()
        follower_ids: set[uuid.UUID] = set()
        all_following_ids: list[uuid.UUID] = []

        if current_user_id:
            author_ids = [r.user_id for r in reviews if r.user_id != current_user_id]
            if author_ids:
                following_ids, follower_ids = await self.follow_service.get_relationships(
                    viewer_id=current_user_id,
                    target_ids=author_ids,
                )

            if preloaded_following_ids is not None:
                all_following_ids = preloaded_following_ids
            else:
                all_following_ids = await self.follow_service.get_all_user_following_ids(
                    current_user_id
                )

        preview_likers = await self.like_service.get_preview_likers(
            review_ids=[r.id for r in reviews],
            priority_user_ids=all_following_ids,
            exclude_user_id=current_user_id,
        )

        return [
            review.model_copy(
                update={
                    "user": review.user.model_copy(
                        update={
                            "is_following": review.user_id in following_ids,
                            "follows_you": review.user_id in follower_ids,
                        }
                    ),
                    "preview_likers": [
                        UserResponse.model_validate(u) for u in preview_likers.get(review.id, [])
                    ],
                }
            )
            for review in reviews
        ]
