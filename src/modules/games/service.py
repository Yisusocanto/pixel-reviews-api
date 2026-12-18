import uuid

from src.core.exceptions import ExternalServiceError, NotFoundError
from src.core.ports import GameCatalogPort
from src.modules.developers.service import DeveloperService
from src.modules.games.models import Game, GameCreate
from src.modules.games.repository import GameRepository
from src.modules.games.schemas import GamePagination, GameResponse
from src.modules.genres.service import GenreService
from src.modules.platforms.service import PlatformService
from src.modules.publisher.service import PublisherService
from src.modules.stores.service import StoreService
from src.schemas.game_catalog import GameSearchPagination


class GameService:
    def __init__(
        self,
        repo: GameRepository,
        dev_service: DeveloperService,
        pub_service: PublisherService,
        store_service: StoreService,
        genre_service: GenreService,
        platform_service: PlatformService,
        game_catalog_service: GameCatalogPort,
    ) -> None:
        self.repo = repo
        self.dev_service = dev_service
        self.pub_service = pub_service
        self.store_service = store_service
        self.genre_service = genre_service
        self.platform_service = platform_service
        self.game_catalog_service = game_catalog_service

    async def search_games(
        self, game_title: str = "", page: int = 1, limit: int = 20
    ) -> GameSearchPagination:
        games = await self.game_catalog_service.search_games(
            game_title=game_title, page=page, limit=limit
        )
        if games is None:
            raise ExternalServiceError("Error fetching games from external service.")

        return games

    async def get_game_detail(self, game_slug: str) -> GameResponse:
        game = await self.repo.get_by_slug(game_slug)
        if game:
            return game

        api_game = await self.game_catalog_service.get_game_details(game_slug)
        if not api_game:
            raise NotFoundError("Game not found.")

        game = await self.repo.get_by_slug(api_game.slug)
        if not game:
            game = await self.repo.get_by_igdb_id(api_game.external_id)
        if game:
            return game

        developers = [
            await self.dev_service.find_or_create(developer) for developer in api_game.developers
        ]
        publishers = [await self.pub_service.find_or_create(pub) for pub in api_game.publishers]
        stores = [await self.store_service.create_or_find(store) for store in api_game.stores]
        genres = [await self.genre_service.find_or_create(genre) for genre in api_game.genres]
        platforms = [
            await self.platform_service.find_or_create(platform) for platform in api_game.platforms
        ]

        new_game = await self.repo.create(
            GameCreate(
                title=api_game.title,
                slug=api_game.slug,
                igdb_id=api_game.external_id,
                description=api_game.description,
                storyline=api_game.storyline,
                critic_score=api_game.critic_score,
                critic_score_count=api_game.critic_score_count,
                igdb_url=api_game.external_url,
                website=api_game.website,
                release_date=api_game.release_date,
                image_url=api_game.image_url,
                background_image=api_game.background_image,
                trailer_youtube_id=api_game.trailer_youtube_id,
                trailer_title=api_game.trailer_title,
                screenshots=api_game.screenshots,
                game_modes=api_game.game_modes,
                themes=api_game.themes,
                player_perspectives=api_game.player_perspectives,
            ),
            developers=developers,
            publishers=publishers,
            stores=stores,
            genres=genres,
            platforms=platforms,
        )
        return new_game

    async def get_all(self, page: int, limit: int) -> GamePagination:
        offset = (page - 1) * limit
        games = await self.repo.get_all(offset, limit)
        total = await self.repo.count_all()
        total_pages = (total - 1 + limit) // limit if total > 0 else 0
        return GamePagination(
            items=list(games),
            total_pages=total_pages,
            page=page,
            total=total,
        )

    async def get_by_id(self, game_id: uuid.UUID) -> Game:
        game = await self.repo.get_by_id(game_id)
        if not game:
            raise NotFoundError("Game not found.")

        return game

    async def has_platform(self, game_id: uuid.UUID, platform_id: uuid.UUID) -> bool:
        return await self.repo.has_platform(game_id=game_id, platform_id=platform_id)
