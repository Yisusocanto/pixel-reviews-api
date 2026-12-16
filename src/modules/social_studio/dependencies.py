from typing import Annotated

from fastapi import Depends

from src.db.database import SessionDep
from src.modules.social_studio.repository import SocialStudioRepository
from src.modules.social_studio.service import SocialStudioService
from src.services.ai.dependencies import AiStudioDep
from src.services.storage.dependencies import StorageServiceDep


def get_social_studio_repo(session: SessionDep) -> SocialStudioRepository:
    return SocialStudioRepository(session=session)


SocialStudioRepoDep = Annotated[SocialStudioRepository, Depends(get_social_studio_repo)]


def get_social_studio_service(
    repo: SocialStudioRepoDep,
    ai: AiStudioDep,
    storage: StorageServiceDep,
) -> SocialStudioService:
    return SocialStudioService(repo=repo, ai=ai, storage=storage)


SocialStudioServiceDep = Annotated[SocialStudioService, Depends(get_social_studio_service)]
