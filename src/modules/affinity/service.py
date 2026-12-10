import uuid

from fastapi import HTTPException, status

from src.core.settings import settings
from src.modules.affinity.repository import AffinityRepository
from src.modules.affinity.schemas import (
    AffinityGameSummary,
    AffinityGenreSummary,
    AffinityUserSummary,
    CircleRankingItem,
    CircleRankingSummary,
    GameCircleMember,
    GameCircleResponse,
    OutsideCircleSuggestion,
    SideBySideGame,
    UserAffinityResponse,
)
from src.modules.affinity.scoring import (
    MIN_COMMON_GAMES,
    OUTSIDE_CIRCLE_MIN_MATCH,
    compute_affinity_from_aggregates,
    get_agreement_level,
    get_circle_vs_community,
)
from src.modules.users.models import User
from src.schemas.moderation import ModerationStatus


class AffinityService:
    def __init__(self, repo: AffinityRepository):
        self.repo = repo

    @staticmethod
    def _build_profile_photo_url(profile_photo_key: str | None) -> str | None:
        if not profile_photo_key:
            return None
        return f"{settings.CF_PUBLIC_URL.rstrip('/')}/{profile_photo_key}"

    def _to_user_summary(self, user: User) -> AffinityUserSummary:
        return AffinityUserSummary(
            id=user.id,
            username=user.username,
            profile_photo_url=self._build_profile_photo_url(user.profile_photo_key),
        )

    @staticmethod
    def _public_review_id(
        review_id: uuid.UUID, title: str | None, moderation_status: ModerationStatus
    ) -> uuid.UUID | None:
        if (
            title is not None
            and title.strip() != ""
            and moderation_status != ModerationStatus.REJECTED
        ):
            return review_id
        return None

    async def get_user_affinity(
        self, current_user: User, target_user: User
    ) -> UserAffinityResponse:
        if current_user.id == target_user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot compute affinity with yourself",
            )

        common_rows = await self.repo.get_common_rated_games(
            viewer_id=current_user.id, target_id=target_user.id
        )

        side_by_side_all: list[SideBySideGame] = []
        sum_abs_diff = 0
        sum_sq_diff = 0
        loved_game_ids: list[uuid.UUID] = []
        all_common_game_ids: list[uuid.UUID] = []

        for game_id, title, slug, image_url, viewer_score, target_score in common_rows:
            diff = viewer_score - target_score
            gap = abs(diff)
            sum_abs_diff += gap
            sum_sq_diff += diff * diff
            all_common_game_ids.append(game_id)
            if viewer_score >= 4 and target_score >= 4:
                loved_game_ids.append(game_id)

            side_by_side_all.append(
                SideBySideGame(
                    game=AffinityGameSummary(
                        id=game_id,
                        title=title,
                        slug=slug,
                        image_url=image_url,
                    ),
                    viewer_score=viewer_score,
                    target_score=target_score,
                    gap=gap,
                    agreement=get_agreement_level(gap),
                )
            )

        common_games_count = len(side_by_side_all)
        has_enough_data = common_games_count >= MIN_COMMON_GAMES
        match_percentage, avg_gap, tier = compute_affinity_from_aggregates(
            common_count=common_games_count,
            sum_abs_diff=sum_abs_diff,
            sum_sq_diff=sum_sq_diff,
        )

        side_by_side_all.sort(
            key=lambda item: (
                item.gap,
                -(item.viewer_score + item.target_score),
                item.game.title.lower(),
            )
        )
        if len(side_by_side_all) > 50:
            side_by_side = [*side_by_side_all[:25], *side_by_side_all[-25:]]
        else:
            side_by_side = side_by_side_all

        genre_game_ids = loved_game_ids if loved_game_ids else all_common_game_ids
        genre_rows = await self.repo.get_top_genres_for_games(genre_game_ids, limit=6)
        shared_genres = [
            AffinityGenreSummary(id=g_id, name=g_name, slug=g_slug)
            for g_id, g_name, g_slug in genre_rows
        ]

        shared_fav_rows = await self.repo.get_shared_favorite_games(
            viewer_id=current_user.id, target_id=target_user.id
        )
        shared_favorites = [
            AffinityGameSummary(id=g_id, title=g_title, slug=g_slug, image_url=g_img)
            for g_id, g_title, g_slug, g_img in shared_fav_rows
        ]

        following_users = await self.repo.get_following_users(current_user.id)
        following_map = {u.id: u for u in following_users}
        target_is_followed = target_user.id in following_map

        aggregates = await self.repo.get_batch_affinity_aggregates(
            viewer_id=current_user.id,
            candidate_ids=list(following_map.keys()),
        )

        ranked_entries: list[tuple[int, int, float, str, User]] = []
        for uid, followed_user in following_map.items():
            agg = aggregates.get(uid)
            if not agg:
                continue
            c_count, c_abs, c_sq = agg
            c_match, c_gap, _ = compute_affinity_from_aggregates(c_count, c_abs, c_sq)
            if c_match is None or c_gap is None:
                continue
            ranked_entries.append(
                (c_match, c_count, c_gap, followed_user.username.lower(), followed_user)
            )

        ranked_entries.sort(key=lambda entry: (-entry[0], -entry[1], entry[2], entry[3]))

        target_rank: int | None = None
        ranked_items: list[CircleRankingItem] = []
        for idx, (c_match, c_count, _c_gap, _uname, followed_user) in enumerate(
            ranked_entries, start=1
        ):
            is_target = followed_user.id == target_user.id
            if is_target:
                target_rank = idx
            ranked_items.append(
                CircleRankingItem(
                    user=self._to_user_summary(followed_user),
                    match_percentage=c_match,
                    common_games_count=c_count,
                    is_target=is_target,
                )
            )

        if target_rank is not None and target_rank > 6:
            displayed_items = [*ranked_items[:5], ranked_items[target_rank - 1]]
        else:
            displayed_items = ranked_items[:6]

        circle_ranking = CircleRankingSummary(
            target_rank=target_rank,
            total_following=len(following_users),
            ranked_following_count=len(ranked_items),
            target_is_followed=target_is_followed,
            items=displayed_items,
        )

        return UserAffinityResponse(
            target_user=self._to_user_summary(target_user),
            has_enough_data=has_enough_data,
            min_common_games=MIN_COMMON_GAMES,
            common_games_count=common_games_count,
            match_percentage=match_percentage,
            tier=tier,
            avg_gap=avg_gap,
            shared_favorites_count=len(shared_favorites),
            shared_favorites=shared_favorites,
            shared_genres=shared_genres,
            side_by_side=side_by_side,
            circle_ranking=circle_ranking,
        )

    async def get_game_circle(self, current_user: User, game_id: uuid.UUID) -> GameCircleResponse:
        following_users = await self.repo.get_following_users(current_user.id)
        following_ids = [u.id for u in following_users]

        viewer_score = await self.repo.get_viewer_game_score(game_id, current_user.id)
        community_avg_raw = await self.repo.get_game_community_avg(game_id)
        community_avg = (
            round(float(community_avg_raw), 2) if community_avg_raw is not None else None
        )

        circle_reviews = await self.repo.get_game_reviews_by_users(
            game_id=game_id, user_ids=following_ids
        )

        circle_avg = (
            round(sum(r.score for r in circle_reviews) / len(circle_reviews), 2)
            if circle_reviews
            else None
        )
        circle_vs_community = get_circle_vs_community(circle_avg, community_avg)

        circle_user_ids = [r.user_id for r in circle_reviews]
        circle_aggregates = await self.repo.get_batch_affinity_aggregates(
            viewer_id=current_user.id, candidate_ids=circle_user_ids
        )
        circle_follower_ids = await self.repo.get_follower_ids_subset(
            viewer_id=current_user.id, candidate_ids=circle_user_ids
        )

        members: list[GameCircleMember] = []
        for review in circle_reviews:
            agg = circle_aggregates.get(review.user_id)
            c_count = agg[0] if agg else 0
            c_match, _c_gap, _ = (
                compute_affinity_from_aggregates(agg[0], agg[1], agg[2])
                if agg
                else (None, None, None)
            )
            delta = review.score - viewer_score if viewer_score is not None else None
            members.append(
                GameCircleMember(
                    user=self._to_user_summary(review.user),
                    score=review.score,
                    review_id=self._public_review_id(
                        review.id, review.title, review.moderation_status
                    ),
                    delta_vs_viewer=delta,
                    match_percentage=c_match,
                    common_games_count=c_count,
                    follows_you=review.user_id in circle_follower_ids,
                )
            )

        members.sort(
            key=lambda m: (
                m.match_percentage is None,
                -(m.match_percentage or 0),
                -m.common_games_count,
                m.user.username.lower(),
            )
        )

        trust_pick = members[0] if members and members[0].match_percentage is not None else None

        outside_candidates = await self.repo.get_outside_circle_game_candidates(
            game_id=game_id,
            viewer_id=current_user.id,
            exclude_user_ids=following_ids,
            min_common=MIN_COMMON_GAMES,
        )

        qualified_candidates: list[tuple[uuid.UUID, int, uuid.UUID | None, int, int, float]] = []
        for (
            cand_user_id,
            cand_score,
            cand_review_id,
            cand_title,
            cand_mod_status,
            c_count,
            c_abs,
            c_sq,
        ) in outside_candidates:
            c_match, c_gap, _ = compute_affinity_from_aggregates(c_count, c_abs, c_sq)
            if c_match is None or c_gap is None or c_match < OUTSIDE_CIRCLE_MIN_MATCH:
                continue
            qualified_candidates.append(
                (
                    cand_user_id,
                    cand_score,
                    self._public_review_id(cand_review_id, cand_title, cand_mod_status),
                    c_match,
                    c_count,
                    c_gap,
                )
            )

        outside_circle_suggestion: OutsideCircleSuggestion | None = None
        if qualified_candidates:
            cand_ids = [c[0] for c in qualified_candidates]
            cand_users = await self.repo.get_users_by_ids(cand_ids)
            cand_user_map = {u.id: u for u in cand_users}
            cand_follower_ids = await self.repo.get_follower_ids_subset(
                viewer_id=current_user.id, candidate_ids=cand_ids
            )

            sortable_suggestions: list[
                tuple[int, int, int, float, str, User, int, uuid.UUID | None, bool]
            ] = []
            for (
                cand_user_id,
                cand_score,
                pub_review_id,
                c_match,
                c_count,
                c_gap,
            ) in qualified_candidates:
                cand_user = cand_user_map.get(cand_user_id)
                if not cand_user:
                    continue
                follows_you = cand_user_id in cand_follower_ids
                sortable_suggestions.append(
                    (
                        c_match,
                        1 if follows_you else 0,
                        c_count,
                        c_gap,
                        cand_user.username.lower(),
                        cand_user,
                        cand_score,
                        pub_review_id,
                        follows_you,
                    )
                )

            if sortable_suggestions:
                sortable_suggestions.sort(
                    key=lambda item: (-item[0], -item[1], -item[2], item[3], item[4])
                )
                best = sortable_suggestions[0]
                outside_circle_suggestion = OutsideCircleSuggestion(
                    user=self._to_user_summary(best[5]),
                    score=best[6],
                    review_id=best[7],
                    match_percentage=best[0],
                    common_games_count=best[2],
                    follows_you=best[8],
                )

        return GameCircleResponse(
            total_following=len(following_users),
            rated_following_count=len(members),
            circle_avg=circle_avg,
            community_avg=community_avg,
            circle_vs_community=circle_vs_community,
            viewer_score=viewer_score,
            trust_pick=trust_pick,
            members=members,
            outside_circle_suggestion=outside_circle_suggestion,
        )
