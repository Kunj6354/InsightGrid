from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel

from app.schemas.requests import (
    CurrencyHistoryQuery,
    CurrencyQuery,
    DashboardQuery,
    GitHubQuery,
    LocationQuery,
    ResearchQuery,
    WeatherQuery,
)
from app.schemas.responses import (
    CurrencyResponse,
    DashboardResponse,
    ErrorInfo,
    GitHubResponse,
    LocationResponse,
    ResearchResponse,
    ResponseMeta,
    WeatherResponse,
)


class ApiErrorResponse(BaseModel):
    request_id: UUID
    error: ErrorInfo


router = APIRouter(
    prefix="/api/v1",
    responses={
        422: {
            "model": ApiErrorResponse,
            "description": "Invalid request parameters",
        },
        429: {
            "model": ApiErrorResponse,
            "description": "Rate limited",
        },
        500: {
            "model": ApiErrorResponse,
            "description": "Unexpected error",
        },
    },
)


def unavailable(response_type, sources):
    return response_type(
        status="unavailable",
        data=None,
        meta=ResponseMeta(
            sources=sources,
            fetched_at=None,
            cache_status="none",
            source_time=None,
        ),
        error=ErrorInfo(
            code="DATA_SERVICE_NOT_READY",
            message="Data service is not available yet.",
        ),
    )


@router.get(
    "/location/search",
    response_model=LocationResponse,
    responses={503: {"model": LocationResponse}},
    tags=["location"],
)
async def location_search(
    query: Annotated[LocationQuery, Query()],
    response: Response,
) -> LocationResponse:
    response.status_code = 503
    return unavailable(LocationResponse, ["nominatim"])


@router.get(
    "/weather",
    response_model=WeatherResponse,
    responses={503: {"model": WeatherResponse}},
    tags=["weather"],
)
async def weather(
    query: Annotated[WeatherQuery, Query()],
    response: Response,
) -> WeatherResponse:
    response.status_code = 503
    return unavailable(WeatherResponse, ["open-meteo"])


@router.get(
    "/currency",
    response_model=CurrencyResponse,
    responses={503: {"model": CurrencyResponse}},
    tags=["currency"],
)
async def currency(
    query: Annotated[CurrencyQuery, Query()],
    response: Response,
) -> CurrencyResponse:
    response.status_code = 503
    return unavailable(CurrencyResponse, ["frankfurter"])


@router.get(
    "/currency/history",
    response_model=CurrencyResponse,
    responses={503: {"model": CurrencyResponse}},
    tags=["currency"],
)
async def currency_history(
    query: Annotated[CurrencyHistoryQuery, Query()],
    response: Response,
) -> CurrencyResponse:
    response.status_code = 503
    return unavailable(CurrencyResponse, ["frankfurter"])


@router.get(
    "/research",
    response_model=ResearchResponse,
    responses={503: {"model": ResearchResponse}},
    tags=["research"],
)
async def research(
    query: Annotated[ResearchQuery, Query()],
    response: Response,
) -> ResearchResponse:
    response.status_code = 503
    return unavailable(ResearchResponse, ["openalex", "crossref"])


@router.get(
    "/github/trending",
    response_model=GitHubResponse,
    responses={503: {"model": GitHubResponse}},
    tags=["github"],
)
async def github_trending(
    query: Annotated[GitHubQuery, Query()],
    response: Response,
) -> GitHubResponse:
    response.status_code = 503
    return unavailable(GitHubResponse, ["github"])


@router.get(
    "/dashboard",
    response_model=DashboardResponse,
    responses={503: {"model": DashboardResponse}},
    tags=["dashboard"],
)
async def dashboard(
    query: Annotated[DashboardQuery, Query()],
    request: Request,
    response: Response,
) -> DashboardResponse:
    response.status_code = 503

    return DashboardResponse(
        request_id=UUID(request.state.request_id),
        generated_at=datetime.now(timezone.utc),
        location=unavailable(LocationResponse, ["nominatim"]),
        weather=unavailable(WeatherResponse, ["open-meteo"]),
        currency=unavailable(CurrencyResponse, ["frankfurter"]),
        research=unavailable(
            ResearchResponse,
            ["openalex", "crossref"],
        ),
        github=unavailable(GitHubResponse, ["github"]),
    )
