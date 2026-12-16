from typing import Annotated

from fastapi import Depends, Request

from src.core.ports import ModerationPublisherPort
from src.services.moderation_producer.client import RabbitMQModerationProducer


def get_moderation_publisher(request: Request) -> ModerationPublisherPort:
    broker = getattr(request.app.state, "broker", None)
    redis_client = getattr(request.app.state, "redis", None)
    return RabbitMQModerationProducer(
        broker=broker,
        exchange_name="moderation",
        redis_client=redis_client,
    )


ModerationPublisherDep = Annotated[ModerationPublisherPort, Depends(get_moderation_publisher)]
