from typing import Annotated

from fastapi import Depends

from src.modules.affinity.repository import AffinityRepository
from src.modules.affinity.service import AffinityService
from src.modules.auth.dependencies import SessionDep


def get_affinity_repo(session: SessionDep) -> AffinityRepository:
    return AffinityRepository(session)


AffinityRepositoryDep = Annotated[AffinityRepository, Depends(get_affinity_repo)]


def get_affinity_service(repo: AffinityRepositoryDep) -> AffinityService:
    return AffinityService(repo=repo)


AffinityServiceDep = Annotated[AffinityService, Depends(get_affinity_service)]
