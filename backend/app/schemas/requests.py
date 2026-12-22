from datetime import date, datetime, timezone
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


def normalize_code(value):
    if isinstance(value, str):
        return value.strip().upper()
    return value


SearchText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]

CurrencyCode = Annotated[
    str,
    BeforeValidator(normalize_code),
    StringConstraints(pattern=r"^[A-Z]{3}$"),
]

CountryCode = Annotated[
    str,
    BeforeValidator(normalize_code),
    StringConstraints(pattern=r"^[A-Z]{2}$"),
]

Latitude = Annotated[
    float,
    Field(ge=-90, le=90, allow_inf_nan=False),
]

Longitude = Annotated[
    float,
    Field(ge=-180, le=180, allow_inf_nan=False),
]

ResultLimit = Annotated[int, Field(ge=1, le=20)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class LocationQuery(RequestModel):
    q: SearchText
    country_code: CountryCode | None = None
    limit: int = Field(default=5, ge=1, le=5)


class WeatherQuery(RequestModel):
    lat: Latitude
    lon: Longitude


class CurrencyQuery(RequestModel):
    base: CurrencyCode = "INR"
    quotes: list[CurrencyCode] = Field(
        default_factory=lambda: ["USD", "EUR"],
        min_length=1,
        max_length=50,
    )

    @field_validator("quotes")
    @classmethod
    def normalize_quotes(cls, quotes):
        distinct = list(dict.fromkeys(quotes))

        if len(distinct) > 10:
            raise ValueError("At most ten distinct quotes are allowed")

        return distinct

    @model_validator(mode="after")
    def validate_pair(self):
        if self.base in self.quotes:
            raise ValueError("Base must not appear in quotes")
        return self


class CurrencyHistoryQuery(CurrencyQuery):
    from_date: date = Field(alias="from")
    to_date: date = Field(alias="to")

    @model_validator(mode="after")
    def validate_date_range(self):
        today = datetime.now(timezone.utc).date()

        if self.from_date > self.to_date:
            raise ValueError("Date range must be ordered")

        if self.to_date > today:
            raise ValueError("Future dates are not allowed")

        if (self.to_date - self.from_date).days + 1 > 366:
            raise ValueError("Date range must not exceed 366 days")

        return self


class ResearchQuery(RequestModel):
    q: SearchText
    limit: ResultLimit = 10


class GitHubQuery(RequestModel):
    limit: ResultLimit = 10


class DashboardQuery(CurrencyQuery):
    city: SearchText | None = None
    lat: Latitude | None = None
    lon: Longitude | None = None
    topic: SearchText = "machine learning"

    @model_validator(mode="after")
    def validate_location(self):
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Latitude and longitude are required together")

        if self.city is not None and self.lat is not None:
            raise ValueError("City and coordinates are mutually exclusive")

        if self.city is None and self.lat is None:
            self.city = "Vadodara"

        return self
