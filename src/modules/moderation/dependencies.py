import hmac
from typing import Annotated

from fastapi import Header

from src.core.exceptions import ForbiddenError
from src.core.settings import settings


def verify_service_key(x_service_key: Annotated[str | None, Header()]) -> None:
    """
    Dependency that verifies the presence and validity of the X-Service-Key header.
    Raises a ForbiddenError if the key is missing or invalid.
    """
    if not hmac.compare_digest(x_service_key or "", settings.MODERATION_SERVICE_KEY):
        raise ForbiddenError("Invalid or missing service key.")
