from collections.abc import Callable
from typing import Any, Protocol

from src.schemas.ai import SynthesizedAudio, TranslatedGameCopy
from src.schemas.game_catalog import CatalogGameDetail, GameSearchPagination
from src.schemas.moderation import ModerationPayload


class StoragePort(Protocol):
    async def upload(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None: ...

    async def delete(self, key: str) -> None: ...


class MailerPort(Protocol):
    async def send_forgot_password_email(
        self, email: str, username: str, reset_url: str
    ) -> None: ...


class CachePort(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def delete(self, key: str) -> None: ...


class ModerationPublisherPort(Protocol):
    async def publish(self, routing_key: str, payload: ModerationPayload) -> bool: ...


class GameCatalogPort(Protocol):
    async def search_games(
        self, game_title: str = "", page: int = 1, limit: int = 20
    ) -> GameSearchPagination | None: ...

    async def get_game_details(self, game_slug: str) -> CatalogGameDetail | None: ...


class AiStudioPort(Protocol):
    async def generate_structured_json(
        self,
        prompt: str,
        system_instruction: str,
        response_schema: dict[str, Any],
        model: str | None = None,
        temperature: float = 0.8,
    ) -> dict[str, Any]: ...

    async def generate_studio_tts(
        self,
        narration_text: str,
        voice_direction: str,
        voice_name: str | None = None,
    ) -> SynthesizedAudio: ...


class GameTranslatorPort(Protocol):
    @property
    def is_configured(self) -> bool: ...

    async def translate_game_copy_to_spanish(
        self,
        title: str,
        description: str,
        storyline: str | None = None,
    ) -> TranslatedGameCopy: ...


class TaskSchedulerPort(Protocol):
    def schedule(
        self,
        func: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> None: ...
