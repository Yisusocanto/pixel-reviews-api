from typing import Annotated

from fastapi import Depends, Request

from src.core.ports import GameCatalogPort
from src.core.settings import settings
from src.services.cache.dependencies import CacheServiceDep
from src.services.game_catalog.igdb_client import IgdbGameCatalogService


def get_game_catalog_service(request: Request, cache: CacheServiceDep) -> GameCatalogPort:
    http_client = getattr(request.app.state, "http_client", None)
    return IgdbGameCatalogService(
        api_url=settings.IGDB_API_URL,
        auth_url=settings.TWITCH_AUTH_URL,
        client_id=settings.TWITCH_CLIENT_ID,
        client_secret=settings.TWITCH_CLIENT_SECRET,
        http_client=http_client,
        cache=cache,
    )


GameCatalogDep = Annotated[GameCatalogPort, Depends(get_game_catalog_service)]
