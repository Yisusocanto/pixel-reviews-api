import uuid

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.games.models import Game
from src.modules.reviews.models import Review
from src.schemas.moderation import ModerationStatus


async def _register_user(client: AsyncClient, username: str) -> tuple[str, dict[str, str]]:
    res = await client.post(
        "/auth/register",
        json={
            "email": f"{username}@example.com",
            "username": username,
            "password": "Password123",
        },
    )
    assert res.status_code == 201
    data = res.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


async def _create_game(db_session: AsyncSession, slug: str, igdb_id: int, title: str) -> Game:
    game = Game(
        title=title,
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://images.igdb.com/igdb/image/upload/t_cover_big/co1.webp",
        description="Test game.",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def _create_review(
    client: AsyncClient,
    headers: dict[str, str],
    game_id: uuid.UUID,
    title: str,
    content: str,
    score: int = 5,
) -> str:
    res = await client.post(
        "/reviews",
        headers=headers,
        json={
            "gameId": str(game_id),
            "score": score,
            "title": title,
            "content": content,
        },
    )
    assert res.status_code == 200
    return res.json()["id"]


async def test_following_feed_requires_auth(client: AsyncClient) -> None:
    res = await client.get("/reviews", params={"feed": "following"})
    assert res.status_code == 401


async def test_following_feed_returns_empty_when_following_nobody(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, author_headers = await _register_user(client, "feed_author_1")
    _, viewer_headers = await _register_user(client, "feed_viewer_empty")
    game = await _create_game(db_session, slug="feed-game-1", igdb_id=88001, title="Feed Game 1")

    await _create_review(
        client,
        author_headers,
        game.id,
        title="Community review",
        content="Visible in community only.",
    )

    following_res = await client.get(
        "/reviews",
        params={"feed": "following"},
        headers=viewer_headers,
    )
    assert following_res.status_code == 200
    data = following_res.json()
    assert data["items"] == []
    assert data["total"] == 0
    assert data["totalPages"] == 0

    community_res = await client.get(
        "/reviews",
        params={"feed": "community"},
        headers=viewer_headers,
    )
    assert community_res.status_code == 200
    assert community_res.json()["total"] == 1


async def test_following_feed_filters_paginates_and_excludes_rejected(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, followed_a_headers = await _register_user(client, "followed_a")
    _, followed_b_headers = await _register_user(client, "followed_b")
    _, stranger_headers = await _register_user(client, "feed_stranger")
    _, viewer_headers = await _register_user(client, "feed_viewer")

    game_1 = await _create_game(db_session, slug="feed-game-2", igdb_id=88002, title="Feed Game 2")
    game_2 = await _create_game(db_session, slug="feed-game-3", igdb_id=88003, title="Feed Game 3")

    assert (await client.put("/users/followed_a/follow", headers=viewer_headers)).status_code == 204
    assert (await client.put("/users/followed_b/follow", headers=viewer_headers)).status_code == 204

    review_a1 = await _create_review(
        client, followed_a_headers, game_1.id, title="Review A1", content="First followed review"
    )
    review_stranger = await _create_review(
        client, stranger_headers, game_1.id, title="Stranger", content="Should not appear"
    )
    review_b1 = await _create_review(
        client, followed_b_headers, game_1.id, title="Review B1", content="Second followed review"
    )
    review_rejected = await _create_review(
        client, followed_a_headers, game_2.id, title="Rejected", content="Should be hidden"
    )

    rejected_obj = await db_session.get(Review, uuid.UUID(review_rejected))
    assert rejected_obj is not None
    rejected_obj.moderation_status = ModerationStatus.REJECTED
    db_session.add(rejected_obj)
    await db_session.commit()

    page1_res = await client.get(
        "/reviews",
        params={"feed": "following", "page": 1, "limit": 1},
        headers=viewer_headers,
    )
    assert page1_res.status_code == 200
    page1 = page1_res.json()
    assert page1["total"] == 2
    assert page1["totalPages"] == 2
    assert len(page1["items"]) == 1
    assert page1["items"][0]["id"] == review_b1
    assert page1["items"][0]["user"]["following"] is True

    page2_res = await client.get(
        "/reviews",
        params={"feed": "following", "page": 2, "limit": 1},
        headers=viewer_headers,
    )
    assert page2_res.status_code == 200
    page2 = page2_res.json()
    assert page2["total"] == 2
    assert page2["totalPages"] == 2
    assert len(page2["items"]) == 1
    assert page2["items"][0]["id"] == review_a1
    assert page2["items"][0]["user"]["following"] is True

    default_res = await client.get("/reviews", headers=viewer_headers)
    assert default_res.status_code == 200
    default_ids = {item["id"] for item in default_res.json()["items"]}
    assert default_ids == {review_a1, review_stranger, review_b1}

    community_res = await client.get(
        "/reviews",
        params={"feed": "community"},
        headers=viewer_headers,
    )
    assert community_res.status_code == 200
    assert {item["id"] for item in community_res.json()["items"]} == default_ids

    invalid_res = await client.get("/reviews", params={"feed": "invalid"})
    assert invalid_res.status_code == 422
