import uuid

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.games.models import Game
from src.modules.platforms.models import GamePlatformLink, Platform
from src.modules.reviews.models import CompletionStatus, Review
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


async def _create_game_with_platforms(
    db_session: AsyncSession,
    slug: str = "elden-ring",
    igdb_id: int = 3001,
) -> tuple[Game, Platform, Platform]:
    game = Game(
        title="Elden Ring",
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://example.com/er.jpg",
        description="Open-world action RPG",
    )
    linked_platform = Platform(slug=f"ps5-{igdb_id}", name="PlayStation 5")
    unlinked_platform = Platform(slug=f"switch-{igdb_id}", name="Nintendo Switch")
    db_session.add(game)
    db_session.add(linked_platform)
    db_session.add(unlinked_platform)
    await db_session.commit()
    await db_session.refresh(game)
    await db_session.refresh(linked_platform)
    await db_session.refresh(unlinked_platform)

    link = GamePlatformLink(game_id=game.id, platform_id=linked_platform.id)
    db_session.add(link)
    await db_session.commit()
    return game, linked_platform, unlinked_platform


async def test_create_review_with_play_details_and_platform_validation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    author_token = await _register_user(client, "details@example.com", "details_user")
    other_token = await _register_user(client, "invalid_plat@example.com", "invalid_plat_user")

    game, linked_platform, unlinked_platform = await _create_game_with_platforms(db_session)
    game_id = str(game.id)

    create_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {author_token}"},
        json={
            "gameId": game_id,
            "score": 5,
            "title": "Unforgettable world",
            "content": "Explored every corner and beat every boss.",
            "platformId": str(linked_platform.id),
            "hoursPlayed": 45,
            "completionStatus": "platinum",
            "isReplay": True,
        },
    )
    assert create_res.status_code == 200
    created = create_res.json()
    review_id = created["id"]
    assert created["platformId"] == str(linked_platform.id)
    assert created["platform"] == {
        "id": str(linked_platform.id),
        "slug": linked_platform.slug,
        "name": linked_platform.name,
    }
    assert created["hoursPlayed"] == 45
    assert created["completionStatus"] == "platinum"
    assert created["isReplay"] is True

    detail_res = await client.get(f"/reviews/{review_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["platform"]["id"] == str(linked_platform.id)
    assert detail["hoursPlayed"] == 45
    assert detail["completionStatus"] == "platinum"
    assert detail["isReplay"] is True

    feed_res = await client.get("/reviews")
    assert feed_res.status_code == 200
    matched = next(item for item in feed_res.json()["items"] if item["id"] == review_id)
    assert matched["platform"]["name"] == linked_platform.name
    assert matched["hoursPlayed"] == 45
    assert matched["completionStatus"] == "platinum"
    assert matched["isReplay"] is True

    user_review_res = await client.get(
        f"/reviews/user-review/{game_id}",
        headers={"Authorization": f"Bearer {author_token}"},
    )
    assert user_review_res.status_code == 200
    user_review = user_review_res.json()
    assert user_review["platform"]["id"] == str(linked_platform.id)
    assert user_review["hoursPlayed"] == 45
    assert user_review["completionStatus"] == "platinum"
    assert user_review["isReplay"] is True

    invalid_platform_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {other_token}"},
        json={
            "gameId": game_id,
            "score": 4,
            "platformId": str(unlinked_platform.id),
        },
    )
    assert invalid_platform_res.status_code == 400

    negative_hours_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {other_token}"},
        json={
            "gameId": game_id,
            "score": 4,
            "hoursPlayed": -1,
        },
    )
    assert negative_hours_res.status_code == 422

    excess_hours_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {other_token}"},
        json={
            "gameId": game_id,
            "score": 4,
            "hoursPlayed": 100001,
        },
    )
    assert excess_hours_res.status_code == 422


async def test_update_review_play_details_clear_values_and_skip_moderation(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_moderation_producer: FakeModerationProducer,
) -> None:
    author_token = await _register_user(client, "meta_edit@example.com", "meta_edit_user")
    game, linked_platform, unlinked_platform = await _create_game_with_platforms(
        db_session,
        slug="bloodborne",
        igdb_id=3002,
    )

    create_res = await client.post(
        "/reviews",
        headers={"Authorization": f"Bearer {author_token}"},
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Timeless classic",
            "content": "Incredible atmosphere and combat.",
        },
    )
    assert create_res.status_code == 200
    review_id = create_res.json()["id"]
    initial_published_count = len(fake_moderation_producer.published)

    set_details_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={
            "platformId": str(linked_platform.id),
            "hoursPlayed": 30,
            "completionStatus": "completed",
            "isReplay": True,
        },
    )
    assert set_details_res.status_code == 200
    updated = set_details_res.json()
    assert updated["platformId"] == str(linked_platform.id)
    assert updated["platform"] == {
        "id": str(linked_platform.id),
        "slug": linked_platform.slug,
        "name": linked_platform.name,
    }
    assert updated["hoursPlayed"] == 30
    assert updated["completionStatus"] == "completed"
    assert updated["isReplay"] is True
    assert len(fake_moderation_producer.published) == initial_published_count

    null_replay_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"isReplay": None},
    )
    assert null_replay_res.status_code == 200
    assert null_replay_res.json()["isReplay"] is True

    invalid_platform_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={"platformId": str(unlinked_platform.id)},
    )
    assert invalid_platform_res.status_code == 400

    clear_res = await client.patch(
        f"/reviews/{review_id}",
        headers={"Authorization": f"Bearer {author_token}"},
        json={
            "platformId": None,
            "hoursPlayed": None,
            "completionStatus": None,
            "isReplay": False,
        },
    )
    assert clear_res.status_code == 200
    cleared = clear_res.json()
    assert cleared["platformId"] is None
    assert cleared["platform"] is None
    assert cleared["hoursPlayed"] is None
    assert cleared["completionStatus"] is None
    assert cleared["isReplay"] is False
    assert len(fake_moderation_producer.published) == initial_published_count

    db_session.expire_all()
    db_review = await db_session.get(Review, uuid.UUID(review_id))
    assert db_review is not None
    assert db_review.platform_id is None
    assert db_review.hours_played is None
    assert db_review.completion_status is None
    assert db_review.is_replay is False
    assert CompletionStatus.COMPLETED.value == "completed"
