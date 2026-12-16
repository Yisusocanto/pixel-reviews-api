from typing import Annotated

from fastapi import Depends

from src.db.database import SessionDep
from src.modules.developers.dependencies import DeveloperServiceDep
from src.modules.games.repository import GameRepository
from src.modules.games.service import GameService
from src.modules.genres.dependencies import GenreServiceDep
from src.modules.platforms.dependencies import PlatformServiceDep
from src.modules.publisher.dependencies import PublisherServiceDep
from src.modules.stores.dependencies import StoreServiceDep
from src.services.game_catalog.dependencies import GameCatalogDep


def get_game_repository(session: SessionDep) -> GameRepository:
    return GameRepository(session)


GameRepositoryDep = Annotated[GameRepository, Depends(get_game_repository)]


def get_game_service(
    repo: GameRepositoryDep,
    dev_service: DeveloperServiceDep,
    pub_service: PublisherServiceDep,
    store_service: StoreServiceDep,
    genre_service: GenreServiceDep,
    platform_service: PlatformServiceDep,
    game_catalog_service: GameCatalogDep,
) -> GameService:
    return GameService(
        repo=repo,
        dev_service=dev_service,
        pub_service=pub_service,
        store_service=store_service,
        genre_service=genre_service,
        platform_service=platform_service,
        game_catalog_service=game_catalog_service,
    )


GameServiceDep = Annotated[GameService, Depends(get_game_service)]
