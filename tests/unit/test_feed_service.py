import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from src.modules.feed.service import FeedService
from src.modules.games.models import Game
from src.modules.reviews.schemas import ReviewAuthor, ReviewPagination, ReviewResponse
from src.modules.users.models import UserRole


def _make_review_response(user_id: uuid.UUID, username: str) -> ReviewResponse:
    now = datetime.now(UTC)
    return ReviewResponse(
        id=uuid.uuid7(),
        user_id=user_id,
        game_id=uuid.uuid7(),
        title="Great RPG",
        content="Loved the combat.",
        score=5,
        likes_count=3,
        liked_by_user=False,
        comments_count=1,
        created_at=now,
        updated_at=now,
        user=ReviewAuthor(
            id=user_id,
            email=f"{username}@example.com",
            username=username,
            role=UserRole.USER,
            created_at=now,
            updated_at=now,
        ),
        game=Game(
            id=uuid.uuid7(),
            title="Chrono Pixel",
            slug="chrono-pixel",
            igdb_id=1001,
            image_url="https://example.com/cover.jpg",
            description="Classic RPG",
        ),
    )


async def test_get_feed_enriches_follow_relationships_in_batch() -> None:
    viewer_id = uuid.uuid7()
    author_a = uuid.uuid7()
    author_b = uuid.uuid7()

    review_a = _make_review_response(author_a, "author_a")
    review_b = _make_review_response(author_b, "author_b")
    review_self = _make_review_response(viewer_id, "viewer")

    review_service = AsyncMock()
    review_service.get_all.return_value = ReviewPagination(
        items=[review_a, review_b, review_self],
        page=1,
        total=3,
        total_pages=1,
    )
    follow_service = AsyncMock()
    follow_service.get_relationships.return_value = ({author_a}, {author_b})
    like_service = AsyncMock()

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    res = await feed_service.get_feed(page=1, limit=10, current_user_id=viewer_id)

    follow_service.get_relationships.assert_awaited_once_with(
        viewer_id=viewer_id,
        target_ids=[author_a, author_b],
    )
    assert res.items[0].user.is_following is True
    assert res.items[0].user.follows_you is False
    assert res.items[1].user.is_following is False
    assert res.items[1].user.follows_you is True
    assert res.items[2].user.is_following is False
    assert res.items[2].user.follows_you is False


async def test_get_feed_skips_follow_lookup_for_anonymous_viewer() -> None:
    review = _make_review_response(uuid.uuid7(), "author_a")
    review_service = AsyncMock()
    review_service.get_all.return_value = ReviewPagination(
        items=[review],
        page=1,
        total=1,
        total_pages=1,
    )
    follow_service = AsyncMock()
    like_service = AsyncMock()

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    res = await feed_service.get_feed(page=1, limit=10, current_user_id=None)

    follow_service.get_relationships.assert_not_awaited()
    assert res.items[0].user.is_following is False
    assert res.items[0].user.follows_you is False


async def test_get_review_detail_enriches_and_skips_self() -> None:
    viewer_id = uuid.uuid7()
    author_id = uuid.uuid7()

    review_other = _make_review_response(author_id, "author_other")
    review_own = _make_review_response(viewer_id, "viewer")

    review_service = AsyncMock()
    follow_service = AsyncMock()
    like_service = AsyncMock()

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    review_service.get_by_id_with_likes.return_value = review_other
    follow_service.get_relationships.return_value = ({author_id}, {author_id})
    detail_other = await feed_service.get_review_detail(
        review_id=review_other.id,
        current_user_id=viewer_id,
    )
    assert detail_other.user.is_following is True
    assert detail_other.user.follows_you is True
    follow_service.get_relationships.assert_awaited_once_with(
        viewer_id=viewer_id,
        target_ids=[author_id],
    )

    follow_service.get_relationships.reset_mock()
    review_service.get_by_id_with_likes.return_value = review_own
    detail_own = await feed_service.get_review_detail(
        review_id=review_own.id,
        current_user_id=viewer_id,
    )
    follow_service.get_relationships.assert_not_awaited()
    assert detail_own.user.is_following is False
    assert detail_own.user.follows_you is False
