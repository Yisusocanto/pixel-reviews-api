from typing import Annotated

from fastapi import Depends

from src.modules.auth.dependencies import SessionDep
from src.modules.comments.repository import CommentRepository
from src.modules.comments.service import CommentService
from src.modules.reviews.dependencies import ReviewServiceDep
from src.services.moderation_producer.dependencies import ModerationPublisherDep
from src.services.task_scheduler.dependencies import TaskSchedulerDep


def get_comment_repository(session: SessionDep) -> CommentRepository:
    return CommentRepository(session)


CommentRepositoryDep = Annotated[CommentRepository, Depends(get_comment_repository)]


def get_comment_service(
    repo: CommentRepositoryDep,
    review_service: ReviewServiceDep,
    moderation_publisher: ModerationPublisherDep,
    task_scheduler: TaskSchedulerDep,
) -> CommentService:
    return CommentService(repo, review_service, moderation_publisher, task_scheduler)


CommentServiceDep = Annotated[CommentService, Depends(get_comment_service)]
