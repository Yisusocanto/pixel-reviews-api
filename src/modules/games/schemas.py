import uuid
from typing import Literal

from src.modules.developers.models import Developer
from src.modules.games.models import GameBase
from src.modules.genres.models import Genre
from src.modules.platforms.models import Platform
from src.modules.publisher.models import Publisher
from src.modules.stores.models import StoreRead
from src.schemas.config_base import ConfigBase
from src.schemas.pagination import Pagination


class GameResponse(GameBase):
    id: uuid.UUID
    developers: list[Developer]
    publishers: list[Publisher]
    stores: list[StoreRead]
    genres: list[Genre]
    platforms: list[Platform]


class GamePagination(Pagination):
    items: list[GameResponse]


class CompletionStatusStat(ConfigBase):
    status: Literal["completed", "playing", "dropped", "platinum"]
    count: int
    percentage: float


class CompletionStats(ConfigBase):
    total: int = 0
    breakdown: list[CompletionStatusStat]


class HoursStats(ConfigBase):
    avg: float | None = None
    avg_completed: float | None = None
    avg_platinum: float | None = None
    sample_size: int = 0


class PlatformStat(ConfigBase):
    id: uuid.UUID
    slug: str
    name: str
    count: int
    percentage: float


class PlatformsStats(ConfigBase):
    total: int = 0
    breakdown: list[PlatformStat]


class ReplayStats(ConfigBase):
    count: int = 0
    percentage: float = 0.0


class GamePlayDetailsStats(ConfigBase):
    hours: HoursStats
    completion: CompletionStats
    platforms: PlatformsStats
    replays: ReplayStats


class GameStats(ConfigBase):
    total_reviews: int
    avg_ratings: float
    rating_distribution: list[dict[str, float]]
    play_details: GamePlayDetailsStats
