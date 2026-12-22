import math
from datetime import date, datetime, timedelta, timezone

from pydantic import ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import (
    CurrentWeather,
    DailyWeather,
    WeatherData,
    WeatherUnits,
)
from app.schemas.requests import WeatherQuery


ATTRIBUTION = (
    "Weather data: Open-Meteo, CC BY 4.0; "
    "normalized by InsightGrid"
)

ATTRIBUTION_URL = "https://open-meteo.com/"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"


CURRENT_FIELDS = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "precipitation",
    "weather_code",
)

DAILY_FIELDS = (
    "temperature_2m_min",
    "temperature_2m_max",
    "precipitation_sum",
    "weather_code",
)

CURRENT_UNITS = {
    "temperature_2m": "\u00b0C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "km/h",
    "precipitation": "mm",
}

DAILY_UNITS = {
    "temperature_2m_min": "\u00b0C",
    "temperature_2m_max": "\u00b0C",
    "precipitation_sum": "mm",
}


def finite_number(value):
    if isinstance(value, bool):
        raise ValueError("Boolean is not a weather measurement")

    if not isinstance(value, (int, float)):
        raise ValueError("Invalid weather measurement")

    if not math.isfinite(value):
        raise ValueError("Non-finite weather measurement")

    return value


def weather_code(value):
    if type(value) is not int or not 0 <= value <= 99:
        raise ValueError("Invalid weather code")

    return value


def validate_units(actual, expected):
    if not isinstance(actual, dict):
        raise ValueError("Missing units")

    for field, unit in expected.items():
        if actual.get(field) != unit:
            raise ValueError("Unexpected weather unit")


def utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")

    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    if timestamp.utcoffset() != timedelta(0):
        raise ValueError("Unexpected timestamp offset")

    return timestamp.astimezone(timezone.utc)


class OpenMeteoAdapter:
    def __init__(self, transport: ProviderTransport):
        self.transport = transport

    async def weather(
        self,
        query: WeatherQuery,
        *,
        deadline: float | None = None,
    ) -> WeatherData:
        params = {
            "latitude": query.lat,
            "longitude": query.lon,
            "current": ",".join(CURRENT_FIELDS),
            "daily": ",".join(DAILY_FIELDS),
            "forecast_days": 7,
            "temperature_unit": "celsius",
            "wind_speed_unit": "kmh",
            "precipitation_unit": "mm",
            "timezone": "GMT",
            "timeformat": "iso8601",
        }

        payload = await self.transport.request_json(
            Operation.WEATHER,
            params,
            deadline=deadline,
        )

        return self.normalize(payload)

    @staticmethod
    def normalize(payload) -> WeatherData:
        try:
            if not isinstance(payload, dict):
                raise ValueError("Invalid weather response")

            provider_timezone = payload["timezone"]
            offset = payload["utc_offset_seconds"]

            if provider_timezone not in {"GMT", "UTC"}:
                raise ValueError("Unexpected provider timezone")

            if type(offset) is not int or offset != 0:
                raise ValueError("Unexpected provider UTC offset")

            validate_units(payload["current_units"], CURRENT_UNITS)
            validate_units(payload["daily_units"], DAILY_UNITS)

            current = payload["current"]
            daily = payload["daily"]

            if not isinstance(current, dict) or not isinstance(daily, dict):
                raise ValueError("Invalid weather data")

            current_weather = CurrentWeather(
                temperature=finite_number(current["temperature_2m"]),
                humidity=finite_number(current["relative_humidity_2m"]),
                wind_speed=finite_number(current["wind_speed_10m"]),
                precipitation=finite_number(current["precipitation"]),
                weather_code=weather_code(current["weather_code"]),
            )

            for field in ("time", *DAILY_FIELDS):
                values = daily.get(field)

                if not isinstance(values, list) or len(values) != 7:
                    raise ValueError("Incomplete seven-day forecast")

            forecast = []

            for index in range(7):
                forecast_date = date.fromisoformat(daily["time"][index])

                minimum = finite_number(
                    daily["temperature_2m_min"][index]
                )

                maximum = finite_number(
                    daily["temperature_2m_max"][index]
                )

                if minimum > maximum:
                    raise ValueError("Invalid temperature range")

                if forecast:
                    expected = forecast[-1].date + timedelta(days=1)

                    if forecast_date != expected:
                        raise ValueError("Forecast dates are not consecutive")

                forecast.append(
                    DailyWeather(
                        date=forecast_date,
                        temperature_min=minimum,
                        temperature_max=maximum,
                        precipitation=finite_number(
                            daily["precipitation_sum"][index]
                        ),
                        weather_code=weather_code(
                            daily["weather_code"][index]
                        ),
                    )
                )

            return WeatherData(
                latitude=finite_number(payload["latitude"]),
                longitude=finite_number(payload["longitude"]),
                source_timestamp=utc_timestamp(current["time"]),
                timezone=provider_timezone,
                current=current_weather,
                forecast=forecast,
                units=WeatherUnits(
                    temperature=CURRENT_UNITS["temperature_2m"],
                    humidity=CURRENT_UNITS["relative_humidity_2m"],
                    wind_speed=CURRENT_UNITS["wind_speed_10m"],
                    precipitation=CURRENT_UNITS["precipitation"],
                ),
            )

        except (
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
            ValidationError,
        ):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None
