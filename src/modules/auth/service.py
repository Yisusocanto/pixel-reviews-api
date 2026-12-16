import uuid

from starlette.concurrency import run_in_threadpool

from src.core.exceptions import UnauthorizedError
from src.lib.password_handler import check_password
from src.modules.auth.google import verify_google_id_token
from src.modules.auth.models import AuthResponse, LoginRequest, TokenResponse
from src.modules.auth.security import (
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from src.modules.users.models import User, UserCreate, UserResponse
from src.modules.users.repository import UserRepository
from src.modules.users.service import UserService


class AuthService:
    def __init__(self, user_repo: UserRepository, user_service: UserService) -> None:
        self.user_repo = user_repo
        self.user_service = user_service

    def _issue_tokens(self, user: User) -> AuthResponse:
        access_token = create_access_token(user.id)
        refresh_token = create_refresh_token(user.id)

        return AuthResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            user=UserResponse.model_validate(user),
        )

    async def register(self, data: UserCreate) -> AuthResponse:
        user = await self.user_service.create(data)
        return self._issue_tokens(user)

    async def authenticate_user(
        self,
        email: str,
        password: str,
    ) -> User:
        user = await self.user_repo.get_by_email(email)
        if not user or not user.hashed_password:
            raise UnauthorizedError("Incorrect email or password.")

        is_valid = await check_password(password, user.hashed_password)
        if not is_valid:
            raise UnauthorizedError("Incorrect email or password.")

        return user

    async def login(self, data: LoginRequest) -> AuthResponse:
        user = await self.authenticate_user(data.email, data.password)
        return self._issue_tokens(user)

    async def login_with_google(self, id_token: str) -> AuthResponse:
        payload = await run_in_threadpool(verify_google_id_token, id_token)
        google_id: str = payload["sub"]
        email: str = payload["email"]
        name: str | None = payload.get("name")

        user = await self.user_repo.get_by_google_id(google_id)
        if not user:
            user = await self.user_repo.get_by_email(email)
            if user:
                user = await self.user_repo.link_google_id(user, google_id)
            else:
                user = await self.user_service.create_from_google(
                    email=email,
                    google_id=google_id,
                    name=name,
                )

        return self._issue_tokens(user)

    async def refresh_tokens(
        self,
        refresh_token: str,
    ) -> TokenResponse:
        """
        Validates refresh token and issues a new pair of tokens (Refresh Token Rotation).
        """
        payload = decode_token(refresh_token, expected_type=TOKEN_TYPE_REFRESH)
        user_id_str = payload.get("sub")

        try:
            user_id = uuid.UUID(user_id_str)
        except ValueError, TypeError:
            raise UnauthorizedError("Invalid token subject.")

        user = await self.user_repo.get_user(user_id)
        if not user:
            raise UnauthorizedError("User not found or account deactivated.")

        new_access_token = create_access_token(user.id)
        new_refresh_token = create_refresh_token(user.id)

        return TokenResponse(
            access_token=new_access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
        )
