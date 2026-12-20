from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.games.models import Game
from src.modules.platforms.models import GamePlatformLink, Platform
from src.modules.reviews.models import CompletionStatus, Review
from src.modules.users.models import User
from src.schemas.moderation import ModerationStatus


async def _create_user(db_session: AsyncSession, username: str) -> User:
    user = User(email=f"{username}@example.com", username=username)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _create_game(db_session: AsyncSession, slug: str, igdb_id: int) -> Game:
    game = Game(
        title=f"Game {igdb_id}",
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://example.com/cover.jpg",
        description="Test game",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def test_game_stats_play_details_empty_game(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _create_game(db_session, slug="empty-stats-game", igdb_id=4100)

    res = await client.get("/games/empty-stats-game/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["totalReviews"] == 0
    assert data["playDetails"] == {
        "hours": {
            "avg": None,
            "avgCompleted": None,
            "avgPlatinum": None,
            "sampleSize": 0,
        },
        "completion": {
            "total": 0,
            "breakdown": [
                {"status": "completed", "count": 0, "percentage": 0.0},
                {"status": "platinum", "count": 0, "percentage": 0.0},
                {"status": "playing", "count": 0, "percentage": 0.0},
                {"status": "dropped", "count": 0, "percentage": 0.0},
            ],
        },
        "platforms": {
            "total": 0,
            "breakdown": [],
        },
        "replays": {
            "count": 0,
            "percentage": 0.0,
        },
    }


async def test_game_stats_play_details_aggregation_and_moderation_filtering(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    game = await _create_game(db_session, slug="stats-test-game", igdb_id=4101)
    pc = Platform(slug="pc-4101", name="PC")
    ps5 = Platform(slug="ps5-4101", name="PlayStation 5")
    xbox = Platform(slug="xbox-4101", name="Xbox Series X")
    db_session.add_all([pc, ps5, xbox])
    await db_session.commit()
    for p in (pc, ps5, xbox):
        await db_session.refresh(p)
        db_session.add(GamePlatformLink(game_id=game.id, platform_id=p.id))
    await db_session.commit()

    users = [await _create_user(db_session, f"stats_u{i}") for i in range(6)]
    reviews = [
        Review(
            user_id=users[0].id,
            game_id=game.id,
            score=5,
            hours_played=20,
            completion_status=CompletionStatus.COMPLETED,
            platform_id=ps5.id,
            is_replay=True,
            moderation_status=ModerationStatus.APPROVED,
        ),
        Review(
            user_id=users[1].id,
            game_id=game.id,
            score=4,
            hours_played=30,
            completion_status=CompletionStatus.COMPLETED,
            platform_id=ps5.id,
            is_replay=False,
            moderation_status=ModerationStatus.APPROVED,
        ),
        Review(
            user_id=users[2].id,
            game_id=game.id,
            score=5,
            hours_played=60,
            completion_status=CompletionStatus.PLATINUM,
            platform_id=pc.id,
            is_replay=False,
            moderation_status=ModerationStatus.APPROVED,
        ),
        Review(
            user_id=users[3].id,
            game_id=game.id,
            score=3,
            hours_played=0,
            completion_status=CompletionStatus.PLAYING,
            platform_id=pc.id,
            is_replay=False,
            moderation_status=ModerationStatus.APPROVED,
        ),
        Review(
            user_id=users[4].id,
            game_id=game.id,
            score=2,
            hours_played=None,
            completion_status=CompletionStatus.DROPPED,
            platform_id=None,
            is_replay=False,
            moderation_status=ModerationStatus.APPROVED,
        ),
        Review(
            user_id=users[5].id,
            game_id=game.id,
            score=1,
            hours_played=9999,
            completion_status=CompletionStatus.PLATINUM,
            platform_id=xbox.id,
            is_replay=True,
            moderation_status=ModerationStatus.REJECTED,
        ),
    ]
    db_session.add_all(reviews)
    await db_session.commit()

    res = await client.get("/games/stats-test-game/stats")
    assert res.status_code == 200
    play_details = res.json()["playDetails"]

    assert play_details["hours"] == {
        "avg": 36.7,
        "avgCompleted": 25.0,
        "avgPlatinum": 60.0,
        "sampleSize": 3,
    }
    assert play_details["completion"] == {
        "total": 5,
        "breakdown": [
            {"status": "completed", "count": 2, "percentage": 40.0},
            {"status": "platinum", "count": 1, "percentage": 20.0},
            {"status": "playing", "count": 1, "percentage": 20.0},
            {"status": "dropped", "count": 1, "percentage": 20.0},
        ],
    }
    assert play_details["platforms"] == {
        "total": 4,
        "breakdown": [
            {
                "id": str(pc.id),
                "slug": pc.slug,
                "name": pc.name,
                "count": 2,
                "percentage": 50.0,
            },
            {
                "id": str(ps5.id),
                "slug": ps5.slug,
                "name": ps5.name,
                "count": 2,
                "percentage": 50.0,
            },
        ],
    }
    assert play_details["replays"] == {
        "count": 1,
        "percentage": 20.0,
    }
