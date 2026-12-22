import asyncio
import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.open_meteo import OpenMeteoAdapter
from app.integrations.transport import ProviderTransport
from app.schemas.requests import WeatherQuery


FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "open_meteo"
    / "forecast_success.json"
)


class FixtureQuota:
    async def reserve(self, provider, deadline):
        assert provider == "open-meteo"
        return True


def fixture_data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_weather_success():
    def handler(request):
        assert request.url.host == "api.open-meteo.com"
        assert request.url.path == "/v1/forecast"

        params = request.url.params

        assert params["latitude"] == "22.3"
        assert params["longitude"] == "73.2"
        assert params["forecast_days"] == "7"
        assert params["timezone"] == "GMT"
        assert params["temperature_unit"] == "celsius"
        assert params["wind_speed_unit"] == "kmh"
        assert params["precipitation_unit"] == "mm"

        assert "relative_humidity_2m" in params["current"]
        assert "precipitation_sum" in params["daily"]

        return httpx.Response(200, json=fixture_data())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = OpenMeteoAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        result = await adapter.weather(
            WeatherQuery(lat=22.3, lon=73.2)
        )

        assert result.current.temperature == 25.5
        assert result.current.humidity == 55
        assert result.current.wind_speed == 12.4
        assert result.current.weather_code == 1
        assert len(result.forecast) == 7
        assert result.source_timestamp.utcoffset() == timedelta(0)


def test_forecast_dates_preserved():
    result = OpenMeteoAdapter.normalize(fixture_data())

    assert str(result.forecast[0].date) == "2026-12-22"
    assert str(result.forecast[-1].date) == "2026-12-28"


def test_provider_coordinates_preserved():
    data = fixture_data()
    data["latitude"] = 22.31

    result = OpenMeteoAdapter.normalize(data)

    assert result.latitude == 22.31


def test_metric_units_preserved():
    result = OpenMeteoAdapter.normalize(fixture_data())

    assert result.units.temperature == "\u00b0C"
    assert result.units.humidity == "%"
    assert result.units.wind_speed == "km/h"
    assert result.units.precipitation == "mm"


@pytest.mark.parametrize("payload", [
    None,
    [],
    {},
    {"error": True, "reason": "private provider details"},
])
def test_missing_weather_payload_rejected(payload):
    with pytest.raises(ProviderFailure) as exc:
        OpenMeteoAdapter.normalize(payload)

    assert exc.value.code == FailureCode.INVALID_PAYLOAD
    assert "private provider" not in str(exc.value)


@pytest.mark.parametrize("field,value", [
    ("temperature_2m", None),
    ("temperature_2m", float("nan")),
    ("temperature_2m", True),
    ("relative_humidity_2m", 101),
    ("relative_humidity_2m", -1),
    ("wind_speed_10m", -1),
    ("precipitation", -1),
    ("weather_code", 100),
    ("weather_code", 1.5),
    ("time", "invalid"),
    ("time", "2026-12-22T12:00:00+05:30"),
])
def test_invalid_current_values(field, value):
    payload = fixture_data()
    payload["current"][field] = value

    with pytest.raises(ProviderFailure) as exc:
        OpenMeteoAdapter.normalize(payload)

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.parametrize("field", [
    "time",
    "temperature_2m_min",
    "temperature_2m_max",
    "precipitation_sum",
    "weather_code",
])
def test_truncated_forecast_rejected(field):
    payload = fixture_data()
    payload["daily"][field] = payload["daily"][field][:-1]

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


def test_nonconsecutive_forecast_dates_rejected():
    payload = fixture_data()
    payload["daily"]["time"][1] = "2026-12-26"

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


def test_inverted_temperature_range_rejected():
    payload = fixture_data()
    payload["daily"]["temperature_2m_min"][0] = 100

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


def test_invalid_daily_precipitation_rejected():
    payload = fixture_data()
    payload["daily"]["precipitation_sum"][0] = -1

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


def test_unexpected_units_rejected():
    payload = fixture_data()
    payload["current_units"]["temperature_2m"] = "\u00b0F"

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


def test_unexpected_timezone_rejected():
    payload = fixture_data()
    payload["timezone"] = "Asia/Kolkata"
    payload["utc_offset_seconds"] = 19800

    with pytest.raises(ProviderFailure):
        OpenMeteoAdapter.normalize(payload)


@pytest.mark.asyncio
async def test_rate_limit_propagated():
    def handler(request):
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = OpenMeteoAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.weather(WeatherQuery(lat=22.3, lon=73.2))

        assert exc.value.code == FailureCode.RATE_LIMITED


@pytest.mark.asyncio
async def test_timeout_propagated():
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = OpenMeteoAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.weather(
                WeatherQuery(lat=22.3, lon=73.2),
                deadline=asyncio.get_running_loop().time() + 0.1,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
async def test_default_quota_prevents_request():
    def handler(request):
        raise AssertionError("Unexpected network request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = OpenMeteoAdapter(ProviderTransport(client))

        with pytest.raises(ProviderFailure) as exc:
            await adapter.weather(WeatherQuery(lat=22.3, lon=73.2))

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
