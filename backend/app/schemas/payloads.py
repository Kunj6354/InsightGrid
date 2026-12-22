from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
)

from app.schemas.requests import CurrencyCode, Latitude, Longitude


FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
PositiveRate = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegativeInt = Annotated[int, Field(ge=0)]


class PayloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LocationCandidate(PayloadModel):
    identifier: str
    display_name: str
    country: str | None = None
    latitude: Latitude
    longitude: Longitude
    attribution: str


class CurrentWeather(PayloadModel):
    temperature: FiniteFloat
    humidity: float = Field(ge=0, le=100, allow_inf_nan=False)
    wind_speed: float = Field(ge=0, allow_inf_nan=False)
    precipitation: float = Field(ge=0, allow_inf_nan=False)
    weather_code: NonNegativeInt


class DailyWeather(PayloadModel):
    date: date
    temperature_min: FiniteFloat
    temperature_max: FiniteFloat
    precipitation: float = Field(ge=0, allow_inf_nan=False)
    weather_code: NonNegativeInt


class WeatherUnits(PayloadModel):
    temperature: str
    humidity: str
    wind_speed: str
    precipitation: str


class WeatherData(PayloadModel):
    latitude: Latitude
    longitude: Longitude
    source_timestamp: AwareDatetime
    timezone: str
    current: CurrentWeather
    units: WeatherUnits
    forecast: list[DailyWeather] = Field(min_length=7, max_length=7)


class CurrencyRate(PayloadModel):
    base: CurrencyCode
    quote: CurrencyCode
    rate: PositiveRate
    effective_date: date


class ResearchCitation(PayloadModel):
    provider: Literal["openalex", "crossref"]
    count: NonNegativeInt


class ResearchItem(PayloadModel):
    title: str
    authors: list[str]
    publication_year: int | None = None
    publication_date: date | None = None
    doi: str | None = None

    provider_ids: dict[str, str]
    links: list[HttpUrl]
    citations: list[ResearchCitation]


class GitHubRepository(PayloadModel):
    full_name: str
    url: HttpUrl
    description: str | None = None
    language: str | None = None
    stars: NonNegativeInt
    forks: NonNegativeInt
    created_at: AwareDatetime
    updated_at: AwareDatetime | None = None
    pushed_at: AwareDatetime | None = None


class GitHubData(PayloadModel):
    repositories: list[GitHubRepository]
    ranking: Literal["total_stars_desc"] = "total_stars_desc"
    creation_window_days: Literal[30] = 30
    minimum_stars_exclusive: Literal[10] = 10
    incomplete_results: bool
