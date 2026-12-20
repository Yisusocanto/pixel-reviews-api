import logging
import uuid
from datetime import UTC, datetime

from src.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from src.core.ports import ModerationPublisherPort, TaskSchedulerPort
from src.modules.games.schemas import (
    CompletionStats,
    CompletionStatusStat,
    GamePlayDetailsStats,
    GameStats,
    HoursStats,
    PlatformsStats,
    PlatformStat,
    ReplayStats,
)
from src.modules.games.service import GameService
from src.modules.moderation.policy import (
    build_owner_moderation_info,
    can_appeal_content,
    evaluate_content_edit,
)
from src.modules.review_moderation.models import Judge, ReviewModeration, Verdict
from src.modules.reviews.models import Review, ReviewCreate, ReviewUpdate
from src.modules.reviews.repository import ReviewRepository
from src.modules.reviews.schemas import ReviewAuthor, ReviewPagination, ReviewResponse
from src.modules.users.schemas import UserReviewStats
from src.schemas.moderation import ModerationPayload, ModerationStatus, ModerationType

logger = logging.getLogger("review_service")


class ReviewService:
    def __init__(
        self,
        repo: ReviewRepository,
        game_service: GameService,
        moderation_publisher: ModerationPublisherPort,
        task_scheduler: TaskSchedulerPort,
    ):
        self.repo = repo
        self.game_service = game_service
        self.moderation_publisher = moderation_publisher
        self.task_scheduler = task_scheduler

    def _build_review_response(
        self,
        review: Review,
        likes_count: int,
        is_liked: bool,
        comments_count: int,
        current_user_id: uuid.UUID | None,
    ) -> ReviewResponse:
        author = ReviewAuthor.model_validate(review.user)
        return ReviewResponse.model_validate(
            review,
            update={
                "likes_count": likes_count,
                "liked_by_user": is_liked,
                "comments_count": comments_count,
                "moderation": self._get_moderation_info(review, current_user_id),
                "user": author,
            },
        )

    async def create(self, data: ReviewCreate, user_id: uuid.UUID) -> Review:
        await self.game_service.get_by_id(data.game_id)

        if data.platform_id is not None:
            has_platform = await self.game_service.has_platform(
                game_id=data.game_id, platform_id=data.platform_id
            )
            if not has_platform:
                raise BusinessRuleError("The selected platform is not available for the game.")

        if data.title and not data.content:
            raise BusinessRuleError("Content cannot be empty.")

        review_data = data.model_dump()
        if not data.title and not data.content:
            review_data["contains_spoilers"] = False
            review = Review(
                **review_data,
                moderation_status=ModerationStatus.APPROVED,
                moderated_version=1,
            )
        else:
            review = Review(
                **review_data,
                moderation_status=ModerationStatus.PENDING,
                moderation_enqueued_at=datetime.now(UTC),
            )

        review.user_id = user_id
        new_review = await self.repo.add(review)

        if new_review.title or new_review.content:
            payload = ModerationPayload(
                id=new_review.id,
                version=new_review.content_version,
                type=ModerationType.REVIEW,
                title=new_review.title,
                content=new_review.content,
            )
            self.task_scheduler.schedule(
                self.moderation_publisher.publish,
                routing_key="moderation.review.check",
                payload=payload,
            )
            logger.info(
                "[REVIEWS] Enqueued review %s (v%s) for moderation",
                new_review.id,
                new_review.content_version,
            )
        else:
            logger.info("[REVIEWS] Auto-approved rating-only review %s", new_review.id)
        return new_review

    async def get_by_id_with_likes(
        self, review_id: uuid.UUID, current_user_id: uuid.UUID | None = None
    ) -> ReviewResponse:
        result = await self.repo.get_by_id_with_counters(
            review_id=review_id, current_user_id=current_user_id
        )
        if not result:
            raise NotFoundError("Review not found.")
        review, count, is_liked, comments_count = result

        if (
            review.moderation_status == ModerationStatus.REJECTED
            and review.user_id != current_user_id
        ):
            raise NotFoundError("Review not found.")

        return self._build_review_response(
            review=review,
            likes_count=count,
            is_liked=is_liked,
            comments_count=comments_count,
            current_user_id=current_user_id,
        )

    async def get_by_id(self, review_id: uuid.UUID) -> Review:
        review = await self.repo.get_by_id(review_id)
        if not review:
            raise NotFoundError("Review not found.")

        return review

    async def get_user_game_review(self, game_id: uuid.UUID, user_id: uuid.UUID) -> ReviewResponse:
        game = await self.game_service.get_by_id(game_id)
        result = await self.repo.get_user_game_review(game.id, user_id)
        if not result:
            raise NotFoundError("Review not found.")

        review, count, is_liked, comments_count = result

        return ReviewResponse.model_validate(
            review,
            update={
                "likes_count": count,
                "liked_by_user": is_liked,
                "moderation": self._get_moderation_info(review, user_id),
                "comments_count": comments_count,
            },
        )

    async def get_all(
        self,
        page: int,
        limit: int,
        user_id: uuid.UUID | None = None,
        game_id: uuid.UUID | None = None,
        current_user_id: uuid.UUID | None = None,
        author_ids: list[uuid.UUID] | None = None,
    ) -> ReviewPagination:
        offset = (page - 1) * limit
        result = await self.repo.get_all(
            offset=offset,
            limit=limit,
            user_id=user_id,
            game_id=game_id,
            current_user_id=current_user_id,
            author_ids=author_ids,
        )
        reviews = [
            self._build_review_response(
                review=review,
                likes_count=count,
                is_liked=is_liked,
                comments_count=comments_count,
                current_user_id=current_user_id,
            )
            for review, count, is_liked, comments_count in result
        ]
        total = await self.repo.count_all(
            user_id=user_id,
            game_id=game_id,
            current_user_id=current_user_id,
            author_ids=author_ids,
        )
        total_pages = (total - 1 + limit) // limit if total > 0 else 0

        return ReviewPagination(
            items=reviews,
            page=page,
            total=total,
            total_pages=total_pages,
        )

    async def count_all(
        self,
        user_id: uuid.UUID | None = None,
        game_id: uuid.UUID | None = None,
        current_user_id: uuid.UUID | None = None,
        author_ids: list[uuid.UUID] | None = None,
    ) -> int:
        total = await self.repo.count_all(user_id, game_id, current_user_id, author_ids)
        return total

    async def delete(self, review_id: uuid.UUID, user_id: uuid.UUID) -> Review:
        review = await self.repo.get_by_id(review_id)
        if not review:
            raise NotFoundError("Review not found.")

        if review.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        return await self.repo.delete(review)

    async def update(
        self,
        review_id: uuid.UUID,
        user_id: uuid.UUID,
        data: ReviewUpdate,
    ) -> Review:
        review = await self.repo.get_by_id(review_id)
        if not review:
            raise NotFoundError("Review not found.")

        if review.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        updated_fields = data.model_dump(exclude_unset=True)
        if "platform_id" in updated_fields and updated_fields["platform_id"] is not None:
            has_platform = await self.game_service.has_platform(
                game_id=review.game_id, platform_id=updated_fields["platform_id"]
            )
            if not has_platform:
                raise BusinessRuleError("The selected platform is not available for the game.")
        if "contains_spoilers" in updated_fields and updated_fields["contains_spoilers"] is None:
            updated_fields.pop("contains_spoilers")
        if "is_replay" in updated_fields and updated_fields["is_replay"] is None:
            updated_fields.pop("is_replay")

        new_title = updated_fields.get("title", review.title)
        new_content = updated_fields.get("content", review.content)
        if not new_title and not new_content:
            updated_fields["contains_spoilers"] = False

        if new_title and not new_content:
            raise BusinessRuleError("Content cannot be empty if title is provided.")

        payload: ModerationPayload | None = None
        if new_title != review.title or new_content != review.content:
            edit_decision = evaluate_content_edit(
                current_status=review.moderation_status,
                current_content_version=review.content_version,
                has_text=bool(new_title or new_content),
            )
            review.content_version = edit_decision.new_content_version
            review.moderation_status = edit_decision.new_status
            if edit_decision.new_moderated_version is not None:
                review.moderated_version = edit_decision.new_moderated_version
                logger.info(
                    "[REVIEWS] Review %s (v%s) cleared text; auto-approved",
                    review.id,
                    review.content_version,
                )
            if edit_decision.should_enqueue:
                review.moderation_enqueued_at = datetime.now(UTC)
                payload = ModerationPayload(
                    id=review.id,
                    version=review.content_version,
                    type=ModerationType.REVIEW,
                    title=new_title,
                    content=new_content,
                )

        review.sqlmodel_update(updated_fields)
        updated_review = await self.repo.add(review)
        if payload is not None:
            self.task_scheduler.schedule(
                self.moderation_publisher.publish,
                routing_key="moderation.review.check",
                payload=payload,
            )
            logger.info(
                "[REVIEWS] Review %s edited to v%s; enqueued for moderation (status=%s)",
                updated_review.id,
                updated_review.content_version,
                updated_review.moderation_status,
            )
        return updated_review

    async def update_moderation_status(
        self, review: Review, new_status: ModerationStatus
    ) -> Review:
        if review.moderation_status == new_status:
            return review

        review.moderation_status = new_status
        return await self.repo.add(review)

    async def appeal(self, review_id: uuid.UUID, user_id: uuid.UUID) -> ReviewResponse:
        review = await self.repo.get_by_id(review_id)
        if not review:
            raise NotFoundError("Review not found.")

        if review.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        if not can_appeal_content(
            moderation_status=review.moderation_status,
            content_version=review.content_version,
            moderated_version=review.moderated_version,
            history=review.moderations or [],
        ):
            raise BusinessRuleError("This review cannot be appealed.")

        review.moderation_status = ModerationStatus.NEEDS_REVIEW
        appeal_record = ReviewModeration(
            review_id=review.id,
            content_version=review.content_version,
            verdict=Verdict.DOUBT,
            judge=Judge.USER_APPEAL,
            reason=review.moderation_reason,
            scores={},
        )
        await self.repo.save_appeal(review, appeal_record)
        logger.info(
            "[REVIEWS] User %s appealed review %s (v%s)",
            user_id,
            review.id,
            review.content_version,
        )
        return await self.get_by_id_with_likes(review.id, current_user_id=user_id)

    async def update_moderation_info(
        self,
        review: Review,
        moderation_reason: str | None,
        moderation_version: int,
        moderation_status: ModerationStatus,
    ):
        review.moderation_reason = moderation_reason
        review.moderated_version = moderation_version
        review.moderation_status = moderation_status
        await self.repo.add(review)

    async def game_stats(self, game_id: uuid.UUID):
        total = await self.repo.count_all_ratings(game_id=game_id)
        avg_rating = await self.repo.get_avg_rating(game_id)
        distribution = await self.repo.get_score_distribution(game_id)
        distribution_dict = dict(distribution)
        rating_distribution = [
            {
                "stars": score,
                "percentage": (distribution_dict.get(score, 1) / total) * 100
                if distribution_dict.get(score, 0) != 0
                else 0,
                "count": distribution_dict.get(score, 0),
            }
            for score in range(1, 6)
        ]

        completion_result = await self.repo.get_completion_stats(game_id=game_id)
        completion_distribution_dict = dict(completion_result)
        completion_total = sum(completion_distribution_dict.values())
        completion_breakdown = [
            CompletionStatusStat(
                status=status,
                count=completion_distribution_dict.get(status, 0),
                percentage=round(
                    (completion_distribution_dict.get(status, 0) / completion_total) * 100, 1
                )
                if completion_total > 0
                else 0.0,
            )
            for status in ("completed", "platinum", "playing", "dropped")
        ]

        platforms_result = await self.repo.get_platforms_stats(game_id=game_id)
        platforms_total = sum(count for _, _, _, count in platforms_result)
        platforms_breakdown = [
            PlatformStat(
                id=platform_id,
                slug=slug,
                name=name,
                count=count,
                percentage=round((count / platforms_total) * 100, 1)
                if platforms_total > 0
                else 0.0,
            )
            for platform_id, slug, name, count in platforms_result
        ]

        (
            avg_hours,
            avg_completed,
            avg_platinum,
            hours_sample_size,
            replay_count,
            eligible_total,
        ) = await self.repo.get_hours_and_replay_stats(game_id=game_id)

        hours_stats = HoursStats(
            avg=round(float(avg_hours), 1) if avg_hours is not None else None,
            avg_completed=round(float(avg_completed), 1) if avg_completed is not None else None,
            avg_platinum=round(float(avg_platinum), 1) if avg_platinum is not None else None,
            sample_size=hours_sample_size,
        )
        replay_stats = ReplayStats(
            count=replay_count,
            percentage=round((replay_count / eligible_total) * 100, 1)
            if eligible_total > 0
            else 0.0,
        )

        return GameStats(
            total_reviews=total,
            avg_ratings=avg_rating if avg_rating is not None else 0,
            rating_distribution=rating_distribution,
            play_details=GamePlayDetailsStats(
                hours=hours_stats,
                completion=CompletionStats(
                    total=completion_total,
                    breakdown=completion_breakdown,
                ),
                platforms=PlatformsStats(
                    total=platforms_total,
                    breakdown=platforms_breakdown,
                ),
                replays=replay_stats,
            ),
        )

    async def user_stats(self, user_id: uuid.UUID):
        total_ratings = await self.repo.count_all_ratings(user_id=user_id)
        total_reviews = await self.repo.count_all(user_id=user_id)
        avg_ratings = await self.repo.get_user_avg_rating(user_id=user_id)
        distribution = await self.repo.get_user_score_distribution(user_id=user_id)
        distribution_dict = dict(distribution)
        rating_distribution = [
            {
                "stars": score,
                "percentage": (distribution_dict.get(score, 1) / total_ratings) * 100
                if distribution_dict.get(score, 0) != 0
                else 0,
                "count": distribution_dict.get(score, 0),
            }
            for score in range(1, 6)
        ]
        return UserReviewStats(
            total_reviews=total_reviews,
            total_ratings=total_ratings,
            avg_rating=avg_ratings if avg_ratings is not None else 0,
            rating_distribution=rating_distribution,
        )

    @staticmethod
    def _get_moderation_info(review: Review, current_user_id: uuid.UUID | None):
        return build_owner_moderation_info(
            owner_id=review.user_id,
            viewer_id=current_user_id,
            moderation_status=review.moderation_status,
            moderation_reason=review.moderation_reason,
            content_version=review.content_version,
            moderated_version=review.moderated_version,
            history=review.moderations or [],
        )
