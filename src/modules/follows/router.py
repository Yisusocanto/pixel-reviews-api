import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from src.modules.auth.dependencies import CurrentUserDep, OptionalCurrentUserDep
from src.modules.follows.dependencies import FollowServiceDep
from src.modules.follows.schemas import FollowSummary
from src.modules.users.dependencies import UserServiceDep
from src.modules.users.schemas import UserCursorPagination

router = APIRouter(prefix="/users", tags=["Follows"])


@router.put("/{username}/follow", status_code=status.HTTP_204_NO_CONTENT)
async def follow(
    service: FollowServiceDep,
    user_service: UserServiceDep,
    current_user: CurrentUserDep,
    username: str,
):
    target_user = await user_service.get_user(username)
    return await service.follow(current_user=current_user, target_user=target_user)


@router.delete("/{username}/follow", status_code=status.HTTP_204_NO_CONTENT)
async def unfollow(
    service: FollowServiceDep,
    user_service: UserServiceDep,
    current_user: CurrentUserDep,
    username: str,
):
    target_user = await user_service.get_user(username)
    return await service.unfollow(current_user=current_user, target_user=target_user)


@router.get("/{username}/followers", response_model=UserCursorPagination)
async def get_followers(
    service: FollowServiceDep,
    user_service: UserServiceDep,
    username: str,
    current_user: OptionalCurrentUserDep = None,
    cursor: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    target_user = await user_service.get_user(username)
    return await service.get_user_followers(
        target_user=target_user,
        current_user=current_user,
        cursor=cursor,
        limit=limit,
    )


@router.get("/{username}/following", response_model=UserCursorPagination)
async def get_following(
    service: FollowServiceDep,
    user_service: UserServiceDep,
    username: str,
    current_user: OptionalCurrentUserDep = None,
    cursor: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    target_user = await user_service.get_user(username)
    return await service.get_user_following(
        target_user=target_user,
        current_user=current_user,
        cursor=cursor,
        limit=limit,
    )


@router.get("/{username}/follow-summary", response_model=FollowSummary)
async def follow_summary(
    service: FollowServiceDep,
    user_service: UserServiceDep,
    username: str,
    user: OptionalCurrentUserDep = None,
):
    target_user = await user_service.get_user(username)
    return await service.get_follow_summary(target_user=target_user, current_user=user)
