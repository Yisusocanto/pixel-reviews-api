from typing import Annotated

from fastapi import Depends, Request

from src.core.ports import CachePort
from src.services.cache.client import RedisCacheService


def get_cache_service(request: Request) -> CachePort:
    redis_client = getattr(request.app.state, "redis", None)
    return RedisCacheService(redis_client=redis_client)


CacheServiceDep = Annotated[CachePort, Depends(get_cache_service)]
