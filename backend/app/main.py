from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.core.errors import (
    http_error_handler,
    validation_error_handler,
)
from app.middleware.request_context import RequestContextMiddleware

from app.api.health import router as health_router
from app.api.v1.routes import router as v1_router
from app.config.settings import Settings
from app.core.lifespan import build_lifespan, build_redis_client


def create_app(
    settings: Settings | None = None,
    redis_factory=build_redis_client,
    *, http_transport=None,
) -> FastAPI:
    configuration = settings if settings is not None else Settings()

    application = FastAPI(
        title="InsightGrid",
        version="1.0.0",
        debug=False,
        lifespan=build_lifespan(configuration, redis_factory, http_transport),
    )

    application.state.settings = configuration

    application.add_middleware(
        CORSMiddleware,
        allow_origins=configuration.cors_origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    application.add_exception_handler(
        RequestValidationError,
        validation_error_handler,
    )

    application.add_exception_handler(
        HTTPException,
        http_error_handler,
    )

    application.add_middleware(RequestContextMiddleware)

    application.include_router(health_router)
    application.include_router(v1_router)

    return application


app = create_app()
