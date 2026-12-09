import uuid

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
    data = res.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


async def _create_game(
    db_session: AsyncSession, slug: str = "elden-ring", igdb_id: int = 77001
) -> Game:
    game = Game(
        title="Elden Ring",
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://images.igdb.com/igdb/image/upload/t_cover_big/co1.webp",
        description="Action RPG.",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def test_feed_and_game_reviews_prioritize_followed_likers_and_exclude_viewer(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, author_headers = await _register_user(client, "rev_author")
    _, viewer_headers = await _register_user(client, "rev_viewer")
    _, friend_headers = await _register_user(client, "followed_friend")
    _, stranger1_headers = await _register_user(client, "stranger_one")
    _, stranger2_headers = await _register_user(client, "stranger_two")

    game = await _create_game(db_session)

    rev_res = await client.post(
        "/reviews",
        headers=author_headers,
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Lands Between",
            "content": "Unforgettable world design.",
        },
    )
    assert rev_res.status_code == 200
    review_id = rev_res.json()["id"]

    assert (
        await client.put("/users/followed_friend/follow", headers=viewer_headers)
    ).status_code == 204

    assert (
        await client.post(f"/reviews/{review_id}/like", headers=friend_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{review_id}/like", headers=stranger1_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{review_id}/like", headers=stranger2_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{review_id}/like", headers=viewer_headers)
    ).status_code == 200

    feed_res = await client.get("/reviews", headers=viewer_headers)
    assert feed_res.status_code == 200
    feed_item = feed_res.json()["items"][0]
    assert feed_item["likesCount"] == 4
    assert feed_item["likedByUser"] is True
    preview_usernames = [u["username"] for u in feed_item["previewLikers"]]
    assert len(preview_usernames) == 2
    assert preview_usernames[0] == "followed_friend"
    assert "rev_viewer" not in preview_usernames

    game_res = await client.get(f"/games/{game.slug}/reviews", headers=viewer_headers)
    assert game_res.status_code == 200
    game_item = game_res.json()["items"][0]
    assert [u["username"] for u in game_item["previewLikers"]] == preview_usernames

    anon_res = await client.get("/reviews")
    assert anon_res.status_code == 200
    anon_item = anon_res.json()["items"][0]
    assert len(anon_item["previewLikers"]) == 2
    assert [u["username"] for u in anon_item["previewLikers"]] == ["rev_viewer", "stranger_two"]

    own_profile_res = await client.get("/users/rev_author/reviews", headers=author_headers)
    assert own_profile_res.status_code == 200
    own_item = own_profile_res.json()["items"][0]
    assert len(own_item["previewLikers"]) == 2

    detail_own_res = await client.get(f"/reviews/{review_id}", headers=author_headers)
    assert detail_own_res.status_code == 200
    assert len(detail_own_res.json()["previewLikers"]) == 2


async def test_review_likers_cursor_pagination_and_follow_flags(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, author_headers = await _register_user(client, "likers_author")
    _, viewer_headers = await _register_user(client, "likers_viewer")
    _, u1_headers = await _register_user(client, "liker_one")
    _, u2_headers = await _register_user(client, "liker_two")
    _, u3_headers = await _register_user(client, "liker_three")

    game = await _create_game(db_session, slug="sekiro-likes", igdb_id=77002)

    rev_res = await client.post(
        "/reviews",
        headers=author_headers,
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Hesitation is defeat",
            "content": "Best combat ever.",
        },
    )
    assert rev_res.status_code == 200
    review_id = rev_res.json()["id"]

    for headers in (u1_headers, u2_headers, u3_headers):
        assert (await client.post(f"/reviews/{review_id}/like", headers=headers)).status_code == 200

    assert (await client.put("/users/liker_two/follow", headers=viewer_headers)).status_code == 204
    assert (await client.put("/users/likers_viewer/follow", headers=u1_headers)).status_code == 204

    page1_res = await client.get(
        f"/reviews/{review_id}/likes",
        params={"limit": 2},
        headers=viewer_headers,
    )
    assert page1_res.status_code == 200
    page1 = page1_res.json()
    assert len(page1["users"]) == 2
    assert page1["hasMore"] is True
    assert page1["nextCursor"] is not None

    page2_res = await client.get(
        f"/reviews/{review_id}/likes",
        params={"limit": 2, "cursor": page1["nextCursor"]},
        headers=viewer_headers,
    )
    assert page2_res.status_code == 200
    page2 = page2_res.json()
    assert len(page2["users"]) == 1
    assert page2["hasMore"] is False
    assert page2["nextCursor"] is None

    ordered_usernames = [u["username"] for u in [*page1["users"], *page2["users"]]]
    assert ordered_usernames == ["liker_three", "liker_two", "liker_one"]

    by_username = {u["username"]: u for u in [*page1["users"], *page2["users"]]}
    assert by_username["liker_two"]["following"] is True
    assert by_username["liker_two"]["followsYou"] is False
    assert by_username["liker_one"]["following"] is False
    assert by_username["liker_one"]["followsYou"] is True

    not_found_res = await client.get(f"/reviews/{uuid.uuid7()}/likes")
    assert not_found_res.status_code == 404
