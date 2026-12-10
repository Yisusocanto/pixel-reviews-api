import uuid

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.fav_user_games.models import FavUserGame
from src.modules.games.models import Game
from src.modules.genres.models import GameGenreLink, Genre
from src.modules.reviews.models import Review
from src.schemas.moderation import ModerationStatus


async def _register_user(client: AsyncClient, username: str) -> tuple[uuid.UUID, dict[str, str]]:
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
    return uuid.UUID(data["user"]["id"]), {"Authorization": f"Bearer {data['access_token']}"}


async def _create_game(
    db_session: AsyncSession,
    title: str,
    slug: str,
    igdb_id: int,
    genres: list[Genre] | None = None,
) -> Game:
    game = Game(
        title=title,
        slug=slug,
        igdb_id=igdb_id,
        image_url=f"https://example.com/{slug}.jpg",
        description=f"Description for {title}",
    )
    db_session.add(game)
    await db_session.flush()
    for genre in genres or []:
        db_session.add(GameGenreLink(game_id=game.id, genre_id=genre.id))
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def _create_review(
    db_session: AsyncSession,
    user_id: uuid.UUID,
    game_id: uuid.UUID,
    score: int,
    title: str | None = None,
    content: str | None = None,
    moderation_status: ModerationStatus = ModerationStatus.APPROVED,
) -> Review:
    review = Review(
        user_id=user_id,
        game_id=game_id,
        score=score,
        title=title,
        content=content,
        moderation_status=moderation_status,
        moderated_version=1,
    )
    db_session.add(review)
    await db_session.commit()
    await db_session.refresh(review)
    return review


async def test_user_affinity_auth_self_and_not_found(client: AsyncClient) -> None:
    _, alice_headers = await _register_user(client, "alice_aff")

    unauth_res = await client.get("/users/alice_aff/affinity")
    assert unauth_res.status_code == 401

    self_res = await client.get("/users/alice_aff/affinity", headers=alice_headers)
    assert self_res.status_code == 400

    missing_res = await client.get("/users/nobody_here/affinity", headers=alice_headers)
    assert missing_res.status_code == 404


