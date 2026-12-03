import uuid

from fastapi import HTTPException, status

from src.modules.likes.models import Like
from src.modules.likes.repository import LikeRepository
from src.modules.notifications.models import CreateNotification, EntityType, NotificationType
from src.modules.notifications.service import NotificationService
from src.modules.reviews.service import ReviewService


class LikeService:
    def __init__(
        self,
        repo: LikeRepository,
        review_service: ReviewService,
        notification_service: NotificationService,
    ):
        self.repo = repo
        self.review_service = review_service
        self.notification_service = notification_service

    async def toggle(self, review_id: uuid.UUID, user_id: uuid.UUID) -> tuple[bool, int]:
        review = await self.review_service.get_by_id(review_id)
        if not review:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found")

        review_user_id = review.user_id
        metadata = {
            "reviewId": str(review.id),
            "reviewTitle": review.title or "",
            "gameTitle": review.game.title if review.game else "",
            "gameSlug": review.game.slug if review.game else "",
        }

        existing_like = await self.repo.get_user_review_like(user_id=user_id, review_id=review_id)
        if not existing_like:
            like = Like(review_id=review_id, user_id=user_id)
            await self.repo.create(like)
            liked = True

            notification = CreateNotification(
                recipient_id=review_user_id,
                actor_id=user_id,
                type=NotificationType.REVIEW_LIKE,
                entity_id=review_id,
                entity_type=EntityType.REVIEW,
                metadata_info=metadata,
            )
            await self.notification_service.add(notification)
        else:
            await self.repo.remove(existing_like)
            liked = False

        likes_count = await self.repo.count_by_review_id(review_id)
        return liked, likes_count

    async def count_user_likes(self, user_id: uuid.UUID) -> int:
        return await self.repo.count_user_likes(user_id)
