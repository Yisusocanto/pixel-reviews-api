from typing import Annotated

from fastapi import Depends

from src.modules.feed.service import FeedService
from src.modules.follows.dependencies import FollowServiceDep
from src.modules.likes.dependencies import LikeServiceDep
from src.modules.reviews.dependencies import ReviewServiceDep


def get_feed_service(
    review_service: ReviewServiceDep,
    follow_service: FollowServiceDep,
    like_service: LikeServiceDep,
) -> FeedService:
    return FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )


FeedServiceDep = Annotated[FeedService, Depends(get_feed_service)]
