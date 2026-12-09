import uuid
from collections.abc import Sequence

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload
from sqlmodel import and_, case, col, delete, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.follows.models import Follow


class FollowRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, follow: Follow) -> bool:
        stmt = (
            insert(Follow)
            .values(
                id=follow.id,
                following_id=follow.following_id,
                follower_id=follow.follower_id,
                created_at=follow.created_at,
            )
            .on_conflict_do_nothing(index_elements=["follower_id", "following_id"])
        )
        result = await self.session.exec(stmt)
        await self.session.commit()
        return (result.rowcount or 0) > 0

    async def remove(self, follower_id: uuid.UUID, following_id: uuid.UUID) -> bool:
        stmt = delete(Follow).where(
            Follow.follower_id == follower_id, Follow.following_id == following_id
        )
        result = await self.session.exec(stmt)
        await self.session.commit()
        return (result.rowcount or 0) > 0

    async def get_following_ids(
        self, target_user_id: uuid.UUID, user_ids: list[uuid.UUID]
    ) -> Sequence[uuid.UUID]:
        if not user_ids:
            return []
        stmt = select(Follow.following_id).where(
            Follow.follower_id == target_user_id, col(Follow.following_id).in_(user_ids)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_follower_ids(
        self, target_user_id: uuid.UUID, user_ids: list[uuid.UUID]
    ) -> Sequence[uuid.UUID]:
        if not user_ids:
            return []
        stmt = select(Follow.follower_id).where(
            Follow.following_id == target_user_id, col(Follow.follower_id).in_(user_ids)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_relationships(
        self, viewer_id: uuid.UUID, target_ids: list[uuid.UUID]
    ) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
        unique_ids = [uid for uid in set(target_ids) if uid != viewer_id]
        if not unique_ids:
            return set(), set()

        stmt = select(Follow.follower_id, Follow.following_id).where(
            or_(
                and_(
                    Follow.follower_id == viewer_id,
                    col(Follow.following_id).in_(unique_ids),
                ),
                and_(
                    Follow.following_id == viewer_id,
                    col(Follow.follower_id).in_(unique_ids),
                ),
            )
        )
        result = await self.session.exec(stmt)
        following_ids: set[uuid.UUID] = set()
        follower_ids: set[uuid.UUID] = set()
        for follower_id, following_id in result.all():
            if follower_id == viewer_id:
                following_ids.add(following_id)
            if following_id == viewer_id:
                follower_ids.add(follower_id)
        return following_ids, follower_ids

    async def get_followers(
        self, target_user_id: uuid.UUID, cursor: uuid.UUID | None = None, limit: int = 20
    ) -> Sequence[Follow]:
        stmt = (
            select(Follow)
            .where(Follow.following_id == target_user_id)
            .order_by(col(Follow.id).desc())
            .limit(limit + 1)
            .options(selectinload(Follow.follower))
        )
        if cursor:
            stmt = stmt.where(col(Follow.id) < cursor)

        result = await self.session.exec(stmt)
        return result.all()

    async def get_all_following_ids(self, target_user_id: uuid.UUID) -> Sequence[uuid.UUID]:
        stmt = select(Follow.following_id).where(Follow.follower_id == target_user_id)
        result = await self.session.exec(stmt)
        return result.all()

    async def get_following(
        self, target_user_id: uuid.UUID, cursor: uuid.UUID | None = None, limit: int = 20
    ) -> Sequence[Follow]:
        stmt = (
            select(Follow)
            .where(Follow.follower_id == target_user_id)
            .order_by(col(Follow.id).desc())
            .limit(limit + 1)
            .options(selectinload(Follow.following))
        )
        if cursor:
            stmt = stmt.where(col(Follow.id) < cursor)

        result = await self.session.exec(stmt)
        return result.all()

    async def count_follows(self, target_user_id: uuid.UUID) -> tuple[int, int]:
        followers_count = case((Follow.following_id == target_user_id, 1), else_=0)
        following_count = case((Follow.follower_id == target_user_id, 1), else_=0)

        stmt = select(
            func.coalesce(func.sum(followers_count), 0).label("total_followers"),
            func.coalesce(func.sum(following_count), 0).label("total_following"),
        ).where(or_(Follow.follower_id == target_user_id, Follow.following_id == target_user_id))

        result = await self.session.exec(stmt)
        counts = result.one()
        return counts.total_followers, counts.total_following
