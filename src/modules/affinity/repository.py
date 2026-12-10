import uuid
from collections.abc import Sequence

from sqlalchemy.orm import aliased, selectinload
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.affinity.scoring import MIN_COMMON_GAMES
from src.modules.fav_user_games.models import FavUserGame
from src.modules.follows.models import Follow
from src.modules.games.models import Game
from src.modules.genres.models import GameGenreLink, Genre
from src.modules.reviews.models import Review
from src.modules.users.models import User
from src.schemas.moderation import ModerationStatus


class AffinityRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_common_rated_games(
        self, viewer_id: uuid.UUID, target_id: uuid.UUID
    ) -> Sequence[tuple[uuid.UUID, str, str, str, int, int]]:
        r_viewer = aliased(Review)
        r_target = aliased(Review)
        stmt = (
            select(
                Game.id,
                Game.title,
                Game.slug,
                Game.image_url,
                r_viewer.score,
                r_target.score,
            )
            .join(r_viewer, r_viewer.game_id == Game.id)
            .join(r_target, r_target.game_id == Game.id)
            .where(r_viewer.user_id == viewer_id, r_target.user_id == target_id)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_shared_favorite_games(
        self, viewer_id: uuid.UUID, target_id: uuid.UUID
    ) -> Sequence[tuple[uuid.UUID, str, str, str]]:
        f_viewer = aliased(FavUserGame)
        f_target = aliased(FavUserGame)
        stmt = (
            select(Game.id, Game.title, Game.slug, Game.image_url)
            .join(f_viewer, f_viewer.game_id == Game.id)
            .join(f_target, f_target.game_id == Game.id)
            .where(f_viewer.user_id == viewer_id, f_target.user_id == target_id)
            .order_by(col(Game.title).asc())
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_top_genres_for_games(
        self, game_ids: list[uuid.UUID], limit: int = 6
    ) -> Sequence[tuple[uuid.UUID, str, str]]:
        if not game_ids:
            return []
        stmt = (
            select(Genre.id, Genre.name, Genre.slug)
            .join(GameGenreLink, GameGenreLink.genre_id == Genre.id)
            .where(col(GameGenreLink.game_id).in_(game_ids))
            .group_by(Genre.id, Genre.name, Genre.slug)
            .order_by(func.count(GameGenreLink.game_id).desc(), col(Genre.name).asc())
            .limit(limit)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_following_users(self, viewer_id: uuid.UUID) -> Sequence[User]:
        stmt = (
            select(User)
            .join(Follow, Follow.following_id == User.id)
            .where(Follow.follower_id == viewer_id)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_users_by_ids(self, user_ids: list[uuid.UUID]) -> Sequence[User]:
        if not user_ids:
            return []
        stmt = select(User).where(col(User.id).in_(user_ids))
        result = await self.session.exec(stmt)
        return result.all()

    async def get_batch_affinity_aggregates(
        self, viewer_id: uuid.UUID, candidate_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[int, int, int]]:
        if not candidate_ids:
            return {}
        r_viewer = aliased(Review)
        r_other = aliased(Review)
        diff = r_viewer.score - r_other.score
        stmt = (
            select(
                r_other.user_id,
                func.count(r_other.game_id),
                func.sum(func.abs(diff)),
                func.sum(diff * diff),
            )
            .join(r_viewer, r_viewer.game_id == r_other.game_id)
            .where(r_viewer.user_id == viewer_id, col(r_other.user_id).in_(candidate_ids))
            .group_by(r_other.user_id)
        )
        result = await self.session.exec(stmt)
        return {row[0]: (int(row[1]), int(row[2]), int(row[3])) for row in result.all()}

    async def get_game_reviews_by_users(
        self, game_id: uuid.UUID, user_ids: list[uuid.UUID]
    ) -> Sequence[Review]:
        if not user_ids:
            return []
        stmt = (
            select(Review)
            .where(Review.game_id == game_id, col(Review.user_id).in_(user_ids))
            .options(selectinload(Review.user))
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_viewer_game_score(self, game_id: uuid.UUID, viewer_id: uuid.UUID) -> int | None:
        stmt = select(Review.score).where(Review.game_id == game_id, Review.user_id == viewer_id)
        result = await self.session.exec(stmt)
        return result.first()

    async def get_game_community_avg(self, game_id: uuid.UUID) -> float | None:
        stmt = select(func.avg(Review.score)).where(Review.game_id == game_id)
        result = await self.session.exec(stmt)
        return result.first()

    async def get_outside_circle_game_candidates(
        self,
        game_id: uuid.UUID,
        viewer_id: uuid.UUID,
        exclude_user_ids: list[uuid.UUID],
        min_common: int = MIN_COMMON_GAMES,
    ) -> Sequence[tuple[uuid.UUID, int, uuid.UUID, str | None, ModerationStatus, int, int, int]]:
        r_game = aliased(Review)
        r_other = aliased(Review)
        r_viewer = aliased(Review)
        diff = r_viewer.score - r_other.score
        stmt = (
            select(
                r_game.user_id,
                r_game.score,
                r_game.id,
                r_game.title,
                r_game.moderation_status,
                func.count(r_other.game_id),
                func.sum(func.abs(diff)),
                func.sum(diff * diff),
            )
            .join(r_other, r_other.user_id == r_game.user_id)
            .join(
                r_viewer,
                (r_viewer.game_id == r_other.game_id) & (r_viewer.user_id == viewer_id),
            )
            .where(r_game.game_id == game_id, r_game.user_id != viewer_id)
        )
        if exclude_user_ids:
            stmt = stmt.where(col(r_game.user_id).notin_(exclude_user_ids))

        stmt = stmt.group_by(
            r_game.user_id,
            r_game.id,
            r_game.score,
            r_game.title,
            r_game.moderation_status,
        ).having(func.count(r_other.game_id) >= min_common)

        result = await self.session.exec(stmt)
        return result.all()

    async def get_follower_ids_subset(
        self, viewer_id: uuid.UUID, candidate_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if not candidate_ids:
            return set()
        stmt = select(Follow.follower_id).where(
            Follow.following_id == viewer_id,
            col(Follow.follower_id).in_(candidate_ids),
        )
        result = await self.session.exec(stmt)
        return set(result.all())
