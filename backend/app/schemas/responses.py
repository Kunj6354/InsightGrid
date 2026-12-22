from datetime import date, timedelta
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.payloads import (
    CurrencyRate,
    GitHubData,
    LocationCandidate,
    ResearchItem,
    WeatherData,
)


Provider = Literal[
    "nominatim",
    "open-meteo",
    "frankfurter",
    "openalex",
    "crossref",
    "github",
]

Status = Literal[
    "fresh",
    "stale",
    "empty",
    "unavailable",
    "selection_required",
]

CacheStatus = Literal["hit", "miss", "stale", "none"]

T = TypeVar("T")


def require_utc(value):
    if value is not None and value.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return value


class ResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorInfo(ResponseModel):
    code: str
    message: str


class ResponseMeta(ResponseModel):
    sources: list[Provider]
    fetched_at: AwareDatetime | None = None
    cache_status: CacheStatus = "none"
    source_time: AwareDatetime | date | None = None
    attribution: list[str] = Field(default_factory=list)
    age_seconds: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    degradation_reason: str | None = None

    @field_validator("fetched_at")
    @classmethod
    def validate_fetched_at(cls, value):
        return require_utc(value)


class ModuleEnvelope(ResponseModel, Generic[T]):
    status: Status
    data: T | None = None
    meta: ResponseMeta
    error: ErrorInfo | None = None

    @model_validator(mode="after")
    def validate_status(self):
        if self.status in {"fresh", "stale", "selection_required"}:
            if self.data is None:
                raise ValueError("Data is required for this status")

        if self.status == "stale":
            if self.meta.age_seconds is None:
                raise ValueError("Stale response requires age")

            if not self.meta.degradation_reason:
                raise ValueError("Stale response requires degradation reason")

        if self.status == "unavailable":
            if self.error is None or self.data is not None:
                raise ValueError(
                    "Unavailable response requires error and no data"
                )

        if self.status == "fresh" and self.error is not None:
            raise ValueError("Fresh response must not contain an error")

        return self


LocationResponse = ModuleEnvelope[list[LocationCandidate]]
WeatherResponse = ModuleEnvelope[WeatherData]
CurrencyResponse = ModuleEnvelope[list[CurrencyRate]]
ResearchResponse = ModuleEnvelope[list[ResearchItem]]
GitHubResponse = ModuleEnvelope[GitHubData]


class DashboardResponse(ResponseModel):
    request_id: UUID
    generated_at: AwareDatetime

    location: LocationResponse
    weather: WeatherResponse
    currency: CurrencyResponse
    research: ResearchResponse
    github: GitHubResponse

    @field_validator("generated_at")
    @classmethod
    def validate_generated_at(cls, value):
        return require_utc(value)
