from contextlib import asynccontextmanager

import httpx
from redis.asyncio import Redis

from app.config.settings import Settings
from app.services import DataService
from app.middleware.client_limit import ClientLimit


def build_redis_client(settings: Settings) -> Redis:
    return Redis.from_url(
        str(settings.redis_url),
        socket_connect_timeout=1.0,
        socket_timeout=1.0,
        decode_responses=True,
    )


def build_lifespan(settings: Settings, redis_factory=build_redis_client, http_transport=None):
    @asynccontextmanager
    async def lifespan(app):
        redis_client = redis_factory(settings)

        try:
            async with httpx.AsyncClient(
                transport=http_transport,
                timeout=settings.request_deadline_seconds,
                limits=httpx.Limits(
                    max_connections=settings.max_outbound_concurrency,
                    max_keepalive_connections=settings.max_outbound_concurrency,
                ),
                follow_redirects=False,
                trust_env=False,
            ) as http_client:
                app.state.redis = redis_client
                app.state.http_client = http_client
                app.state.client_limit = ClientLimit(settings.client_requests_per_minute)
                app.state.service = (
                    DataService(settings, redis_client, http_client)
                    if settings.providers_enabled else None
                )
                yield
        finally:
            await redis_client.aclose()

    return lifespan
