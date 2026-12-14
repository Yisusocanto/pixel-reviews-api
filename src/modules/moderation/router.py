from fastapi import APIRouter, Depends, Request

from src.modules.comment_moderation.dependencies import CommentModerationServiceDep
from src.modules.moderation.dependencies import verify_service_key
from src.modules.review_moderation.dependencies import ReviewModerationServiceDep
from src.schemas.moderation import ModerationVerdictRequest, ModerationVerdictResult
from src.services.moderation_producer.pending import clear_moderation_pending
from src.services.moderation_producer.schemas import ModerationType

router = APIRouter(
    prefix="/internal/moderation",
    tags=["Internal Moderation"],
    dependencies=[Depends(verify_service_key)],
)


@router.post("/verdicts", response_model=ModerationVerdictResult)
async def moderation_verdict(
    request: Request,
    review_moderation_service: ReviewModerationServiceDep,
    comment_moderation_service: CommentModerationServiceDep,
    data: ModerationVerdictRequest,
) -> ModerationVerdictResult:
    match data.type:
        case ModerationType.REVIEW:
            result = await review_moderation_service.create(data)
        case ModerationType.COMMENT:
            result = await comment_moderation_service.create(data)

    redis_client = getattr(request.app.state, "redis", None)
    await clear_moderation_pending(redis_client, data.type, data.id, data.version)
    return result
