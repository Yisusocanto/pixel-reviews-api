from typing import Annotated

from fastapi import Depends

from src.core.ports import AiStudioPort, GameTranslatorPort
from src.services.ai.gemini_client import GeminiAiService, build_default_ai_service


def get_ai_service() -> GeminiAiService:
    return build_default_ai_service()


AiStudioDep = Annotated[AiStudioPort, Depends(get_ai_service)]
GameTranslatorDep = Annotated[GameTranslatorPort, Depends(get_ai_service)]
