import logging
import uuid
from datetime import UTC, datetime

from src.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from src.core.ports import ModerationPublisherPort, TaskSchedulerPort
from src.modules.comment_moderation.models import CommentModeration
from src.modules.comments.models import Comment, CommentCreate, CommentUpdate
from src.modules.comments.repository import CommentRepository
from src.modules.comments.schemas import CommentPagination, CommentResponse
from src.modules.moderation.policy import (
    build_owner_moderation_info,
    can_appeal_content,
    evaluate_content_edit,
)
from src.modules.reviews.service import ReviewService
from src.schemas.moderation import (
    Judge,
    ModerationPayload,
    ModerationStatus,
    ModerationType,
    Verdict,
)

logger = logging.getLogger("comment_service")


class CommentService:
    def __init__(
        self,
        repo: CommentRepository,
        review_service: ReviewService,
        moderation_publisher: ModerationPublisherPort,
        task_scheduler: TaskSchedulerPort,
    ):
        self.repo = repo
        self.review_service = review_service
        self.moderation_publisher = moderation_publisher
        self.task_scheduler = task_scheduler

    async def create(self, data: CommentCreate, user_id: uuid.UUID) -> CommentResponse:
        await self.review_service.get_by_id(data.review_id)

        if not data.content or not data.content.strip():
            raise BusinessRuleError("Content cannot be empty")

        comment = Comment(
            **data.model_dump(),
            user_id=user_id,
            moderation_status=ModerationStatus.PENDING,
            moderation_enqueued_at=datetime.now(UTC),
        )
        new_comment = await self.repo.add(comment)

        payload = ModerationPayload(
            id=new_comment.id,
            version=new_comment.content_version,
            type=ModerationType.COMMENT,
            content=new_comment.content,
        )
        self.task_scheduler.schedule(
            self.moderation_publisher.publish,
            routing_key="moderation.comment.check",
            payload=payload,
        )
        logger.info(
            "[COMMENTS] Enqueued comment %s (v%s) for moderation",
            new_comment.id,
            new_comment.content_version,
        )
        return self._to_comment_response(new_comment, user_id)

    async def get_by_id(self, comment_id: uuid.UUID) -> Comment:
        comment = await self.repo.get_by_id(comment_id)
        if not comment:
            raise NotFoundError("Comment not found.")
        return comment

    async def get_all(
        self,
        page: int,
        limit: int,
        review_id: uuid.UUID,
        current_user_id: uuid.UUID | None = None,
    ) -> CommentPagination:
        offset = (page - 1) * limit
        comments = await self.repo.get_all(
            offset=offset,
            limit=limit,
            review_id=review_id,
            current_user_id=current_user_id,
        )
        total = await self.repo.count_all(
            review_id=review_id,
            current_user_id=current_user_id,
        )
        total_pages = (total - 1 + limit) // limit if total > 0 else 0
        items = [self._to_comment_response(c, current_user_id) for c in comments]

        return CommentPagination(
            items=items,
            total=total,
            total_pages=total_pages,
            page=page,
        )

    async def update(
        self,
        comment_id: uuid.UUID,
        user_id: uuid.UUID,
        new_data: CommentUpdate,
    ) -> CommentResponse:
        comment = await self.get_by_id(comment_id)
        if comment.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        updated_data = new_data.model_dump(exclude_unset=True)
        new_content = updated_data.get("content", comment.content)

        if "content" in updated_data and (not new_content or not new_content.strip()):
            raise BusinessRuleError("Content cannot be empty.")

        payload: ModerationPayload | None = None
        if new_content != comment.content:
            edit_decision = evaluate_content_edit(
                current_status=comment.moderation_status,
                current_content_version=comment.content_version,
                has_text=True,
            )
            comment.content_version = edit_decision.new_content_version
            comment.moderation_status = edit_decision.new_status
            if edit_decision.should_enqueue:
                comment.moderation_enqueued_at = datetime.now(UTC)
                payload = ModerationPayload(
                    id=comment.id,
                    version=comment.content_version,
                    type=ModerationType.COMMENT,
                    content=new_content,
                )

        comment.sqlmodel_update(updated_data)
        updated_comment = await self.repo.add(comment)
        if payload is not None:
            self.task_scheduler.schedule(
                self.moderation_publisher.publish,
                routing_key="moderation.comment.check",
                payload=payload,
            )
            logger.info(
                "[COMMENTS] Comment %s edited to v%s; enqueued for moderation (status=%s)",
                updated_comment.id,
                updated_comment.content_version,
                updated_comment.moderation_status,
            )
        return self._to_comment_response(updated_comment, user_id)

    async def update_moderation_status(
        self, comment: Comment, new_status: ModerationStatus
    ) -> Comment:
        if comment.moderation_status == new_status:
            return comment

        comment.moderation_status = new_status
        return await self.repo.add(comment)

    async def appeal(self, comment_id: uuid.UUID, user_id: uuid.UUID) -> CommentResponse:
        comment = await self.get_by_id(comment_id)
        if comment.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        if not can_appeal_content(
            moderation_status=comment.moderation_status,
            content_version=comment.content_version,
            moderated_version=comment.moderated_version,
            history=comment.moderations or [],
        ):
            raise BusinessRuleError("This comment cannot be appealed.")

        comment.moderation_status = ModerationStatus.NEEDS_REVIEW
        appeal_record = CommentModeration(
            comment_id=comment.id,
            content_version=comment.content_version,
            verdict=Verdict.DOUBT,
            judge=Judge.USER_APPEAL,
            reason=comment.moderation_reason,
            scores={},
        )
        updated_comment = await self.repo.save_appeal(comment, appeal_record)
        logger.info(
            "[COMMENTS] User %s appealed comment %s (v%s)",
            user_id,
            comment.id,
            comment.content_version,
        )
        return self._to_comment_response(updated_comment, user_id)

    async def delete(self, comment_id: uuid.UUID, user_id: uuid.UUID) -> Comment:
        comment = await self.get_by_id(comment_id)
        if comment.user_id != user_id:
            raise ForbiddenError("User not allowed.")

        return await self.repo.delete(comment)

    @classmethod
    def _to_comment_response(
        cls, comment: Comment, current_user_id: uuid.UUID | None
    ) -> CommentResponse:
        return CommentResponse.model_validate(
            comment,
            update={
                "moderation": cls._get_moderation_info(comment, current_user_id),
            },
        )

    @staticmethod
    def _get_moderation_info(comment: Comment, current_user_id: uuid.UUID | None):
        return build_owner_moderation_info(
            owner_id=comment.user_id,
            viewer_id=current_user_id,
            moderation_status=comment.moderation_status,
            moderation_reason=comment.moderation_reason,
            content_version=comment.content_version,
            moderated_version=comment.moderated_version,
            history=comment.moderations or [],
        )
