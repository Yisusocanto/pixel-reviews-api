import uuid

from fastapi import HTTPException, status

from src.core.settings import settings
from src.modules.follows.models import Follow
from src.modules.follows.repository import FollowRepository
from src.modules.follows.schemas import FollowSummary
from src.modules.notifications.models import CreateNotification, EntityType, NotificationType
from src.modules.notifications.service import NotificationService
from src.modules.users.models import User
from src.modules.users.schemas import SimpleUserWithFollow, UserCursorPagination


class FollowService:
    def __init__(self, repo: FollowRepository, notification_service: NotificationService):
        self.repo = repo
        self.notification_service = notification_service

    @staticmethod
    def _build_profile_photo_url(profile_photo_key: str | None) -> str | None:
        if not profile_photo_key:
            return None
        return f"{settings.CF_PUBLIC_URL.rstrip('/')}/{profile_photo_key}"

    async def get_relationships(
        self, viewer_id: uuid.UUID, target_ids: list[uuid.UUID]
    ) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
        return await self.repo.get_relationships(viewer_id=viewer_id, target_ids=target_ids)

    async def follow(self, current_user: User, target_user: User) -> None:
        if target_user.id == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot follow yourself",
            )
        follow = Follow(follower_id=current_user.id, following_id=target_user.id)
        created = await self.repo.add(follow)
        if created:
            notification = CreateNotification(
                recipient_id=target_user.id,
                actor_id=current_user.id,
                type=NotificationType.NEW_FOLLOWER,
                entity_id=follow.id,
                entity_type=EntityType.FOLLOW,
                metadata_info={"actorUsername": current_user.username},
            )
            await self.notification_service.add(notification)

    async def unfollow(self, current_user: User, target_user: User) -> None:
        if target_user.id == current_user.id:
            return
        await self.repo.remove(follower_id=current_user.id, following_id=target_user.id)

    async def get_user_followers(
        self,
        target_user: User,
        current_user: User | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = 20,
    ) -> UserCursorPagination:
        rows = await self.repo.get_followers(
            target_user_id=target_user.id, cursor=cursor, limit=limit
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = page_rows[-1].id if has_more and page_rows else None

        following_ids: set[uuid.UUID] = set()
        follower_ids: set[uuid.UUID] = set()
        if current_user and page_rows:
            following_ids, follower_ids = await self.repo.get_relationships(
                viewer_id=current_user.id,
                target_ids=[row.follower_id for row in page_rows],
            )

        users = [
            SimpleUserWithFollow(
                id=row.follower.id,
                username=row.follower.username,
                profile_photo_url=self._build_profile_photo_url(row.follower.profile_photo_key),
                follows_you=row.follower.id in follower_ids,
                following=row.follower.id in following_ids,
            )
            for row in page_rows
        ]

        return UserCursorPagination(users=users, next_cursor=next_cursor, has_more=has_more)

    async def get_all_user_following_ids(
        self, target_user_id: uuid.UUID | None = None
    ) -> list[uuid.UUID]:
        if not target_user_id:
            return []
        return list(await self.repo.get_all_following_ids(target_user_id=target_user_id))

    async def get_user_following(
        self,
        target_user: User,
        current_user: User | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = 20,
    ) -> UserCursorPagination:
        rows = await self.repo.get_following(
            target_user_id=target_user.id, cursor=cursor, limit=limit
        )
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = page_rows[-1].id if has_more and page_rows else None

        following_ids: set[uuid.UUID] = set()
        follower_ids: set[uuid.UUID] = set()
        if current_user and page_rows:
            following_ids, follower_ids = await self.repo.get_relationships(
                viewer_id=current_user.id,
                target_ids=[row.following_id for row in page_rows],
            )

        users = [
            SimpleUserWithFollow(
                id=row.following.id,
                username=row.following.username,
                profile_photo_url=self._build_profile_photo_url(row.following.profile_photo_key),
                follows_you=row.following.id in follower_ids,
                following=row.following.id in following_ids,
            )
            for row in page_rows
        ]

        return UserCursorPagination(users=users, next_cursor=next_cursor, has_more=has_more)

    async def get_follow_summary(
        self, target_user: User, current_user: User | None
    ) -> FollowSummary:
        follows_you = False
        following = False

        if current_user and target_user.id != current_user.id:
            following_ids, follower_ids = await self.repo.get_relationships(
                viewer_id=current_user.id, target_ids=[target_user.id]
            )
            following = target_user.id in following_ids
            follows_you = target_user.id in follower_ids

        total_followers, total_following = await self.repo.count_follows(
            target_user_id=target_user.id
        )

        return FollowSummary(
            total_following=total_following,
            total_followers=total_followers,
            follows_you=follows_you,
            following=following,
        )
