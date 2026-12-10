import uuid

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.games.models import Game
from src.modules.reviews.models import Review
from tests.conftest import FakeModerationProducer


async def _register_user(client: AsyncClient, email: str, username: str) -> str:
    res = await client.post(
        "/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "Password123",
        },
    )
    assert res.status_code == 201
    return res.json()["access_token"]


async def _create_game(
    db_session: AsyncSession, slug: str = "outer-wilds", igdb_id: int = 2001
) -> Game:
    game = Game(
        title="Outer Wilds",
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://example.com/ow.jpg",
        description="Space exploration mystery",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def test_create_review_with_and_without_spoilers(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    spoiler_token = await _register_user(client, "spoiler@example.com", "spoiler_user")
    clean_token = await _register_user(client, "clean@example.com", "clean_user")
    rating_token = await _register_user(client, "rating@example.com", "rating_user")

    game = await _create_game(db_session)
    game_id = str(game.id)

    spoiler_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {spoiler_token}"},
        json={
            "gameId": game_id,
            "score": 5,
            "title": "The ending twist",
            "content": "The sun explodes every 22 minutes.",
            "containsSpoilers": True,
        },
    )
    assert spoiler_res.status_code == 200
    spoiler_data = spoiler_res.json()
    assert spoiler_data["containsSpoilers"] is True
    spoiler_id = spoiler_data["id"]

    detail_res = await client.get(f"/reviews/{spoiler_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["containsSpoilers"] is True

    feed_res = await client.get("/reviews")
    assert feed_res.status_code == 200
    feed_items = feed_res.json()["items"]
    matched = next(item for item in feed_items if item["id"] == spoiler_id)
    assert matched["containsSpoilers"] is True

    user_review_res = await client.get(
        f"/reviews/user-review/{game_id}",
        headers={"Authorization": f"Bearer {spoiler_token}"},
    )
    assert user_review_res.status_code == 200
    assert user_review_res.json()["containsSpoilers"] is True

    clean_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {clean_token}"},
        json={
            "gameId": game_id,
            "score": 4,
            "title": "Spoiler free",
            "content": "Great exploration without revealing anything.",
        },
    )
    assert clean_res.status_code == 200
    assert clean_res.json()["containsSpoilers"] is False

    rating_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {rating_token}"},
        json={
            "gameId": game_id,
            "score": 5,
            "containsSpoilers": True,
        },
    )
    assert rating_res.status_code == 200
    assert rating_res.json()["containsSpoilers"] is False


async def test_update_review_spoilers_toggle_null_and_clear_text(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_moderation_producer: FakeModerationProducer,
) -> None:
    author_token = await _register_user(client, "editor@example.com", "editor_user")
    game = await _create_game(db_session, slug="signalis", igdb_id=2002)

    create_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {author_token}"},
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Deep story",
            "content": "Incredible atmosphere and narrative.",
            "containsSpoilers": False,
        },
    )
    assert create_res.status_code == 200
    review_id = create_res.json()["id"]
    assert create_res.json()["containsSpoilers"] is False
    initial_published_count = len(fake_moderation_producer.published)

    toggle_on_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"containsSpoilers": True},
    )
    assert toggle_on_res.status_code == 200
    assert toggle_on_res.json()["containsSpoilers"] is True
    assert len(fake_moderation_producer.published) == initial_published_count

    db_session.expire_all()
    db_review = await db_session.get(Review, uuid.UUID(review_id))
    assert db_review is not None
    assert db_review.contains_spoilers is True
    assert db_review.content_version == 1

    null_patch_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"containsSpoilers": None},
    )
    assert null_patch_res.status_code == 200
    assert null_patch_res.json()["containsSpoilers"] is True

    toggle_off_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"containsSpoilers": False},
    )
    assert toggle_off_res.status_code == 200
    assert toggle_off_res.json()["containsSpoilers"] is False
    assert len(fake_moderation_producer.published) == initial_published_count

    re_enable_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"containsSpoilers": True},
    )
    assert re_enable_res.status_code == 200
    assert re_enable_res.json()["containsSpoilers"] is True

    clear_text_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"title": None, "content": None},
    )
    assert clear_text_res.status_code == 200
    assert clear_text_res.json()["containsSpoilers"] is False
