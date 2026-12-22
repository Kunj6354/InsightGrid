import asyncio
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.exceptions import RedisError


router = APIRouter(tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["alive"] = "alive"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]


@router.get("/health/live", response_model=LivenessResponse)
async def live() -> LivenessResponse:
    return LivenessResponse()


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
async def ready(request: Request):
    try:
        available = await asyncio.wait_for(
            request.app.state.redis.ping(),
            timeout=1.0,
        )

        if available:
            return ReadinessResponse(status="ready")

    except (RedisError, TimeoutError, OSError):
        pass

    return JSONResponse(
        status_code=503,
        content={"status": "not_ready"},
    )
