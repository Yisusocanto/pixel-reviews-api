import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from src.modules.feed.schemas import FeedType
from src.modules.feed.service import FeedService
from src.modules.games.models import Game
from src.modules.reviews.schemas import ReviewAuthor, ReviewPagination, ReviewResponse
from src.modules.users.models import User, UserRole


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


async def test_get_feed_enriches_follow_relationships_and_preview_likers() -> None:
    viewer_id = uuid.uuid7()
    author_a = uuid.uuid7()
    author_b = uuid.uuid7()
    liker_id = uuid.uuid7()

    review_a = _make_review_response(author_a, "author_a")
    review_b = _make_review_response(author_b, "author_b")
    review_self = _make_review_response(viewer_id, "viewer")

    liker_user = User(
        id=liker_id,
        email="friend_liker@example.com",
        username="friend_liker",
        role=UserRole.USER,
    )

    review_service = AsyncMock()
    review_service.get_all.return_value = ReviewPagination(
        items=[review_a, review_b, review_self],
        page=1,
        total=3,
        total_pages=1,
    )
    follow_service = AsyncMock()
    follow_service.get_relationships.return_value = ({author_a}, {author_b})
    follow_service.get_all_user_following_ids.return_value = [author_a, liker_id]
    like_service = AsyncMock()
    like_service.get_preview_likers.return_value = {review_a.id: [liker_user]}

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
    follow_service.get_all_user_following_ids.assert_awaited_once_with(viewer_id)
    like_service.get_preview_likers.assert_awaited_once_with(
        review_ids=[review_a.id, review_b.id, review_self.id],
        priority_user_ids=[author_a, liker_id],
        exclude_user_id=viewer_id,
    )
    assert res.items[0].user.is_following is True
    assert res.items[0].user.follows_you is False
    assert [u.username for u in res.items[0].preview_likers] == ["friend_liker"]
    assert res.items[1].user.is_following is False
    assert res.items[1].user.follows_you is True
    assert res.items[1].preview_likers == []
    assert res.items[2].user.is_following is False
    assert res.items[2].user.follows_you is False


async def test_get_feed_skips_follow_lookup_for_anonymous_viewer() -> None:
    review = _make_review_response(uuid.uuid7(), "author_a")
    anon_liker = User(
        id=uuid.uuid7(),
        email="anon_liker@example.com",
        username="anon_liker",
        role=UserRole.USER,
    )
    review_service = AsyncMock()
    review_service.get_all.return_value = ReviewPagination(
        items=[review],
        page=1,
        total=1,
        total_pages=1,
    )
    follow_service = AsyncMock()
    like_service = AsyncMock()
    like_service.get_preview_likers.return_value = {review.id: [anon_liker]}

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    res = await feed_service.get_feed(page=1, limit=10, current_user_id=None)

    follow_service.get_relationships.assert_not_awaited()
    follow_service.get_all_user_following_ids.assert_not_awaited()
    like_service.get_preview_likers.assert_awaited_once_with(
        review_ids=[review.id],
        priority_user_ids=[],
        exclude_user_id=None,
    )
    assert res.items[0].user.is_following is False
    assert res.items[0].user.follows_you is False
    assert [u.username for u in res.items[0].preview_likers] == ["anon_liker"]


async def test_get_review_detail_and_likers_enrich_follow_status() -> None:
    viewer_id = uuid.uuid7()
    author_id = uuid.uuid7()
    liker_a = User(
        id=uuid.uuid7(),
        email="liker_a@example.com",
        username="liker_a",
        role=UserRole.USER,
    )
    liker_b = User(
        id=uuid.uuid7(),
        email="liker_b@example.com",
        username="liker_b",
        role=UserRole.USER,
    )

    review_other = _make_review_response(author_id, "author_other")
    review_own = _make_review_response(viewer_id, "viewer")

    review_service = AsyncMock()
    follow_service = AsyncMock()
    follow_service.get_all_user_following_ids.return_value = [author_id]
    like_service = AsyncMock()
    like_service.get_preview_likers.return_value = {review_own.id: [liker_a]}
    like_service.get_review_likers.return_value = ([liker_a, liker_b], None, False)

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
    assert [u.username for u in detail_own.preview_likers] == ["liker_a"]

    follow_service.get_relationships.return_value = ({liker_a.id}, {liker_b.id})
    likers_page = await feed_service.get_review_likers(
        review_id=review_other.id,
        current_user_id=viewer_id,
        cursor=None,
        limit=20,
    )
    assert [u.username for u in likers_page.users] == ["liker_a", "liker_b"]
    assert likers_page.users[0].following is True
    assert likers_page.users[0].follows_you is False
    assert likers_page.users[1].following is False
    assert likers_page.users[1].follows_you is True
    assert likers_page.has_more is False


async def test_get_feed_following_requires_authentication() -> None:
    review_service = AsyncMock()
    follow_service = AsyncMock()
    like_service = AsyncMock()

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    with pytest.raises(HTTPException) as exc_info:
        await feed_service.get_feed(
            page=1,
            limit=10,
            current_user_id=None,
            feed_type=FeedType.FOLLOWING,
        )

    assert exc_info.value.status_code == 401
    follow_service.get_all_user_following_ids.assert_not_awaited()
    review_service.get_all.assert_not_awaited()


async def test_get_feed_following_returns_empty_when_not_following_anyone() -> None:
    viewer_id = uuid.uuid7()
    review_service = AsyncMock()
    follow_service = AsyncMock()
    follow_service.get_all_user_following_ids.return_value = []
    like_service = AsyncMock()

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    res = await feed_service.get_feed(
        page=1,
        limit=10,
        current_user_id=viewer_id,
        feed_type=FeedType.FOLLOWING,
    )

    assert res.items == []
    assert res.page == 1
    assert res.total == 0
    assert res.total_pages == 0
    follow_service.get_all_user_following_ids.assert_awaited_once_with(target_user_id=viewer_id)
    review_service.get_all.assert_not_awaited()
    like_service.get_preview_likers.assert_not_awaited()


async def test_get_feed_following_filters_by_followed_authors_and_reuses_following_ids() -> None:
    viewer_id = uuid.uuid7()
    author_a = uuid.uuid7()
    review_a = _make_review_response(author_a, "author_a")

    review_service = AsyncMock()
    review_service.get_all.return_value = ReviewPagination(
        items=[review_a],
        page=1,
        total=1,
        total_pages=1,
    )
    follow_service = AsyncMock()
    follow_service.get_all_user_following_ids.return_value = [author_a]
    follow_service.get_relationships.return_value = ({author_a}, set())
    like_service = AsyncMock()
    like_service.get_preview_likers.return_value = {}

    feed_service = FeedService(
        review_service=review_service,
        follow_service=follow_service,
        like_service=like_service,
    )

    res = await feed_service.get_feed(
        page=1,
        limit=10,
        current_user_id=viewer_id,
        feed_type=FeedType.FOLLOWING,
    )

    follow_service.get_all_user_following_ids.assert_awaited_once_with(target_user_id=viewer_id)
    review_service.get_all.assert_awaited_once_with(
        page=1,
        limit=10,
        current_user_id=viewer_id,
        author_ids=[author_a],
    )
    like_service.get_preview_likers.assert_awaited_once_with(
        review_ids=[review_a.id],
        priority_user_ids=[author_a],
        exclude_user_id=viewer_id,
    )
    assert len(res.items) == 1
    assert res.items[0].user.is_following is True
