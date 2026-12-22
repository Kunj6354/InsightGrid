import asyncio
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, TypeAdapter

from app.integrations.crossref import CrossrefAdapter
from app.integrations.endpoints import ENDPOINTS, Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.frankfurter import FrankfurterAdapter
from app.integrations.github import GitHubAdapter
from app.integrations.nominatim import NominatimAdapter
from app.integrations.open_meteo import OpenMeteoAdapter
from app.integrations.openalex import OpenAlexAdapter
from app.integrations.research_common import merge_research_items
from app.integrations.transport import ProviderTransport

from app.schemas.payloads import (
    CurrencyRate,
    GitHubData,
    LocationCandidate,
    ResearchItem,
    WeatherData,
)
from app.schemas.requests import (
    CurrencyHistoryQuery,
    CurrencyQuery,
    GitHubQuery,
    LocationQuery,
    ResearchQuery,
    WeatherQuery,
)


FIXTURES = Path(__file__).parent / "fixtures"

NOW = datetime(
    2026, 12, 22, 12, 0, 0,
    tzinfo=timezone.utc,
)

OPENALEX_KEY = "synthetic-openalex-key"
GITHUB_TOKEN = "synthetic-github-token"
CONTACT = "integration@example.invalid"

PROVIDERS = {
    "nominatim",
    "open-meteo",
    "frankfurter",
    "openalex",
    "crossref",
    "github",
}


def load_fixture(relative):
    return json.loads(
        (FIXTURES / relative).read_text(encoding="utf-8")
    )


class RecordingQuota:
    def __init__(self, denied=()):
        self.denied = set(denied)
        self.calls = []

    async def reserve(self, provider, deadline):
        assert provider in PROVIDERS
        assert deadline > asyncio.get_running_loop().time()

        self.calls.append(provider)

        return provider not in self.denied


class FixtureWorld:
    def __init__(self, failing=()):
        self.failing = set(failing)

        self.location = load_fixture(
            "nominatim/search_success.json"
        )

        self.weather = load_fixture(
            "open_meteo/forecast_success.json"
        )

        self.currency = load_fixture(
            "frankfurter/responses.json"
        )

        self.openalex = load_fixture(
            "research/openalex.json"
        )

        self.crossref = load_fixture(
            "research/crossref.json"
        )

        self.github = load_fixture(
            "github/search_success.json"
        )

        self.rates_key = "latest"
        self.requests = []

        self.active = 0
        self.peak = 0

        self.provider_active = Counter()
        self.provider_peak = Counter()

        self.registry = {}

        for endpoint in ENDPOINTS.values():
            url = httpx.URL(endpoint.url)

            self.registry[(url.host, url.path)] = (
                endpoint.provider
            )

    def query_for_rates(self, key):
        rows = self.currency[key]

        bases = {row["base"] for row in rows}
        assert len(bases) == 1

        base = next(iter(bases))

        quotes = sorted({
            row["quote"]
            for row in rows
        })

        if key == "latest":
            return CurrencyQuery(
                base=base,
                quotes=quotes,
            )

        dates = [
            date.fromisoformat(row["date"])
            for row in rows
        ]

        return CurrencyHistoryQuery(
            base=base,
            quotes=quotes,
            from_date=min(dates),
            to_date=max(dates),
        )

    def supported(self):
        return FrankfurterAdapter.normalize_catalog(
            self.currency["catalog"]
        )

    async def handle(self, request):
        assert request.method == "GET"
        assert request.url.scheme == "https"

        key = (request.url.host, request.url.path)

        assert key in self.registry, (
            "Unexpected outbound endpoint"
        )

        provider = self.registry[key]

        self.requests.append((provider, request))

        self.active += 1
        self.peak = max(self.peak, self.active)

        self.provider_active[provider] += 1

        self.provider_peak[provider] = max(
            self.provider_peak[provider],
            self.provider_active[provider],
        )

        try:
            await asyncio.sleep(0.02)

            if provider in self.failing:
                return httpx.Response(503)

            if provider == "nominatim":
                payload = self.location

            elif provider == "open-meteo":
                payload = self.weather

            elif provider == "frankfurter":
                if request.url.path == "/v2/currencies":
                    payload = self.currency["catalog"]
                else:
                    payload = self.currency[self.rates_key]

            elif provider == "openalex":
                payload = self.openalex

            elif provider == "crossref":
                payload = self.crossref

            elif provider == "github":
                payload = self.github

            else:
                raise AssertionError("Unexpected provider")

            return httpx.Response(
                200,
                json=payload,
            )

        finally:
            self.active -= 1
            self.provider_active[provider] -= 1


