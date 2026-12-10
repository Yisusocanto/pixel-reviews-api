from src.modules.affinity.scoring import (
    AffinityTier,
    AgreementLevel,
    CircleComparison,
    compute_affinity_from_aggregates,
    get_agreement_level,
    get_circle_vs_community,
)


def test_compute_affinity_below_minimum_common_games() -> None:
    assert compute_affinity_from_aggregates(0, 0, 0) == (None, None, None)
    assert compute_affinity_from_aggregates(1, 0, 0) == (None, 0.0, None)
    assert compute_affinity_from_aggregates(2, 1, 1) == (None, 0.5, None)


def test_compute_affinity_exact_and_near_matches() -> None:
    assert compute_affinity_from_aggregates(3, 0, 0) == (100, 0.0, AffinityTier.SOULMATES)

    match_pct, avg_gap, tier = compute_affinity_from_aggregates(9, 2, 2)
    assert avg_gap == 0.2
    assert match_pct == 97
    assert tier == AffinityTier.SOULMATES


def test_compute_affinity_tiers_and_clashes() -> None:
    match_kindred, gap_kindred, tier_kindred = compute_affinity_from_aggregates(4, 3, 3)
    assert gap_kindred == 0.8
    assert match_kindred is not None and 75 <= match_kindred < 90
    assert tier_kindred == AffinityTier.KINDRED

    match_allies, _, tier_allies = compute_affinity_from_aggregates(4, 7, 15)
    assert match_allies == 67
    assert tier_allies == AffinityTier.ALLIES

    match_rivals, _, tier_rivals = compute_affinity_from_aggregates(3, 7, 17)
    assert match_rivals is not None and 40 <= match_rivals < 60
    assert tier_rivals == AffinityTier.RIVALS

    assert compute_affinity_from_aggregates(3, 12, 48) == (
        0,
        4.0,
        AffinityTier.OPPOSITES,
    )


def test_compute_affinity_symmetry() -> None:
    scores_a = [5, 4, 2, 5]
    scores_b = [5, 3, 4, 5]
    ab_abs = sum(abs(a - b) for a, b in zip(scores_a, scores_b, strict=True))
    ab_sq = sum((a - b) ** 2 for a, b in zip(scores_a, scores_b, strict=True))
    ba_abs = sum(abs(b - a) for a, b in zip(scores_a, scores_b, strict=True))
    ba_sq = sum((b - a) ** 2 for a, b in zip(scores_a, scores_b, strict=True))
    assert compute_affinity_from_aggregates(4, ab_abs, ab_sq) == compute_affinity_from_aggregates(
        4, ba_abs, ba_sq
    )


def test_agreement_and_circle_comparison_helpers() -> None:
    assert get_agreement_level(0) == AgreementLevel.PERFECT
    assert get_agreement_level(1) == AgreementLevel.CLOSE
    assert get_agreement_level(2) == AgreementLevel.CLASH
    assert get_agreement_level(4) == AgreementLevel.CLASH

    assert get_circle_vs_community(None, 4.0) is None
    assert get_circle_vs_community(4.0, None) is None
    assert get_circle_vs_community(4.2, 4.0) == CircleComparison.ALIGNED
    assert get_circle_vs_community(4.5, 4.0) == CircleComparison.HIGHER
    assert get_circle_vs_community(3.5, 4.0) == CircleComparison.LOWER
