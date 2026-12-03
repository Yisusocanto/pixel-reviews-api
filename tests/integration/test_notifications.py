import uuid
from datetime import datetime

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.core.settings import settings
from src.modules.games.models import Game
from src.modules.users.models import User, UserRole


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
    db_session: AsyncSession,
    title: str = "Hades II",
    slug: str = "hades-ii",
    igdb_id: int = 88001,
) -> Game:
    game = Game(
        title=title,
        slug=slug,
        igdb_id=igdb_id,
        image_url="https://images.igdb.com/igdb/image/upload/t_cover_big/co1.webp",
        description="Roguelike action RPG.",
    )
    db_session.add(game)
    await db_session.commit()
    await db_session.refresh(game)
    return game


async def test_notifications_endpoints_require_authentication(client: AsyncClient) -> None:
    assert (await client.get("/notifications")).status_code == 401
    assert (await client.get("/notifications/unread-count")).status_code == 401
    assert (await client.patch("/notifications/read-all")).status_code == 401
    assert (await client.patch(f"/notifications/{uuid.uuid7()}/read")).status_code == 401


async def test_follow_notification_created_and_deduplicated(client: AsyncClient) -> None:
    actor_id, actor_headers = await _register_user(client, "noti_follower")
    _, target_headers = await _register_user(client, "noti_followed")

    assert (
        await client.put("/users/noti_followed/follow", headers=actor_headers)
    ).status_code == 204
    assert (
        await client.delete("/users/noti_followed/follow", headers=actor_headers)
    ).status_code == 204
    assert (
        await client.put("/users/noti_followed/follow", headers=actor_headers)
    ).status_code == 204

    list_res = await client.get("/notifications", headers=target_headers)
    assert list_res.status_code == 200
    payload = list_res.json()
    assert len(payload["notifications"]) == 1
    noti = payload["notifications"][0]
    assert noti["type"] == "new follower"
    assert noti["entityType"] == "follow"
    assert noti["actorId"] == actor_id
    assert noti["actor"]["username"] == "noti_follower"
    assert noti["metadataInfo"] == {"actorUsername": "noti_follower"}
    assert noti["readAt"] is None
    datetime.fromisoformat(noti["createdAt"])

    count_res = await client.get("/notifications/unread-count", headers=target_headers)
    assert count_res.status_code == 200
    assert count_res.json() == {"unreadCount": 1}