def adapter_calls(transport, world, supported):
    return {
        "nominatim": NominatimAdapter(
            transport,
            contact=CONTACT,
        ).search(
            LocationQuery(q="Vadodara")
        ),

        "open-meteo": OpenMeteoAdapter(
            transport,
        ).weather(
            WeatherQuery(
                lat=22.3072,
                lon=73.1812,
            )
        ),

        "frankfurter": FrankfurterAdapter(
            transport,
        ).latest(
            world.query_for_rates("latest"),
            supported,
        ),

        "openalex": OpenAlexAdapter(
            transport,
            api_key=SecretStr(OPENALEX_KEY),
        ).search(
            ResearchQuery(q="machine learning")
        ),

        "crossref": CrossrefAdapter(
            transport,
            mailto=CONTACT,
        ).search(
            ResearchQuery(q="machine learning")
        ),

        "github": GitHubAdapter(
            transport,
            token=SecretStr(GITHUB_TOKEN),
        ).trending(
            GitHubQuery(),
            now=NOW,
        ),
    }


async def collect(calls, *, return_exceptions=False):
    values = await asyncio.gather(
        *calls.values(),
        return_exceptions=return_exceptions,
    )

    return dict(zip(calls, values))


def assert_roundtrip(model, value):
    adapter = TypeAdapter(model)

    encoded = adapter.dump_json(value)

    assert adapter.validate_json(encoded) == value


@pytest.mark.asyncio
async def test_all_six_providers_share_one_transport():
    world = FixtureWorld()
    quota = RecordingQuota()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(world.handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=quota,
            concurrency=6,
        )

        currency = FrankfurterAdapter(transport)

        supported = await currency.supported_currencies()

        assert supported == world.supported()

        results = await collect(
            adapter_calls(
                transport,
                world,
                supported,
            )
        )

        world.rates_key = "history"

        history = await currency.history(
            world.query_for_rates("history"),
            supported,
        )

    assert set(results) == PROVIDERS

    locations = results["nominatim"]
    weather = results["open-meteo"]
    rates = results["frankfurter"]
    openalex = results["openalex"]
    crossref = results["crossref"]
    github = results["github"]

    assert locations
    assert len(weather.forecast) == 7
    assert rates
    assert history
    assert openalex
    assert crossref
    assert github.repositories

    assert_roundtrip(list[LocationCandidate], locations)
    assert_roundtrip(WeatherData, weather)
    assert_roundtrip(list[CurrencyRate], rates)
    assert_roundtrip(list[CurrencyRate], history)
    assert_roundtrip(list[ResearchItem], openalex)
    assert_roundtrip(list[ResearchItem], crossref)
    assert_roundtrip(GitHubData, github)

    primary_dois = {
        item.doi for item in openalex if item.doi
    }

    secondary_dois = {
        item.doi for item in crossref if item.doi
    }

    shared_dois = primary_dois & secondary_dois

    assert shared_dois

    merged = merge_research_items(
        openalex,
        crossref,
        limit=20,
    )

    merged_dois = [
        item.doi for item in merged if item.doi
    ]

    assert len(merged_dois) == len(set(merged_dois))

    for doi in shared_dois:
        result = next(
            item for item in merged if item.doi == doi
        )

        sources = {
            citation.provider
            for citation in result.citations
        }

        assert sources == {"openalex", "crossref"}

    expected = Counter({
        "nominatim": 1,
        "open-meteo": 1,
        "frankfurter": 3,
        "openalex": 1,
        "crossref": 1,
        "github": 1,
    })

    assert Counter(quota.calls) == expected

    assert Counter(
        provider
        for provider, _ in world.requests
    ) == expected

    assert len(world.requests) == 8

    for provider, request in world.requests:
        authorization = request.headers.get(
            "Authorization"
        )

        if provider == "openalex":
            assert authorization == (
                f"Bearer {OPENALEX_KEY}"
            )

        elif provider == "github":
            assert authorization == (
                f"Bearer {GITHUB_TOKEN}"
            )

            assert request.headers.get(
                "X-GitHub-Api-Version"
            ) == "2026-03-10"

        else:
            assert authorization is None

        if provider != "github":
            assert "X-GitHub-Api-Version" not in (
                request.headers
            )

        assert OPENALEX_KEY not in str(request.url)
        assert GITHUB_TOKEN not in str(request.url)

    assert world.active == 0
    assert all(
        count == 1
        for count in world.provider_peak.values()
    )


