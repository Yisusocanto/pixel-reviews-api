from typing import Annotated

from fastapi import Depends

from src.modules.auth.dependencies import SessionDep
from src.modules.notifications.repository import NotificationRepository
from src.modules.notifications.service import NotificationService


def get_noti_repo(session: SessionDep) -> NotificationRepository:
    return NotificationRepository(session)


NotificationRepositoryDep = Annotated[NotificationRepository, Depends(get_noti_repo)]


def get_noti_service(repo: NotificationRepositoryDep) -> NotificationService:
    return NotificationService(repo=repo)


NotificationServiceDep = Annotated[NotificationService, Depends(get_noti_service)]
