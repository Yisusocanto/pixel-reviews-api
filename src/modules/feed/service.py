import uuid

from src.modules.follows.service import FollowService
from src.modules.likes.service import LikeService
from src.modules.reviews.schemas import ReviewPagination, ReviewResponse
from src.modules.reviews.service import ReviewService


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
    ) -> ReviewPagination:
        pagination = await self.review_service.get_all(
            page=page,
            limit=limit,
            current_user_id=current_user_id,
        )
        enriched_items = await self._enrich_reviews(
            reviews=pagination.items,
            current_user_id=current_user_id,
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

    async def _enrich_reviews(
        self,
        reviews: list[ReviewResponse],
        current_user_id: uuid.UUID | None,
    ) -> list[ReviewResponse]:
        if not reviews or current_user_id is None:
            return reviews

        author_ids = [r.user_id for r in reviews if r.user_id != current_user_id]
        if not author_ids:
            return reviews

        following_ids, follower_ids = await self.follow_service.get_relationships(
            viewer_id=current_user_id,
            target_ids=author_ids,
        )

        return [
            review.model_copy(
                update={
                    "user": review.user.model_copy(
                        update={
                            "is_following": review.user_id in following_ids,
                            "follows_you": review.user_id in follower_ids,
                        }
                    )
                }
            )
            for review in reviews
        ]
