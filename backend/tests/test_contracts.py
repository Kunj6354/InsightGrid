from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.requests import (
    CurrencyHistoryQuery,
    CurrencyQuery,
    DashboardQuery,
    GitHubQuery,
    LocationQuery,
    ResearchQuery,
    WeatherQuery,
)
from app.schemas.payloads import CurrencyRate
from app.schemas.responses import (
    CurrencyResponse,
    ErrorInfo,
    ResponseMeta,
)


def test_location_normalization():
    query = LocationQuery(q=" Vadodara ", country_code=" in ")

    assert query.q == "Vadodara"
    assert query.country_code == "IN"


@pytest.mark.parametrize("value", ["", " ", "x" * 121])
def test_invalid_location(value):
    with pytest.raises(ValidationError):
        LocationQuery(q=value)


@pytest.mark.parametrize(
    "lat,lon",
    [
        (91, 0),
        (-91, 0),
        (0, 181),
        (0, -181),
        (float("nan"), 0),
        (0, float("inf")),
    ],
)
def test_invalid_coordinates(lat, lon):
    with pytest.raises(ValidationError):
        WeatherQuery(lat=lat, lon=lon)


def test_coordinate_boundary_values():
    WeatherQuery(lat=-90, lon=180)


def test_currency_normalization_and_deduplication():
    query = CurrencyQuery(
        base="inr",
        quotes=["usd", "EUR", " USD "],
    )

    assert query.base == "INR"
    assert query.quotes == ["USD", "EUR"]


@pytest.mark.parametrize(
    "base,quotes",
    [
        ("INVALID", ["USD"]),
        ("INR", ["INR"]),
        ("INR", []),
        ("INR", ["US"]),
        ("INR", [
            "USD", "EUR", "GBP", "JPY", "AUD", "CAD",
            "CHF", "SGD", "NZD", "SEK", "NOK",
        ]),
    ],
)
def test_invalid_currency_queries(base, quotes):
    with pytest.raises(ValidationError):
        CurrencyQuery(base=base, quotes=quotes)


def test_currency_history_valid():
    query = CurrencyHistoryQuery(
        from_date=date(2025, 1, 1),
        to_date=date(2025, 12, 31),
    )

    assert query.from_date == date(2025, 1, 1)


@pytest.mark.parametrize(
    "start,end",
    [
        (date(2025, 6, 1), date(2025, 1, 1)),
        (date(2024, 1, 1), date(2025, 1, 1)),
        (date.today(), date.today() + timedelta(days=2)),
    ],
)
def test_invalid_currency_history(start, end):
    with pytest.raises(ValidationError):
        CurrencyHistoryQuery(from_date=start, to_date=end)


@pytest.mark.parametrize("limit", [0, 21])
def test_invalid_research_limit(limit):
    with pytest.raises(ValidationError):
        ResearchQuery(q="robotics", limit=limit)


@pytest.mark.parametrize("limit", [0, 21])
def test_invalid_github_limit(limit):
    with pytest.raises(ValidationError):
        GitHubQuery(limit=limit)


def test_dashboard_defaults():
    request = DashboardQuery()

    assert request.city == "Vadodara"
    assert request.base == "INR"
    assert request.quotes == ["USD", "EUR"]


def test_dashboard_coordinate_mode():
    request = DashboardQuery(lat=22.3, lon=73.2)

    assert request.city is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lat": 22.3},
        {"lon": 73.2},
        {"city": "Vadodara", "lat": 22.3, "lon": 73.2},
    ],
)
def test_invalid_dashboard_location(kwargs):
    with pytest.raises(ValidationError):
        DashboardQuery(**kwargs)


@pytest.mark.parametrize(
    "value",
    [0, -1, float("inf"), float("nan")],
)
def test_invalid_currency_rate(value):
    with pytest.raises(ValidationError):
        CurrencyRate(
            base="INR",
            quote="USD",
            rate=value,
            effective_date=date(2025, 1, 1),
        )


def test_unavailable_envelope():
    response = CurrencyResponse(
        status="unavailable",
        meta=ResponseMeta(sources=["frankfurter"]),
        error=ErrorInfo(
            code="PROVIDER_UNAVAILABLE",
            message="Currency service unavailable",
        ),
    )

    assert response.data is None


def test_unavailable_requires_error():
    with pytest.raises(ValidationError):
        CurrencyResponse(
            status="unavailable",
            meta=ResponseMeta(sources=["frankfurter"]),
        )


def test_fresh_requires_data():
    with pytest.raises(ValidationError):
        CurrencyResponse(
            status="fresh",
            meta=ResponseMeta(sources=["frankfurter"]),
        )


def test_stale_requires_age_and_reason():
    with pytest.raises(ValidationError):
        CurrencyResponse(
            status="stale",
            data=[],
            meta=ResponseMeta(sources=["frankfurter"]),
        )


def test_valid_stale_envelope():
    response = CurrencyResponse(
        status="stale",
        data=[],
        meta=ResponseMeta(
            sources=["frankfurter"],
            cache_status="stale",
            age_seconds=500,
            degradation_reason="provider_timeout",
        ),
    )

    assert response.status == "stale"


def test_unknown_source_timestamp_remains_null():
    meta = ResponseMeta(sources=["frankfurter"])

    assert meta.source_time is None
    assert meta.fetched_at is None


def test_unknown_request_field_rejected():
    with pytest.raises(ValidationError):
        LocationQuery(q="Vadodara", unexpected=True)


def test_typed_currency_response_schema():
    schema = CurrencyResponse.model_json_schema()

    assert "CurrencyRate" in schema["$defs"]
    assert "status" in schema["properties"]
    assert "meta" in schema["properties"]
