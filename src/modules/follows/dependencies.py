from typing import Annotated

from fastapi import Depends

from src.modules.auth.dependencies import SessionDep
from src.modules.follows.repository import FollowRepository
from src.modules.follows.service import FollowService


def get_follow_repo(session: SessionDep) -> FollowRepository:
    return FollowRepository(session)


FollowRepositoryDep = Annotated[FollowRepository, Depends(get_follow_repo)]


def get_follow_service(repo: FollowRepositoryDep) -> FollowService:
    return FollowService(repo=repo)


FollowServiceDep = Annotated[FollowService, Depends(get_follow_service)]