async def test_user_affinity_below_minimum_common_games(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    viewer_id, viewer_headers = await _register_user(client, "viewer_low")
    target_id, _ = await _register_user(client, "target_low")

    action = Genre(name="Action", slug="action")
    rpg = Genre(name="RPG", slug="rpg")
    db_session.add(action)
    db_session.add(rpg)
    await db_session.commit()
    await db_session.refresh(action)
    await db_session.refresh(rpg)

    g1 = await _create_game(db_session, "Hades", "hades", 101, [action])
    g2 = await _create_game(db_session, "Celeste", "celeste", 102, [rpg])

    await _create_review(db_session, viewer_id, g1.id, 5)
    await _create_review(db_session, target_id, g1.id, 5)
    await _create_review(db_session, viewer_id, g2.id, 4)
    await _create_review(db_session, target_id, g2.id, 3)

    db_session.add(FavUserGame(user_id=viewer_id, game_id=g1.id))
    db_session.add(FavUserGame(user_id=target_id, game_id=g1.id))
    await db_session.commit()

    res = await client.get("/users/target_low/affinity", headers=viewer_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["hasEnoughData"] is False
    assert data["minCommonGames"] == 3
    assert data["commonGamesCount"] == 2
    assert data["matchPercentage"] is None
    assert data["tier"] is None
    assert data["avgGap"] == 0.5
    assert data["sharedFavoritesCount"] == 1
    assert [g["slug"] for g in data["sharedFavorites"]] == ["hades"]
    assert [g["slug"] for g in data["sharedGenres"]] == ["action"]
    assert [item["game"]["slug"] for item in data["sideBySide"]] == ["hades", "celeste"]
    assert data["circleRanking"]["targetIsFollowed"] is False
    assert data["circleRanking"]["targetRank"] is None


async def test_user_affinity_full_breakdown_and_circle_ranking(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    viewer_id, viewer_headers = await _register_user(client, "viewer_full")
    nora_id, _ = await _register_user(client, "nora_full")
    sara_id, _ = await _register_user(client, "sara_full")
    marcos_id, _ = await _register_user(client, "marcos_full")
    outsider_id, _ = await _register_user(client, "outsider_full")

    indie = Genre(name="Indie", slug="indie")
    scifi = Genre(name="Sci-Fi", slug="sci-fi")
    db_session.add(indie)
    db_session.add(scifi)
    await db_session.commit()
    await db_session.refresh(indie)
    await db_session.refresh(scifi)

    g1 = await _create_game(db_session, "Hades", "hades-full", 201, [indie])
    g2 = await _create_game(db_session, "Outer Wilds", "outer-wilds-full", 202, [scifi, indie])
    g3 = await _create_game(db_session, "Elden Ring", "elden-ring-full", 203, [scifi])
    g4 = await _create_game(db_session, "Disco Elysium", "disco-elysium-full", 204, [indie])

    for game, v_score, n_score, s_score, m_score, o_score in [
        (g1, 5, 5, 5, 4, 5),
        (g2, 5, 4, 5, 3, 5),
        (g3, 5, 3, 5, 2, 5),
        (g4, 4, 4, 4, 4, 4),
    ]:
        await _create_review(db_session, viewer_id, game.id, v_score)
        await _create_review(db_session, nora_id, game.id, n_score)
        await _create_review(db_session, sara_id, game.id, s_score)
        await _create_review(db_session, marcos_id, game.id, m_score)
        await _create_review(db_session, outsider_id, game.id, o_score)

    await client.put("/users/nora_full/follow", headers=viewer_headers)
    await client.put("/users/sara_full/follow", headers=viewer_headers)
    await client.put("/users/marcos_full/follow", headers=viewer_headers)

    nora_res = await client.get("/users/nora_full/affinity", headers=viewer_headers)
    assert nora_res.status_code == 200
    nora_data = nora_res.json()

    assert nora_data["hasEnoughData"] is True
    assert nora_data["commonGamesCount"] == 4
    assert nora_data["avgGap"] == 0.8
    assert nora_data["matchPercentage"] == 87
    assert nora_data["tier"] == "kindred"
    assert [item["game"]["slug"] for item in nora_data["sideBySide"]] == [
        "hades-full",
        "disco-elysium-full",
        "outer-wilds-full",
        "elden-ring-full",
    ]
    assert [item["agreement"] for item in nora_data["sideBySide"]] == [
        "perfect",
        "perfect",
        "close",
        "clash",
    ]
    assert nora_data["sharedGenres"][0]["slug"] == "indie"

    ranking = nora_data["circleRanking"]
    assert ranking["targetIsFollowed"] is True
    assert ranking["totalFollowing"] == 3
    assert ranking["rankedFollowingCount"] == 3
    assert ranking["targetRank"] == 2
    assert [item["user"]["username"] for item in ranking["items"]] == [
        "sara_full",
        "nora_full",
        "marcos_full",
    ]
    assert ranking["items"][1]["isTarget"] is True

    outsider_res = await client.get("/users/outsider_full/affinity", headers=viewer_headers)
    assert outsider_res.status_code == 200
    outsider_data = outsider_res.json()
    assert outsider_data["matchPercentage"] == 100
    assert outsider_data["tier"] == "soulmates"
    assert outsider_data["circleRanking"]["targetIsFollowed"] is False
    assert outsider_data["circleRanking"]["targetRank"] is None
    assert len(outsider_data["circleRanking"]["items"]) == 3


async def test_game_circle_auth_not_found_and_empty_following(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, viewer_headers = await _register_user(client, "viewer_empty")
    await _create_game(db_session, "Balatro", "balatro", 301)

    unauth_res = await client.get("/games/balatro/circle")
    assert unauth_res.status_code == 401

    missing_res = await client.get("/games/no-such-game/circle", headers=viewer_headers)
    assert missing_res.status_code == 404

    empty_res = await client.get("/games/balatro/circle", headers=viewer_headers)
    assert empty_res.status_code == 200
    assert empty_res.json() == {
        "totalFollowing": 0,
        "ratedFollowingCount": 0,
        "circleAvg": None,
        "communityAvg": None,
        "circleVsCommunity": None,
        "viewerScore": None,
        "trustPick": None,
        "members": [],
        "outsideCircleSuggestion": None,
    }


async def test_game_circle_trust_pick_members_and_outside_suggestion(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    viewer_id, viewer_headers = await _register_user(client, "viewer_circle")
    sara_id, _ = await _register_user(client, "sara_circle")
    marcos_id, _ = await _register_user(client, "marcos_circle")
    dani_id, dani_headers = await _register_user(client, "dani_circle")
    low_match_id, _ = await _register_user(client, "low_match_circle")

    target_game = await _create_game(db_session, "Returnal", "returnal", 401)
    c1 = await _create_game(db_session, "Common 1", "common-1", 402)
    c2 = await _create_game(db_session, "Common 2", "common-2", 403)
    c3 = await _create_game(db_session, "Common 3", "common-3", 404)

    for g in (c1, c2, c3):
        await _create_review(db_session, viewer_id, g.id, 5)
        await _create_review(db_session, sara_id, g.id, 5)
        await _create_review(db_session, dani_id, g.id, 5)
        await _create_review(db_session, marcos_id, g.id, 3)
        await _create_review(db_session, low_match_id, g.id, 1)

    await _create_review(db_session, viewer_id, target_game.id, 5)
    sara_review = await _create_review(
        db_session,
        sara_id,
        target_game.id,
        4,
        title="Tight combat",
        content="Great loop.",
        moderation_status=ModerationStatus.APPROVED,
    )
    await _create_review(
        db_session,
        marcos_id,
        target_game.id,
        5,
        title="Rejected text",
        content="Removed.",
        moderation_status=ModerationStatus.REJECTED,
    )
    dani_review = await _create_review(
        db_session,
        dani_id,
        target_game.id,
        4,
        title="Loved the atmosphere",
        content="Incredible sound design.",
        moderation_status=ModerationStatus.APPROVED,
    )
    await _create_review(db_session, low_match_id, target_game.id, 2)

    await client.put("/users/sara_circle/follow", headers=viewer_headers)
    await client.put("/users/marcos_circle/follow", headers=viewer_headers)
    await client.put("/users/viewer_circle/follow", headers=dani_headers)

    res = await client.get("/games/returnal/circle", headers=viewer_headers)
    assert res.status_code == 200
    data = res.json()

    assert data["totalFollowing"] == 2
    assert data["ratedFollowingCount"] == 2
    assert data["circleAvg"] == 4.5
    assert data["communityAvg"] == 4.0
    assert data["circleVsCommunity"] == "higher"
    assert data["viewerScore"] == 5

    assert [m["user"]["username"] for m in data["members"]] == ["sara_circle", "marcos_circle"]
    assert data["members"][0]["reviewId"] == str(sara_review.id)
    assert data["members"][0]["deltaVsViewer"] == -1
    assert data["members"][0]["matchPercentage"] == 96
    assert data["members"][1]["reviewId"] is None
    assert data["members"][1]["deltaVsViewer"] == 0

    assert data["trustPick"] is not None
    assert data["trustPick"]["user"]["username"] == "sara_circle"
    assert data["trustPick"]["score"] == 4

    suggestion = data["outsideCircleSuggestion"]
    assert suggestion is not None
    assert suggestion["user"]["username"] == "dani_circle"
    assert suggestion["matchPercentage"] == 96
    assert suggestion["score"] == 4
    assert suggestion["reviewId"] == str(dani_review.id)
    assert suggestion["followsYou"] is True
