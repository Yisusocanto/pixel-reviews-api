import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

import httpx
from aio_pika.exceptions import AMQPError
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.core.exceptions import (
    AppError,
    BadGatewayError,
    BusinessRuleError,
    ConflictError,
    DatabaseError,
    ExternalServiceError,
    ForbiddenError,
    GatewayTimeoutError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from src.core.settings import settings
from src.db.database import SessionDep, engine
from src.lib.limiter import limiter
from src.modules.affinity.router import router as affinity_router
from src.modules.auth.router import auth_router
from src.modules.comment_moderation.admin_router import (
    router as admin_comment_moderation_router,
)
from src.modules.comments.router import router as comments_router
from src.modules.discover.router import router as discover_router
from src.modules.fav_user_games.router import router as fav_user_games_router
from src.modules.follows.router import router as follow_router
from src.modules.games.router import router as games_router
from src.modules.genres.router import router as genres_router
from src.modules.moderation.router import router as moderation_router
from src.modules.moderation.sweeper import run_sweeper_loop
from src.modules.notifications.router import router as notifications_router
from src.modules.platforms.router import router as platforms_router
from src.modules.reports.admin_router import router as admin_report_router
from src.modules.reports.router import router as report_router
from src.modules.review_moderation.admin_router import router as admin_moderation_router
from src.modules.reviews.router import router as review_router
from src.modules.social_studio.admin_router import router as admin_social_router
from src.modules.users.router import router as users_router
from src.modules.wishlists.router import router as wishlists_router
from src.services.broker.client import Broker

IS_PRODUCTION = settings.ENVIRONMENT == "production"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("main")

EXCEPTION_STATUS_MAP = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ConflictError: status.HTTP_409_CONFLICT,
    BusinessRuleError: status.HTTP_400_BAD_REQUEST,
    ForbiddenError: status.HTTP_403_FORBIDDEN,
    UnauthorizedError: status.HTTP_401_UNAUTHORIZED,
    ExternalServiceError: status.HTTP_502_BAD_GATEWAY,
    DatabaseError: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ServiceUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    RateLimitError: status.HTTP_429_TOO_MANY_REQUESTS,
    GatewayTimeoutError: status.HTTP_504_GATEWAY_TIMEOUT,
    BadGatewayError: status.HTTP_502_BAD_GATEWAY,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    broker = Broker(settings.RABBITMQ_URL)
    try:
        await broker.setup_topology()
    except (AMQPError, OSError, TimeoutError) as exc:
        logger.warning("[BROKER] Could not initialize topology on startup: %s", exc)

    redis_client = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        health_check_interval=30,
        socket_keepalive=True,
        retry_on_timeout=True,
    )
    sweeper_task = asyncio.create_task(
        run_sweeper_loop(
            broker=broker,
            stale_minutes=settings.MODERATION_SWEEPER_STALE_MINUTES,
            interval_seconds=settings.MODERATION_SWEEPER_INTERVAL_SECONDS,
            batch_size=settings.MODERATION_SWEEPER_BATCH_SIZE,
            exchange_name="moderation",
            review_routing_key="moderation.review.check",
            comment_routing_key="moderation.comment.check",
            redis_client=redis_client,
            fallback_interval_seconds=settings.MODERATION_SWEEPER_FALLBACK_INTERVAL_SECONDS,
        )
    )
    async with httpx.AsyncClient(timeout=10.0) as http_client:
        app.state.http_client = http_client
        app.state.redis = redis_client
        app.state.broker = broker
        yield
    sweeper_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await sweeper_task
    await redis_client.aclose()
    await engine.dispose()
    try:
        await broker.close()
    except (AMQPError, OSError, TimeoutError) as exc:
        logger.warning("[BROKER] Error closing broker pools: %s", exc)


app = FastAPI(
    title="Pixel Reviews API",
    description="API for Pixel Reviews",
    version="2.1.0",
    lifespan=lifespan,
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)

app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    exc_status_code = next(
        (EXCEPTION_STATUS_MAP[cls] for cls in type(exc).__mro__ if cls in EXCEPTION_STATUS_MAP),
        status.HTTP_500_INTERNAL_SERVER_ERROR,
    )

    if isinstance(exc, UnauthorizedError):
        return JSONResponse(
            status_code=exc_status_code,
            content={"detail": exc.message},
            headers={"WWW-Authenticate": "Bearer"},
        )

    return JSONResponse(status_code=exc_status_code, content={"detail": exc.message})


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "PATCH", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(games_router)
app.include_router(genres_router)
app.include_router(platforms_router)
app.include_router(review_router)
app.include_router(wishlists_router)
app.include_router(comments_router)
app.include_router(fav_user_games_router)
app.include_router(moderation_router)
app.include_router(admin_moderation_router)
app.include_router(admin_comment_moderation_router)
app.include_router(discover_router)
app.include_router(report_router)
app.include_router(admin_report_router)
app.include_router(admin_social_router)
app.include_router(follow_router)
app.include_router(affinity_router)
app.include_router(notifications_router)


@app.get("/health/live", tags=["Health"])
async def liveness_check():
    return {"status": "ok"}


@app.get("/health", tags=["Health"])
async def health_check(request: Request, response: Response, session: SessionDep):
    checks = {"database": "ok", "redis": "ok"}

    try:
        await session.exec(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("[HEALTH] Database check failed")
        checks["database"] = "unavailable"

    redis_client: Redis | None = getattr(request.app.state, "redis", None)
    if redis_client is None:
        checks["redis"] = "unavailable"
    else:
        try:
            await redis_client.ping()
        except RedisError:
            logger.warning("[HEALTH] Redis check failed")
            checks["redis"] = "unavailable"

    if checks["database"] != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", **checks}

    if checks["redis"] != "ok":
        return {"status": "degraded", **checks}

    return {"status": "ok", **checks}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
