import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload
from sqlmodel import col, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.notifications.models import Notification


class NotificationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, noti: Notification) -> bool:
        stmt = (
            insert(Notification)
            .values(
                id=noti.id,
                recipient_id=noti.recipient_id,
                actor_id=noti.actor_id,
                type=noti.type,
                entity_type=noti.entity_type,
                entity_id=noti.entity_id,
                metadata_info=noti.metadata_info,
                read_at=noti.read_at,
                dedupe_key=noti.dedupe_key,
            )
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
        )
        result = await self.session.exec(stmt)
        await self.session.commit()
        return (result.rowcount or 0) > 0

    async def get_by_id(self, noti_id: uuid.UUID) -> Notification | None:
        stmt = (
            select(Notification)
            .where(Notification.id == noti_id)
            .options(selectinload(Notification.recipient), selectinload(Notification.actor))
        )
        result = await self.session.exec(stmt)
        return result.first()

    async def mark_as_read(self, noti: Notification) -> Notification:
        if noti.read_at is None:
            noti.read_at = datetime.now(UTC)
            self.session.add(noti)
            await self.session.commit()
            updated = await self.get_by_id(noti.id)
            return updated or noti
        return noti

    async def read_all(self, recipient_id: uuid.UUID, last_noti_id: uuid.UUID | None = None) -> int:
        stmt = (
            update(Notification)
            .where(
                Notification.recipient_id == recipient_id,
                col(Notification.read_at).is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )
        if last_noti_id is not None:
            stmt = stmt.where(col(Notification.id) <= last_noti_id)
        result = await self.session.exec(stmt)
        await self.session.commit()
        return result.rowcount or 0

    async def count_unread(self, recipient_id: uuid.UUID) -> int:
        stmt = select(func.count(col(Notification.id))).where(
            Notification.recipient_id == recipient_id,
            col(Notification.read_at).is_(None),
        )
        result = await self.session.exec(stmt)
        total = result.first()
        return total if total is not None else 0

    async def get_all(
        self,
        recipient_id: uuid.UUID,
        cursor: uuid.UUID | None = None,
        limit: int = 20,
        unread_only: bool = False,
    ) -> Sequence[Notification]:
        stmt = (
            select(Notification)
            .where(Notification.recipient_id == recipient_id)
            .order_by(col(Notification.id).desc())
            .limit(limit + 1)
            .options(selectinload(Notification.recipient), selectinload(Notification.actor))
        )
        if unread_only:
            stmt = stmt.where(col(Notification.read_at).is_(None))
        if cursor:
            stmt = stmt.where(col(Notification.id) < cursor)

        result = await self.session.exec(stmt)
        return result.all()
