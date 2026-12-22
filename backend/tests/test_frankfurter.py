import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.frankfurter import (
    FrankfurterAdapter,
    UnsupportedCurrencyError,
)
from app.integrations.transport import ProviderTransport
from app.schemas.requests import CurrencyHistoryQuery, CurrencyQuery


FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "frankfurter"
    / "responses.json"
)


class FixtureQuota:
    async def reserve(self, provider, deadline):
        assert provider == "frankfurter"
        return True


def fixture_data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def supported():
    return FrankfurterAdapter.normalize_catalog(
        fixture_data()["catalog"]
    )


def history_query():
    return CurrencyHistoryQuery(
        from_date=date(2025, 1, 1),
        to_date=date(2025, 1, 10),
    )


def test_catalog_filters_non_currency_assets():
    assert supported() == frozenset({"INR", "USD", "EUR", "GBP"})


@pytest.mark.asyncio
async def test_catalog_endpoint():
    def handler(request):
        assert request.url.host == "api.frankfurter.dev"
        assert request.url.path == "/v2/currencies"

        return httpx.Response(
            200,
            json=fixture_data()["catalog"],
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        assert await adapter.supported_currencies() == supported()


@pytest.mark.parametrize("payload", [
    None,
    {},
    [],
    [{}],
    [{"iso_code": "USD", "type": "currency", "name": ""}],
    [{"iso_code": "USD", "type": "unknown", "name": "US Dollar"}],
    [{"iso_code": "XAU", "type": "metal", "name": "Gold"}],
])
def test_malformed_catalog_rejected(payload):
    with pytest.raises(ProviderFailure) as exc:
        FrankfurterAdapter.normalize_catalog(payload)

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.asyncio
async def test_latest_rates():
    def handler(request):
        assert request.url.path == "/v2/rates"
        assert request.url.params["base"] == "INR"
        assert request.url.params["quotes"] == "USD,EUR"

        return httpx.Response(
            200,
            json=fixture_data()["latest"],
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        result = await adapter.latest(
            CurrencyQuery(),
            supported(),
        )

        assert len(result) == 2
        assert [row.quote for row in result] == ["EUR", "USD"]
        assert result[0].effective_date == date(2025, 1, 2)
        assert result[1].effective_date == date(2025, 1, 3)


@pytest.mark.asyncio
async def test_historical_rates():
    def handler(request):
        assert request.url.path == "/v2/rates"
        assert request.url.params["from"] == "2025-01-01"
        assert request.url.params["to"] == "2025-01-10"

        return httpx.Response(
            200,
            json=fixture_data()["history"],
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        result = await adapter.history(
            history_query(),
            supported(),
        )

        assert len(result) == 3
        assert [row.quote for row in result] == ["EUR", "USD", "USD"]
        assert result[1].effective_date == date(2025, 1, 3)
        assert result[2].effective_date == date(2025, 1, 6)


def test_empty_rates_preserved():
    assert FrankfurterAdapter.normalize_rates(
        [],
        CurrencyQuery(),
    ) == []


def test_partial_quotes_preserved():
    result = FrankfurterAdapter.normalize_rates(
        fixture_data()["latest"][:1],
        CurrencyQuery(),
    )

    assert len(result) == 1
    assert result[0].quote == "USD"


@pytest.mark.parametrize(
    "field,value",
    [
        ("base", "GBP"),
        ("quote", "JPY"),
        ("rate", 0),
        ("rate", -1),
        ("rate", True),
        ("rate", "0.012"),
        ("rate", float("nan")),
        ("rate", float("inf")),
        ("date", "invalid"),
        ("date", "2099-01-01"),
    ],
)
def test_invalid_rate_values(field, value):
    entry = fixture_data()["latest"][0]
    entry[field] = value

    with pytest.raises(ProviderFailure) as exc:
        FrankfurterAdapter.normalize_rates(
            [entry],
            CurrencyQuery(),
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


def test_duplicate_latest_rate_rejected():
    entry = fixture_data()["latest"][0]

    with pytest.raises(ProviderFailure):
        FrankfurterAdapter.normalize_rates(
            [entry, entry],
            CurrencyQuery(),
        )


def test_duplicate_historical_rate_rejected():
    entry = fixture_data()["history"][0]

    with pytest.raises(ProviderFailure):
        FrankfurterAdapter.normalize_rates(
            [entry, entry],
            history_query(),
        )


def test_rate_outside_history_rejected():
    entry = fixture_data()["history"][0]
    entry["date"] = "2024-12-31"

    with pytest.raises(ProviderFailure):
        FrankfurterAdapter.normalize_rates(
            [entry],
            history_query(),
        )


@pytest.mark.asyncio
async def test_unsupported_currency_blocks_request():
    def handler(request):
        raise AssertionError("Unexpected outbound request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(UnsupportedCurrencyError):
            await adapter.latest(
                CurrencyQuery(quotes=["ZZZ"]),
                supported(),
            )


@pytest.mark.asyncio
async def test_missing_catalog_blocks_request():
    def handler(request):
        raise AssertionError("Unexpected outbound request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.latest(
                CurrencyQuery(),
                frozenset(),
            )

        assert exc.value.code == FailureCode.UNAVAILABLE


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
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.latest(CurrencyQuery(), supported())

        assert exc.value.code == FailureCode.RATE_LIMITED


@pytest.mark.asyncio
async def test_timeout_propagated():
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.latest(
                CurrencyQuery(),
                supported(),
                deadline=asyncio.get_running_loop().time() + 0.1,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
async def test_default_quota_blocks_currency_requests():
    def handler(request):
        raise AssertionError("Unexpected outbound request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = FrankfurterAdapter(
            ProviderTransport(client)
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.latest(CurrencyQuery(), supported())

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