async def test_review_like_notifications_dedupe_per_review_and_skip_self(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, author_headers = await _register_user(client, "like_author")
    _, liker_headers = await _register_user(client, "like_fan")

    game_a = await _create_game(
        db_session, title="Hollow Knight", slug="hollow-knight", igdb_id=88002
    )
    game_b = await _create_game(db_session, title="Silksong", slug="silksong", igdb_id=88003)

    rev_a = await client.post(
        "/reviews",
        headers=author_headers,
        json={
            "gameId": str(game_a.id),
            "score": 5,
            "title": "Hallownest Forever",
            "content": "Incredible atmosphere.",
        },
    )
    assert rev_a.status_code == 200
    rev_a_id = rev_a.json()["id"]

    rev_b = await client.post(
        "/reviews",
        headers=author_headers,
        json={
            "gameId": str(game_b.id),
            "score": 5,
        },
    )
    assert rev_b.status_code == 200
    rev_b_id = rev_b.json()["id"]

    assert (
        await client.post(f"/reviews/{rev_a_id}/like", headers=author_headers)
    ).status_code == 200
    assert (await client.get("/notifications/unread-count", headers=author_headers)).json() == {
        "unreadCount": 0
    }

    assert (
        await client.post(f"/reviews/{rev_a_id}/like", headers=liker_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{rev_a_id}/like", headers=liker_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{rev_a_id}/like", headers=liker_headers)
    ).status_code == 200
    assert (
        await client.post(f"/reviews/{rev_b_id}/like", headers=liker_headers)
    ).status_code == 200

    res = await client.get("/notifications", headers=author_headers)
    assert res.status_code == 200
    notis = res.json()["notifications"]
    assert len(notis) == 2

    by_entity = {item["entityId"]: item for item in notis}
    assert by_entity[rev_a_id]["type"] == "review like"
    assert by_entity[rev_a_id]["entityType"] == "review"
    assert by_entity[rev_a_id]["metadataInfo"] == {
        "reviewId": rev_a_id,
        "reviewTitle": "Hallownest Forever",
        "gameTitle": "Hollow Knight",
        "gameSlug": "hollow-knight",
    }
    assert by_entity[rev_b_id]["metadataInfo"]["reviewTitle"] == ""
    assert by_entity[rev_b_id]["metadataInfo"]["gameSlug"] == "silksong"


async def test_comment_and_review_moderation_notifications(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, author_headers = await _register_user(client, "mod_noti_author")
    _, commenter_headers = await _register_user(client, "mod_noti_commenter")
    admin_id, admin_headers = await _register_user(client, "mod_noti_admin")

    admin_user = await db_session.get(User, uuid.UUID(admin_id))
    assert admin_user is not None
    admin_user.role = UserRole.ADMIN
    db_session.add(admin_user)
    await db_session.commit()

    game = await _create_game(db_session, title="Celeste", slug="celeste-noti", igdb_id=88004)
    rev_res = await client.post(
        "/reviews",
        headers=author_headers,
        json={
            "gameId": str(game.id),
            "score": 5,
            "title": "Climb the Mountain",
            "content": "Tight platforming.",
        },
    )
    assert rev_res.status_code == 200
    review_id = rev_res.json()["id"]

    self_comment_res = await client.post(
        "/comments",
        headers=author_headers,
        json={"reviewId": review_id, "content": "Author note on own review"},
    )
    assert self_comment_res.status_code == 200
    self_comment_id = self_comment_res.json()["id"]

    c1_res = await client.post(
        "/comments",
        headers=commenter_headers,
        json={"reviewId": review_id, "content": "Totally agree with your review!"},
    )
    assert c1_res.status_code == 200
    c1_id = c1_res.json()["id"]

    c2_res = await client.post(
        "/comments",
        headers=commenter_headers,
        json={"reviewId": review_id, "content": "Rejected comment text"},
    )
    assert c2_res.status_code == 200
    c2_id = c2_res.json()["id"]

    c3_res = await client.post(
        "/comments",
        headers=commenter_headers,
        json={"reviewId": review_id, "content": "Needs admin review comment"},
    )
    assert c3_res.status_code == 200
    c3_id = c3_res.json()["id"]

    service_headers = {"X-Service-Key": settings.MODERATION_SERVICE_KEY}

    assert (
        await client.post(
            "/internal/moderation/verdicts",
            headers=service_headers,
            json={
                "id": self_comment_id,
                "version": 1,
                "type": "comment",
                "verdict": "approve",
                "judge": "ai_model",
            },
        )
    ).status_code == 200

    assert (
        await client.post(
            "/internal/moderation/verdicts",
            headers=service_headers,
            json={
                "id": c1_id,
                "version": 1,
                "type": "comment",
                "verdict": "approve",
                "judge": "ai_model",
            },
        )
    ).status_code == 200

    assert (
        await client.post(
            "/internal/moderation/verdicts",
            headers=service_headers,
            json={
                "id": c2_id,
                "version": 1,
                "type": "comment",
                "verdict": "reject",
                "judge": "rules",
                "reason": "toxicity",
            },
        )
    ).status_code == 200

    assert (
        await client.post(
            "/internal/moderation/verdicts",
            headers=service_headers,
            json={
                "id": c3_id,
                "version": 1,
                "type": "comment",
                "verdict": "doubt",
                "judge": "ai_model",
                "reason": "borderline",
            },
        )
    ).status_code == 200

    assert (
        await client.post(
            f"/admin/moderation/comments/{c3_id}/decision",
            headers=admin_headers,
            json={"decision": "approve", "version": 1},
        )
    ).status_code == 200

    assert (
        await client.post(
            "/internal/moderation/verdicts",
            headers=service_headers,
            json={
                "id": review_id,
                "version": 1,
                "type": "review",
                "verdict": "reject",
                "judge": "rules",
                "reason": "spam_links",
            },
        )
    ).status_code == 200

    assert (
        await client.post(
            f"/admin/moderation/reviews/{review_id}/decision",
            headers=admin_headers,
            json={"decision": "approve", "version": 1},
        )
    ).status_code == 200

    author_notis = (await client.get("/notifications", headers=author_headers)).json()[
        "notifications"
    ]
    assert len(author_notis) == 4
    author_types = [n["type"] for n in author_notis]
    assert author_types.count("review comment") == 2
    assert author_types.count("moderation verdict") == 2
    review_mod_verdicts = [
        n["metadataInfo"]["verdict"]
        for n in author_notis
        if n["type"] == "moderation verdict" and n["entityType"] == "review"
    ]
    assert review_mod_verdicts == ["approved", "rejected"]

    commenter_notis = (await client.get("/notifications", headers=commenter_headers)).json()[
        "notifications"
    ]
    assert len(commenter_notis) == 2
    commenter_verdicts = {n["entityId"]: n["metadataInfo"]["verdict"] for n in commenter_notis}
    assert commenter_verdicts == {c2_id: "rejected", c3_id: "approved"}


async def test_cursor_pagination_read_one_and_read_all_watermark(client: AsyncClient) -> None:
    _, target_headers = await _register_user(client, "inbox_owner")
    _, other_headers = await _register_user(client, "inbox_other")

    followers = ["f_one", "f_two", "f_three", "f_four", "f_five"]
    for username in followers:
        _, f_headers = await _register_user(client, username)
        res = await client.put("/users/inbox_owner/follow", headers=f_headers)
        assert res.status_code == 204

    page1 = (await client.get("/notifications", params={"limit": 2}, headers=target_headers)).json()
    assert len(page1["notifications"]) == 2
    assert page1["hasMore"] is True
    assert page1["nextCursor"] == page1["notifications"][-1]["id"]

    page2 = (
        await client.get(
            "/notifications",
            params={"limit": 2, "cursor": page1["nextCursor"]},
            headers=target_headers,
        )
    ).json()
    assert len(page2["notifications"]) == 2
    assert page2["hasMore"] is True

    page3 = (
        await client.get(
            "/notifications",
            params={"limit": 2, "cursor": page2["nextCursor"]},
            headers=target_headers,
        )
    ).json()
    assert len(page3["notifications"]) == 1
    assert page3["hasMore"] is False
    assert page3["nextCursor"] is None

    all_notis = [
        *page1["notifications"],
        *page2["notifications"],
        *page3["notifications"],
    ]
    all_ids = [n["id"] for n in all_notis]
    assert len(all_ids) == 5
    assert len(set(all_ids)) == 5
    assert all_ids == sorted(all_ids, reverse=True)

    missing_res = await client.patch(f"/notifications/{uuid.uuid7()}/read", headers=target_headers)
    assert missing_res.status_code == 404

    forbidden_res = await client.patch(f"/notifications/{all_ids[0]}/read", headers=other_headers)
    assert forbidden_res.status_code == 403

    oldest_id = all_ids[-1]
    read_one_res = await client.patch(f"/notifications/{oldest_id}/read", headers=target_headers)
    assert read_one_res.status_code == 200
    assert read_one_res.json()["readAt"] is not None

    read_one_repeat = await client.patch(f"/notifications/{oldest_id}/read", headers=target_headers)
    assert read_one_repeat.status_code == 200
    assert read_one_repeat.json()["readAt"] == read_one_res.json()["readAt"]

    unread_only = (
        await client.get(
            "/notifications",
            params={"unread_only": True, "limit": 10},
            headers=target_headers,
        )
    ).json()
    assert len(unread_only["notifications"]) == 4
    assert oldest_id not in {n["id"] for n in unread_only["notifications"]}

    watermark_id = all_ids[1]
    read_watermark_res = await client.patch(
        "/notifications/read-all",
        headers=target_headers,
        json={"lastNotiId": watermark_id},
    )
    assert read_watermark_res.status_code == 200
    assert read_watermark_res.json() == {"updatedCount": 3}

    assert (await client.get("/notifications/unread-count", headers=target_headers)).json() == {
        "unreadCount": 1
    }

    remaining_unread = (
        await client.get(
            "/notifications",
            params={"unread_only": True},
            headers=target_headers,
        )
    ).json()["notifications"]
    assert [n["id"] for n in remaining_unread] == [all_ids[0]]

    read_rest_res = await client.patch("/notifications/read-all", headers=target_headers)
    assert read_rest_res.status_code == 200
    assert read_rest_res.json() == {"updatedCount": 1}
    assert (await client.get("/notifications/unread-count", headers=target_headers)).json() == {
        "unreadCount": 0
    }
