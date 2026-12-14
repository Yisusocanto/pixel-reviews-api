from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "src/.env"), extra="ignore")

    DATABASE_URL: str
    REDIS_URL: str = "redis://localhost:6379/0"
    TWITCH_CLIENT_ID: str = ""
    TWITCH_CLIENT_SECRET: str = ""
    TWITCH_AUTH_URL: str = "https://id.twitch.tv/oauth2/token"
    IGDB_API_URL: str = "https://api.igdb.com/v4"
    BACKEND_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:3000"

    RABBITMQ_URL: str = "amqp://pixel:pixel@localhost:5672"

    MODERATION_SERVICE_KEY: str = "supersecret_moderation_service_key_change_me_in_production"

    JWT_SECRET_KEY: str = "supersecret_jwt_key_change_me_in_production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    GOOGLE_CLIENT_ID: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_API_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_CREATIVE_MODEL: str = "gemini-3.1-flash-lite-preview"
    GEMINI_TTS_MODEL: str = "gemini-3.8-flash-tts"
    GEMINI_TTS_VOICE: str = "Orus"
    GEMINI_TRANSLATION_MODEL: str = "gemini-3.1-flash-lite-preview"
    GEMINI_TRANSLATION_DAILY_LIMIT: int = 80
    GEMINI_TRANSLATION_PER_MINUTE_LIMIT: int = 4
    RESEND_API_KEY: str = ""
    RESEND_DOMAIN: str = "onboarding@resend.dev"

    CF_ACCOUNT_ID: str = ""
    CF_BUCKET: str = ""
    CF_PUBLIC_URL: str = ""
    CF_ACCESS_KEY_ID: str = ""
    CF_SECRET_ACCESS_KEY: str = ""

    MODERATION_SWEEPER_INTERVAL_SECONDS: int = 600
    MODERATION_SWEEPER_STALE_MINUTES: int = 10
    MODERATION_SWEEPER_BATCH_SIZE: int = 50
    MODERATION_SWEEPER_FALLBACK_INTERVAL_SECONDS: int = 21600

    ENVIRONMENT: str = "development"

    @model_validator(mode="after")
    def validate_and_normalize_settings(self) -> Self:
        if ".upstash.io" in self.REDIS_URL and self.REDIS_URL.startswith("redis://"):
            self.REDIS_URL = "rediss://" + self.REDIS_URL.removeprefix("redis://")

        if self.ENVIRONMENT == "production" and (
            not self.JWT_SECRET_KEY
            or self.JWT_SECRET_KEY == "supersecret_jwt_key_change_me_in_production"
        ):
            raise ValueError("JWT_SECRET_KEY must be set to a secure value in production")
        if self.ENVIRONMENT == "production" and (
            not self.CF_ACCOUNT_ID
            or not self.CF_BUCKET
            or not self.CF_PUBLIC_URL
            or not self.CF_ACCESS_KEY_ID
            or not self.CF_SECRET_ACCESS_KEY
        ):
            raise ValueError("Cloudflare R2 credentials (CF_*) must be set in production")
        return self


settings = Settings()
