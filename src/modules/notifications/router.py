import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from src.modules.auth.dependencies import CurrentUserDep
from src.modules.notifications.dependencies import NotificationServiceDep
from src.modules.notifications.schemas import (
    NotificationCursorPagination,
    NotificationResponse,
    ReadAllRequest,
    ReadAllResponse,
    UnreadCountResponse,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationCursorPagination)
async def get_all(
    service: NotificationServiceDep,
    current_user: CurrentUserDep,
    cursor: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    unread_only: Annotated[bool, Query()] = False,
):
    return await service.get_all(
        current_user_id=current_user.id,
        cursor=cursor,
        limit=limit,
        unread_only=unread_only,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
async def unread_count(
    service: NotificationServiceDep,
    current_user: CurrentUserDep,
):
    return await service.unread_count(current_user_id=current_user.id)


@router.patch("/read-all", response_model=ReadAllResponse)
async def read_all(
    service: NotificationServiceDep,
    current_user: CurrentUserDep,
    data: ReadAllRequest | None = None,
):
    return await service.read_all(
        current_user_id=current_user.id,
        last_noti_id=data.last_noti_id if data else None,
    )


@router.patch("/{noti_id}/read", response_model=NotificationResponse)
async def read_one(
    service: NotificationServiceDep,
    noti_id: uuid.UUID,
    current_user: CurrentUserDep,
):
    return await service.read_one(current_user_id=current_user.id, noti_id=noti_id)
