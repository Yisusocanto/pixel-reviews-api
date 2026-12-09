import uuid
from collections.abc import Sequence

from sqlalchemy.orm import selectinload
from sqlmodel import case, col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.likes.models import Like
from src.modules.users.models import User


class LikeRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, like: Like) -> Like:
        self.session.add(like)
        await self.session.flush()
        await self.session.refresh(like)
        return like

    async def remove(self, like: Like) -> None:
        await self.session.delete(like)
        await self.session.flush()

    async def get_user_review_like(self, user_id: uuid.UUID, review_id: uuid.UUID) -> Like | None:
        stmt = select(Like).where(Like.user_id == user_id, Like.review_id == review_id)
        result = await self.session.exec(stmt)
        return result.first()

    async def get_by_id(self, like_id: uuid.UUID) -> Like | None:
        stmt = select(Like).where(Like.id == like_id)
        result = await self.session.exec(stmt)
        return result.first()

    async def count_by_review_id(self, review_id: uuid.UUID) -> int:
        stmt = select(func.count()).select_from(Like).where(Like.review_id == review_id)
        result = await self.session.exec(stmt)
        return result.one()

    async def count_user_likes(self, user_id: uuid.UUID) -> int:
        stmt = select(func.count(col(Like.id))).where(Like.user_id == user_id)
        result = await self.session.exec(stmt)
        total = result.first()
        return total if total is not None else 0

    async def get_preview_likers(
        self,
        review_ids: list[uuid.UUID],
        priority_user_ids: list[uuid.UUID] | None = None,
        exclude_user_id: uuid.UUID | None = None,
        per_review: int = 2,
    ) -> Sequence[tuple[uuid.UUID, User]]:
        if not review_ids:
            return []

        order_by = (
            [
                case((col(Like.user_id).in_(priority_user_ids), 0), else_=1),
                col(Like.created_at).desc(),
            ]
            if priority_user_ids
            else [col(Like.created_at).desc()]
        )

        ranked_stmt = select(
            col(Like.review_id).label("review_id"),
            col(Like.user_id).label("user_id"),
            func.row_number().over(partition_by=col(Like.review_id), order_by=order_by).label("rn"),
        ).where(col(Like.review_id).in_(review_ids))

        if exclude_user_id is not None:
            ranked_stmt = ranked_stmt.where(col(Like.user_id) != exclude_user_id)

        ranked = ranked_stmt.cte("ranked_likers")

        stmt = (
            select(ranked.c.review_id, User)
            .join(User, col(User.id) == ranked.c.user_id)
            .where(ranked.c.rn <= per_review)
            .order_by(ranked.c.review_id, ranked.c.rn)
        )
        result = await self.session.exec(stmt)
        return result.all()

    async def get_review_likers(
        self, review_id: uuid.UUID, cursor: uuid.UUID | None = None, limit: int = 20
    ) -> Sequence[Like]:
        stmt = (
            select(Like)
            .where(Like.review_id == review_id)
            .order_by(col(Like.id).desc())
            .limit(limit + 1)
            .options(selectinload(Like.user))
        )
        if cursor:
            stmt = stmt.where(col(Like.id) < cursor)

        result = await self.session.exec(stmt)
        return result.all()