@pytest.mark.asyncio
async def test_global_and_provider_concurrency_limits():
    world = FixtureWorld()
    quota = RecordingQuota()

    operations = [
        Operation.CURRENCY,
        Operation.CURRENCY_HISTORY,
        Operation.LOCATION,
        Operation.WEATHER,
        Operation.OPENALEX,
        Operation.CROSSREF,
        Operation.GITHUB,
    ]

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(world.handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=quota,
            concurrency=2,
        )

        results = await asyncio.gather(
            *(
                transport.request_json(
                    operation,
                    {},
                )
                for operation in operations
            )
        )

    assert len(results) == 7
    assert len(world.requests) == 7
    assert len(quota.calls) == 7

    assert world.peak == 2

    assert world.provider_peak["frankfurter"] == 1

    assert all(
        count == 1
        for count in world.provider_peak.values()
    )

    assert world.active == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure_mode,expected_code,expected_outbound",
    [
        (
            "quota",
            FailureCode.QUOTA_UNAVAILABLE,
            5,
        ),
        (
            "upstream",
            FailureCode.UNAVAILABLE,
            6,
        ),
    ],
)
async def test_provider_failure_is_isolated(
    failure_mode,
    expected_code,
    expected_outbound,
):
    world = FixtureWorld(
        failing={"openalex"}
        if failure_mode == "upstream"
        else set()
    )

    quota = RecordingQuota(
        denied={"openalex"}
        if failure_mode == "quota"
        else set()
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(world.handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=quota,
            max_attempts=1,
        )

        results = await collect(
            adapter_calls(
                transport,
                world,
                world.supported(),
            ),
            return_exceptions=True,
        )

    failure = results["openalex"]

    assert isinstance(failure, ProviderFailure)
    assert failure.code == expected_code

    assert OPENALEX_KEY not in str(failure)

    for provider, result in results.items():
        if provider != "openalex":
            assert not isinstance(
                result,
                BaseException,
            )

    assert results["crossref"]
    assert results["github"].repositories

    assert set(quota.calls) == PROVIDERS
    assert len(world.requests) == expected_outbound

    if failure_mode == "quota":
        assert "openalex" not in {
            provider
            for provider, _ in world.requests
        }


@pytest.mark.asyncio
async def test_default_quota_denies_all_six_adapters():
    world = FixtureWorld()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(world.handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(client)

        calls = adapter_calls(
            transport,
            world,
            world.supported(),
        )

        calls["currency_catalog"] = (
            FrankfurterAdapter(
                transport
            ).supported_currencies()
        )

        calls["currency_history"] = (
            FrankfurterAdapter(
                transport
            ).history(
                world.query_for_rates("history"),
                world.supported(),
            )
        )

        results = await collect(
            calls,
            return_exceptions=True,
        )

    assert len(results) == 8

    for result in results.values():
        assert isinstance(
            result,
            ProviderFailure,
        )

        assert result.code == (
            FailureCode.QUOTA_UNAVAILABLE
        )

    assert world.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operation,headers",
    [
        (
            Operation.WEATHER,
            {
                "Authorization":
                    "Bearer synthetic-secret",
            },
        ),
        (
            Operation.OPENALEX,
            {
                "X-GitHub-Api-Version":
                    "2026-03-10",
            },
        ),
    ],
)
async def test_disallowed_credentials_blocked_before_request(
    operation,
    headers,
):
    world = FixtureWorld()
    quota = RecordingQuota()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(world.handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=quota,
        )

        with pytest.raises(ValueError):
            await transport.request_json(
                operation,
                {},
                headers=headers,
            )

    assert quota.calls == []
    assert world.requests == []
