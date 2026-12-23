from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.integrations.frankfurter import UnsupportedCurrencyError
from app.integrations.endpoints import Operation
from app.services import unavailable, disabled_dashboard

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
    WeatherResponse,
)


class ApiErrorResponse(BaseModel):
    request_id: UUID
    error: ErrorInfo


async def check_limit(request: Request):
    client = request.client.host if request.client else "unknown"
    retry = request.app.state.client_limit.retry_after(client)
    if retry:
        raise HTTPException(429, headers={"Retry-After": str(retry)})


router = APIRouter(
    dependencies=[Depends(check_limit)],
    prefix="/api/v1",
    responses={
        422: {
            "model": ApiErrorResponse,
            "description": "Invalid request parameters",
        },
        429: {
            "model": ApiErrorResponse,
            "description": "Rate limited",
            "headers": {"Retry-After": {"schema": {"type": "integer"}}},
        },
        500: {
            "model": ApiErrorResponse,
            "description": "Unexpected error",
        },
    },
)


async def dispatch(request, response, query, operation=None):
    service = request.app.state.service
    try:
        if operation is None:
            identifier = UUID(request.state.request_id)
            result = (
                await service.dashboard(query, identifier)
                if service else disabled_dashboard(identifier)
            )
            modules = [result.weather, result.currency, result.research, result.github]
            if query.city is not None:
                modules.append(result.location)
            if all(module.status == "unavailable" for module in modules):
                response.status_code = 503
        else:
            result = (
                await service.standalone(operation, query)
                if service else unavailable(operation, "DATA_SERVICE_NOT_READY")
            )
            if result.status == "unavailable":
                response.status_code = 503
        return result
    except UnsupportedCurrencyError:
        raise RequestValidationError([]) from None


@router.get(
    "/location/search",
    response_model=LocationResponse,
    responses={503: {"model": LocationResponse}},
    tags=["location"],
)
async def location_search(
    query: Annotated[LocationQuery, Query()],
    request: Request,
    response: Response,
) -> LocationResponse:
    return await dispatch(request, response, query, Operation.LOCATION)


@router.get(
    "/weather",
    response_model=WeatherResponse,
    responses={503: {"model": WeatherResponse}},
    tags=["weather"],
)
async def weather(
    query: Annotated[WeatherQuery, Query()],
    request: Request,
    response: Response,
) -> WeatherResponse:
    return await dispatch(request, response, query, Operation.WEATHER)


@router.get(
    "/currency",
    response_model=CurrencyResponse,
    responses={503: {"model": CurrencyResponse}},
    tags=["currency"],
)
async def currency(
    query: Annotated[CurrencyQuery, Query()],
    request: Request,
    response: Response,
) -> CurrencyResponse:
    return await dispatch(request, response, query, Operation.CURRENCY)


@router.get(
    "/currency/history",
    response_model=CurrencyResponse,
    responses={503: {"model": CurrencyResponse}},
    tags=["currency"],
)
async def currency_history(
    query: Annotated[CurrencyHistoryQuery, Query()],
    request: Request,
    response: Response,
) -> CurrencyResponse:
    return await dispatch(request, response, query, Operation.CURRENCY_HISTORY)


@router.get(
    "/research",
    response_model=ResearchResponse,
    responses={503: {"model": ResearchResponse}},
    tags=["research"],
)
async def research(
    query: Annotated[ResearchQuery, Query()],
    request: Request,
    response: Response,
) -> ResearchResponse:
    return await dispatch(request, response, query, Operation.OPENALEX)


@router.get(
    "/github/trending",
    response_model=GitHubResponse,
    responses={503: {"model": GitHubResponse}},
    tags=["github"],
)
async def github_trending(
    query: Annotated[GitHubQuery, Query()],
    request: Request,
    response: Response,
) -> GitHubResponse:
    return await dispatch(request, response, query, Operation.GITHUB)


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
    return await dispatch(request, response, query)
