import uuid

from src.modules.affinity.scoring import AffinityTier, AgreementLevel, CircleComparison
from src.schemas.config_base import ConfigBase


class AffinityUserSummary(ConfigBase):
    id: uuid.UUID
    username: str
    profile_photo_url: str | None = None


class AffinityGameSummary(ConfigBase):
    id: uuid.UUID
    title: str
    slug: str
    image_url: str


class AffinityGenreSummary(ConfigBase):
    id: uuid.UUID
    name: str
    slug: str


class SideBySideGame(ConfigBase):
    game: AffinityGameSummary
    viewer_score: int
    target_score: int
    gap: int
    agreement: AgreementLevel


class CircleRankingItem(ConfigBase):
    user: AffinityUserSummary
    match_percentage: int
    common_games_count: int
    is_target: bool


class CircleRankingSummary(ConfigBase):
    target_rank: int | None = None
    total_following: int
    ranked_following_count: int
    target_is_followed: bool
    items: list[CircleRankingItem]


class UserAffinityResponse(ConfigBase):
    target_user: AffinityUserSummary
    has_enough_data: bool
    min_common_games: int
    common_games_count: int
    match_percentage: int | None = None
    tier: AffinityTier | None = None
    avg_gap: float | None = None
    shared_favorites_count: int
    shared_favorites: list[AffinityGameSummary]
    shared_genres: list[AffinityGenreSummary]
    side_by_side: list[SideBySideGame]
    circle_ranking: CircleRankingSummary


class GameCircleMember(ConfigBase):
    user: AffinityUserSummary
    score: int
    review_id: uuid.UUID | None = None
    delta_vs_viewer: int | None = None
    match_percentage: int | None = None
    common_games_count: int
    follows_you: bool


class OutsideCircleSuggestion(ConfigBase):
    user: AffinityUserSummary
    score: int
    review_id: uuid.UUID | None = None
    match_percentage: int
    common_games_count: int
    follows_you: bool


class GameCircleResponse(ConfigBase):
    total_following: int
    rated_following_count: int
    circle_avg: float | None = None
    community_avg: float | None = None
    circle_vs_community: CircleComparison | None = None
    viewer_score: int | None = None
    trust_pick: GameCircleMember | None = None
    members: list[GameCircleMember]
    outside_circle_suggestion: OutsideCircleSuggestion | None = None
