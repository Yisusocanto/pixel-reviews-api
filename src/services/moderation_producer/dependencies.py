from typing import Annotated

from fastapi import Depends, Request

from src.services.moderation_producer.client import ModerationProducer


def get_producer_service(request: Request) -> ModerationProducer:
    broker = getattr(request.app.state, "broker", None)
    redis_client = getattr(request.app.state, "redis", None)
    return ModerationProducer(
        broker=broker,
        exchange_name="moderation",
        redis_client=redis_client,
    )


ModerationProducerDep = Annotated[ModerationProducer, Depends(get_producer_service)]
