import uuid

from src.modules.comment_moderation.models import CommentModeration
from src.modules.comment_moderation.repository import CommentModerationRepository
from src.modules.comment_moderation.schemas import (
    AdminModerationCommentItem,
    AdminModerationCommentQueuePagination,
    CommentModerationHistoryItem,
)
from src.modules.comments.models import Comment
from src.modules.comments.service import CommentService
from src.modules.moderation.policy import (
    evaluate_admin_decision,
    evaluate_worker_verdict,
    is_version_appealed,
)
from src.modules.notifications.models import CreateNotification, EntityType, NotificationType
from src.modules.notifications.service import NotificationService
from src.modules.users.models import User
from src.schemas.moderation import (
    AdminDecisionRequest,
    Judge,
    ModerationStatus,
    ModerationVerdictRequest,
    ModerationVerdictResult,
    Verdict,
)


class CommentModerationService:
    def __init__(
        self,
        repo: CommentModerationRepository,
        comment_service: CommentService,
        notification_service: NotificationService | None = None,
    ):
        self.repo = repo
        self.comment_service = comment_service
        self.notification_service = notification_service

    async def create(self, data: ModerationVerdictRequest) -> ModerationVerdictResult:
        comment = await self.comment_service.get_by_id(data.id)
        decision = evaluate_worker_verdict(
            content_version=comment.content_version,
            moderated_version=comment.moderated_version,
            incoming_version=data.version,
            verdict=data.verdict,
            reason=data.reason,
        )
        if decision.result != "applied":
            return ModerationVerdictResult(result=decision.result)

        assert decision.new_status is not None and decision.new_moderated_version is not None
        comment.moderation_reason = decision.new_reason
        comment.moderated_version = decision.new_moderated_version
        comment.moderation_status = decision.new_status

        moderation = CommentModeration(
            comment_id=comment.id,
            content_version=data.version,
            verdict=data.verdict,
            judge=data.judge,
            reason=data.reason,
            scores=data.scores,
        )
        saved_comment = await self.repo.save_verdict(comment, moderation)

        if self.notification_service:
            metadata = {
                "reviewId": str(saved_comment.review_id),
                "reviewTitle": (saved_comment.review.title or "") if saved_comment.review else "",
                "comment": saved_comment.content[:140],
            }
            if moderation.verdict == Verdict.APPROVE and saved_comment.review:
                await self.notification_service.add(
                    CreateNotification(
                        recipient_id=saved_comment.review.user_id,
                        actor_id=saved_comment.user_id,
                        type=NotificationType.REVIEW_COMMENT,
                        entity_id=saved_comment.id,
                        entity_type=EntityType.COMMENT,
                        metadata_info=metadata,
                    )
                )
            elif moderation.verdict == Verdict.REJECT:
                await self.notification_service.add(
                    CreateNotification(
                        recipient_id=saved_comment.user_id,
                        actor_id=None,
                        type=NotificationType.MODERATION_VERDICT,
                        entity_id=saved_comment.id,
                        entity_type=EntityType.COMMENT,
                        metadata_info={
                            **metadata,
                            "verdict": "rejected",
                            "reason": data.reason or "",
                        },
                    )
                )

        return ModerationVerdictResult(result="applied")

    async def get_queue(
        self,
        status_filter: ModerationStatus | None,
        page: int,
        limit: int,
    ) -> AdminModerationCommentQueuePagination:
        offset = (page - 1) * limit
        comments, total = await self.repo.get_moderation_queue(
            status_filter=status_filter,
            offset=offset,
            limit=limit,
        )
        items = [self._to_admin_comment_item(c) for c in comments]
        total_pages = (total - 1 + limit) // limit if total > 0 else 0
        return AdminModerationCommentQueuePagination(
            items=items,
            page=page,
            total=total,
            total_pages=total_pages,
        )

    async def get_history(self, comment_id: uuid.UUID) -> list[CommentModerationHistoryItem]:
        await self.comment_service.get_by_id(comment_id)
        records = await self.repo.get_history_by_comment_id(comment_id)
        return [CommentModerationHistoryItem.model_validate(r) for r in records]

    async def decide(
        self,
        comment_id: uuid.UUID,
        data: AdminDecisionRequest,
        admin_user: User,
    ) -> AdminModerationCommentItem:
        comment = await self.comment_service.get_by_id(comment_id)
        decision = evaluate_admin_decision(
            content_version=comment.content_version,
            expected_version=data.version,
            decision=data.decision,
            requested_reason=data.reason,
            current_reason=comment.moderation_reason,
            entity_label="Comment",
        )

        comment.moderation_status = decision.new_status
        comment.moderation_reason = decision.reason
        comment.moderated_version = decision.moderated_version

        moderation = CommentModeration(
            comment_id=comment.id,
            content_version=comment.content_version,
            verdict=decision.verdict,
            judge=Judge.ADMIN,
            reason=decision.reason,
            scores={},
            admin_id=admin_user.id,
            note=data.note,
        )
        updated_comment = await self.repo.save_verdict(comment, moderation)

        if self.notification_service:
            base_metadata = {
                "reviewId": str(updated_comment.review_id),
                "reviewTitle": (
                    (updated_comment.review.title or "") if updated_comment.review else ""
                ),
                "comment": updated_comment.content[:140],
            }
            if decision.verdict == Verdict.APPROVE:
                if updated_comment.review:
                    await self.notification_service.add(
                        CreateNotification(
                            recipient_id=updated_comment.review.user_id,
                            actor_id=updated_comment.user_id,
                            type=NotificationType.REVIEW_COMMENT,
                            entity_id=updated_comment.id,
                            entity_type=EntityType.COMMENT,
                            metadata_info=base_metadata,
                        )
                    )
                await self.notification_service.add(
                    CreateNotification(
                        recipient_id=updated_comment.user_id,
                        actor_id=None,
                        type=NotificationType.MODERATION_VERDICT,
                        entity_id=updated_comment.id,
                        entity_type=EntityType.COMMENT,
                        metadata_info={
                            **base_metadata,
                            "verdict": "approved",
                            "reason": "",
                        },
                    )
                )
            else:
                await self.notification_service.add(
                    CreateNotification(
                        recipient_id=updated_comment.user_id,
                        actor_id=None,
                        type=NotificationType.MODERATION_VERDICT,
                        entity_id=updated_comment.id,
                        entity_type=EntityType.COMMENT,
                        metadata_info={
                            **base_metadata,
                            "verdict": "rejected",
                            "reason": decision.reason or "",
                        },
                    )
                )

        return self._to_admin_comment_item(updated_comment)

    @staticmethod
    def _to_admin_comment_item(comment: Comment) -> AdminModerationCommentItem:
        sorted_mods = sorted(
            comment.moderations or [],
            key=lambda m: m.created_at,
            reverse=True,
        )
        latest = (
            CommentModerationHistoryItem.model_validate(sorted_mods[0]) if sorted_mods else None
        )
        is_appeal = is_version_appealed(comment.content_version, sorted_mods)
        return AdminModerationCommentItem.model_validate(
            comment,
            update={
                "latest_moderation": latest,
                "is_appeal": is_appeal,
            },
        )
