from enum import StrEnum

MIN_COMMON_GAMES = 3
OUTSIDE_CIRCLE_MIN_MATCH = 60


class AffinityTier(StrEnum):
    SOULMATES = "soulmates"
    KINDRED = "kindred"
    ALLIES = "allies"
    RIVALS = "rivals"
    OPPOSITES = "opposites"


class AgreementLevel(StrEnum):
    PERFECT = "perfect"
    CLOSE = "close"
    CLASH = "clash"


class CircleComparison(StrEnum):
    ALIGNED = "aligned"
    HIGHER = "higher"
    LOWER = "lower"


def get_affinity_tier(match_percentage: int) -> AffinityTier:
    if match_percentage >= 90:
        return AffinityTier.SOULMATES
    if match_percentage >= 75:
        return AffinityTier.KINDRED
    if match_percentage >= 60:
        return AffinityTier.ALLIES
    if match_percentage >= 40:
        return AffinityTier.RIVALS
    return AffinityTier.OPPOSITES


def get_agreement_level(gap: int) -> AgreementLevel:
    if gap == 0:
        return AgreementLevel.PERFECT
    if gap == 1:
        return AgreementLevel.CLOSE
    return AgreementLevel.CLASH


def get_circle_vs_community(
    circle_avg: float | None, community_avg: float | None
) -> CircleComparison | None:
    if circle_avg is None or community_avg is None:
        return None
    diff = circle_avg - community_avg
    if abs(diff) < 0.25:
        return CircleComparison.ALIGNED
    if diff >= 0.25:
        return CircleComparison.HIGHER
    return CircleComparison.LOWER


def compute_affinity_from_aggregates(
    common_count: int, sum_abs_diff: int, sum_sq_diff: int
) -> tuple[int | None, float | None, AffinityTier | None]:
    if common_count <= 0:
        return None, None, None

    mae = sum_abs_diff / common_count
    avg_gap = round(mae, 1)

    if common_count < MIN_COMMON_GAMES:
        return None, avg_gap, None

    mse = sum_sq_diff / common_count
    penalty = 0.45 * (mae / 4.0) + 0.55 * (mse / 16.0)
    match_pct = max(0, min(100, round(100 * (1.0 - penalty))))
    return match_pct, avg_gap, get_affinity_tier(match_pct)
