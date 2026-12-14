from urllib.parse import parse_qs, urlparse

from httpx import AsyncClient

from main import app
from src.db.database import get_session
from tests.conftest import FakeMailerService


async def test_health_live_check(client: AsyncClient) -> None:
    original_override = app.dependency_overrides.get(get_session)

    async def fail_if_session_requested():
        raise AssertionError("get_session must not be called for /health/live")

    app.dependency_overrides[get_session] = fail_if_session_requested
    try:
        response = await client.get("/health/live")
    finally:
        if original_override is not None:
            app.dependency_overrides[get_session] = original_override
        else:
            app.dependency_overrides.pop(get_session, None)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_health_check(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["database"] == "ok"
    assert data["status"] in {"ok", "degraded"}


async def test_register_login_and_me_flow(client: AsyncClient) -> None:
    register_res = await client.post(
        "/auth/register",
        json={
            "email": "player1@example.com",
            "username": "player_one",
            "password": "Password123",
            "bio": "RPG lover",
        },
    )
    assert register_res.status_code == 201
    register_data = register_res.json()
    assert "access_token" in register_data
    assert "refresh_token" in register_data
    assert register_data["user"]["username"] == "player_one"

    duplicate_res = await client.post(
        "/auth/register",
        json={
            "email": "player1@example.com",
            "username": "another_name",
            "password": "Password123",
        },
    )
    assert duplicate_res.status_code == 409

    login_res = await client.post(
        "/auth/login",
        json={
            "email": "player1@example.com",
            "password": "Password123",
        },
    )
    assert login_res.status_code == 200
    access_token = login_res.json()["access_token"]

    me_res = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "player1@example.com"


async def test_forgot_and_reset_password_flow(
    client: AsyncClient,
    fake_mailer: FakeMailerService,
) -> None:
    await client.post(
        "/auth/register",
        json={
            "email": "resetme@example.com",
            "username": "reset_user",
            "password": "OldPassword123",
        },
    )

    forgot_res = await client.post(
        "/users/forgot-password",
        json={"email": "resetme@example.com"},
    )
    assert forgot_res.status_code == 200
    assert len(fake_mailer.sent_emails) == 1

    reset_url = fake_mailer.sent_emails[0]["reset_url"]
    parsed_url = urlparse(reset_url)
    token = parse_qs(parsed_url.query)["token"][0]

    reset_res = await client.post(
        "/users/reset-password",
        json={
            "token": token,
            "new_password": "NewPassword456",
        },
    )
    assert reset_res.status_code == 200

    old_login_res = await client.post(
        "/auth/login",
        json={
            "email": "resetme@example.com",
            "password": "OldPassword123",
        },
    )
    assert old_login_res.status_code == 401

    new_login_res = await client.post(
        "/auth/login",
        json={
            "email": "resetme@example.com",
            "password": "NewPassword456",
        },
    )
    assert new_login_res.status_code == 200


async def test_delete_user_permanently_flow(client: AsyncClient) -> None:
    register_res = await client.post(
        "/auth/register",
        json={
            "email": "delete_me@example.com",
            "username": "delete_target",
            "password": "Password123",
        },
    )
    assert register_res.status_code == 201
    token = register_res.json()["access_token"]

    delete_res = await client.delete(
        "/users",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert delete_res.status_code == 200

    login_res = await client.post(
        "/auth/login",
        json={
            "email": "delete_me@example.com",
            "password": "Password123",
        },
    )
    assert login_res.status_code == 401

    recreate_res = await client.post(
        "/auth/register",
        json={
            "email": "delete_me@example.com",
            "username": "delete_target",
            "password": "Password123",
        },
    )
    assert recreate_res.status_code == 201
    assert "access_token" in recreate_res.json()
