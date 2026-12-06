import pytest
from pydantic import ValidationError

from src.core.settings import Settings

DATABASE_URL = "postgresql://user:pass@localhost:5432/test_db"
SECURE_JWT = "a-secure-test-secret-key"

EMPTY_R2 = {
    "CF_ACCOUNT_ID": "",
    "CF_BUCKET": "",
    "CF_PUBLIC_URL": "",
    "CF_ACCESS_KEY_ID": "",
    "CF_SECRET_ACCESS_KEY": "",
}

FULL_R2 = {
    "CF_ACCOUNT_ID": "dummy_account_id",
    "CF_BUCKET": "dummy_bucket",
    "CF_PUBLIC_URL": "https://example.com",
    "CF_ACCESS_KEY_ID": "dummy_access_key",
    "CF_SECRET_ACCESS_KEY": "dummy_secret_key",
}


def test_development_loads_without_r2():
    settings = Settings(DATABASE_URL=DATABASE_URL, ENVIRONMENT="development", **EMPTY_R2)
    assert settings.ENVIRONMENT == "development"
    assert settings.CF_ACCOUNT_ID == ""


def test_production_fails_without_r2():
    with pytest.raises(ValidationError, match="Cloudflare R2"):
        Settings(
            DATABASE_URL=DATABASE_URL,
            ENVIRONMENT="production",
            JWT_SECRET_KEY=SECURE_JWT,
            **EMPTY_R2,
        )


def test_production_loads_with_r2():
    settings = Settings(
        DATABASE_URL=DATABASE_URL,
        ENVIRONMENT="production",
        JWT_SECRET_KEY=SECURE_JWT,
        **FULL_R2,
    )
    assert settings.CF_BUCKET == "dummy_bucket"
