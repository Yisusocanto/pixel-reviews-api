from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.modules.games.models import Game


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
    token = res.json()["access_token"]
    return res.json()["user"]["id"], {"Authorization": f"Bearer {token}"}


async def test_follow_unfollow_idempotency_and_summary(client: AsyncClient) -> None:
    _, alice_headers = await _register_user(client, "alice")
    _, bob_headers = await _register_user(client, "bob")

    self_res = await client.put("/users/alice/follow", headers=alice_headers)
    assert self_res.status_code == 400

    first_follow = await client.put("/users/bob/follow", headers=alice_headers)
    assert first_follow.status_code == 204
    second_follow = await client.put("/users/bob/follow", headers=alice_headers)
    assert second_follow.status_code == 204

    bob_summary_as_alice = await client.get("/users/bob/follow-summary", headers=alice_headers)
    assert bob_summary_as_alice.status_code == 200
    assert bob_summary_as_alice.json() == {
        "totalFollowers": 1,
        "totalFollowing": 0,
        "following": True,
        "followsYou": False,
    }

    alice_summary_as_bob = await client.get("/users/alice/follow-summary", headers=bob_headers)
    assert alice_summary_as_bob.status_code == 200
    assert alice_summary_as_bob.json() == {
        "totalFollowers": 0,
        "totalFollowing": 1,
        "following": False,
        "followsYou": True,
    }

    mutual_follow = await client.put("/users/alice/follow", headers=bob_headers)
    assert mutual_follow.status_code == 204

    bob_summary_mutual = await client.get("/users/bob/follow-summary", headers=alice_headers)
    assert bob_summary_mutual.json() == {
        "totalFollowers": 1,
        "totalFollowing": 1,
        "following": True,
        "followsYou": True,
    }

    first_unfollow = await client.delete("/users/bob/follow", headers=alice_headers)
    assert first_unfollow.status_code == 204
    second_unfollow = await client.delete("/users/bob/follow", headers=alice_headers)
    assert second_unfollow.status_code == 204

    bob_summary_after = await client.get("/users/bob/follow-summary", headers=alice_headers)
    assert bob_summary_after.json() == {
        "totalFollowers": 0,
        "totalFollowing": 1,
        "following": False,
        "followsYou": True,
    }


async def test_followers_and_following_cursor_pagination(client: AsyncClient) -> None:
    _, target_headers = await _register_user(client, "target_player")
    _, viewer_headers = await _register_user(client, "viewer_player")
    _, u1_headers = await _register_user(client, "fan_one")
    _, u2_headers = await _register_user(client, "fan_two")
    _, u3_headers = await _register_user(client, "fan_three")

    for headers in (u1_headers, u2_headers, u3_headers):
        res = await client.put("/users/target_player/follow", headers=headers)
        assert res.status_code == 204

    await client.put("/users/fan_two/follow", headers=viewer_headers)
    await client.put("/users/viewer_player/follow", headers=u1_headers)

    page1_res = await client.get(
        "/users/target_player/followers",
        params={"limit": 2},
        headers=viewer_headers,
    )
    assert page1_res.status_code == 200
    page1 = page1_res.json()
    assert len(page1["users"]) == 2
    assert page1["hasMore"] is True
    assert page1["nextCursor"] is not None

    page2_res = await client.get(
        "/users/target_player/followers",
        params={"limit": 2, "cursor": page1["nextCursor"]},
        headers=viewer_headers,
    )
    assert page2_res.status_code == 200
    page2 = page2_res.json()
    assert len(page2["users"]) == 1
    assert page2["hasMore"] is False
    assert page2["nextCursor"] is None

    all_users = {u["username"]: u for u in [*page1["users"], *page2["users"]]}
    assert set(all_users.keys()) == {"fan_one", "fan_two", "fan_three"}
    assert all_users["fan_two"]["following"] is True
    assert all_users["fan_two"]["followsYou"] is False
    assert all_users["fan_one"]["following"] is False
    assert all_users["fan_one"]["followsYou"] is True

    await client.put("/users/fan_one/follow", headers=target_headers)
    following_res = await client.get(
        "/users/target_player/following",
        params={"limit": 10},
        headers=viewer_headers,
    )
    assert following_res.status_code == 200
    following_data = following_res.json()
    assert len(following_data["users"]) == 1
    assert following_data["users"][0]["username"] == "fan_one"
    assert following_data["users"][0]["followsYou"] is True
    assert following_data["users"][0]["following"] is False


async def test_reviews_feed_and_game_include_follow_relationships(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, viewer_headers = await _register_user(client, "reviewer_viewer")
    _, author_a_headers = await _register_user(client, "author_a")
    _, author_b_headers = await _register_user(client, "author_b")

    game = Game(
        title="Chrono Pixel",
        slug="chrono-pixel",
        description="A classic RPG adventure.",
        igdb_id=999001,
        image_url="https://images.igdb.com/igdb/image/upload/t_cover_big/co1.webp",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)

    res_a = await client.post(
        "/reviews",
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Masterpiece",
            "content": "Loved every minute of it.",
        },
        headers=author_a_headers,
    )
    assert res_a.status_code == 200

    res_b = await client.post(
        "/reviews",
        json={
            "gameId": str(game.id),
            "score": 4,
            "title": "Great game",
            "content": "Really fun combat system.",
        },
        headers=author_b_headers,
    )
    assert res_b.status_code == 200

    await client.put("/users/author_a/follow", headers=viewer_headers)
    await client.put("/users/reviewer_viewer/follow", headers=author_b_headers)

    feed_res = await client.get("/reviews", headers=viewer_headers)
    assert feed_res.status_code == 200
    feed_by_author = {item["user"]["username"]: item["user"] for item in feed_res.json()["items"]}
    assert feed_by_author["author_a"]["following"] is True
    assert feed_by_author["author_a"]["followsYou"] is False
    assert feed_by_author["author_b"]["following"] is False
    assert feed_by_author["author_b"]["followsYou"] is True

    game_reviews_res = await client.get("/games/chrono-pixel/reviews", headers=viewer_headers)
    assert game_reviews_res.status_code == 200
    game_by_author = {
        item["user"]["username"]: item["user"] for item in game_reviews_res.json()["items"]
    }
    assert game_by_author["author_a"]["following"] is True
    assert game_by_author["author_b"]["followsYou"] is True
