import asyncio
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cache.policy import policy_for
from app.cache.quota import RESERVE_QUOTA_SCRIPT
from app.cache.store import RedisCache, utc_now
from app.integrations.endpoints import Operation as Op
from app.main import create_app
from app.schemas.requests import DashboardQuery
from app.services import DataService
from provider_fixtures import Providers, configuration, fixture
from test_cache_coalescing import SimulatedRedis, payload, query


class RedisDouble(SimulatedRedis):
    deny = False

    async def aclose(self):
        pass

    async def eval(self, script, count, *args):
        if script == RESERVE_QUOTA_SCRIPT:
            return [0, 60000] if self.deny else [1, 0]
        return await super().eval(script, count, *args)


@pytest.fixture
def setup():
    return Providers(), RedisDouble()


def client(setup, **options):
    providers, redis = setup
    return TestClient(create_app(
        configuration(**options), lambda _: redis,
        http_transport=httpx.MockTransport(providers),
    ))


def test_dashboard_and_standalone_cache(setup):
    providers, redis = setup
    with client(setup) as api:
        response = api.get("/api/v1/dashboard")
        assert response.status_code == 200
        data = response.json()
        assert data["request_id"] == response.headers["x-request-id"]
        for name in ("weather", "location", "currency", "research", "github"):
            assert data[name]["status"] == "fresh", data[name]
            assert data[name]["meta"]["attribution"]
        assert not providers.calls[Op.CROSSREF]
        assert data["weather"]["meta"]["source_time"] == data["weather"]["data"]["source_timestamp"]
        assert data["currency"]["meta"]["source_time"] is None
        hit = api.get("/api/v1/currency").json()
        assert hit["meta"]["cache_status"] == "hit"
        assert hit["meta"]["fetched_at"] == data["currency"]["meta"]["fetched_at"]
        assert providers.calls[Op.CURRENCY] == 1
        history = api.get("/api/v1/currency/history?from=2025-01-01&to=2025-01-10")
        assert len(history.json()["data"]) == 3
        assert providers.calls[Op.CURRENCY_CATALOG] == 1


@pytest.mark.parametrize("route", ["currency", "dashboard", "currency/history?from=2025-01-01&to=2025-01-10"])
def test_unsupported(setup, route):
    with client(setup) as api:
        result = api.get("/api/v1/" + route + ("&" if "?" in route else "?") + "base=ZZZ")
        assert result.status_code == 422
        assert result.json()["error"]["code"] == "VALIDATION_ERROR"
        assert not setup[0].calls[Op.CURRENCY]
        assert not setup[0].calls[Op.CURRENCY_HISTORY]


@pytest.mark.parametrize("ambiguous", [True, False])
def test_unresolved(setup, ambiguous):
    providers, _ = setup
    providers.data[Op.LOCATION] = fixture("nominatim/search_success.json") if ambiguous else []
    with client(setup) as api:
        data = api.get("/api/v1/dashboard").json()
        assert data["location"]["status"] == ("selection_required" if ambiguous else "empty")
        assert data["weather"]["status"] == "unavailable"
        assert not providers.calls[Op.WEATHER]
        assert data["github"]["status"] == "fresh"


def test_fallback_and_partial(setup):
    providers, _ = setup
    providers.fail = {Op.OPENALEX: 503, Op.WEATHER: 400}
    with client(setup) as api:
        response = api.get("/api/v1/dashboard?lat=0&lon=0")
        assert response.status_code == 200
        assert "private" not in response.text
        assert not providers.calls[Op.LOCATION]
        data = response.json()
        assert data["weather"]["status"] == "unavailable"
        assert data["research"]["meta"]["sources"] == ["crossref"]
        assert data["research"]["data"][0]["citations"] == [{"provider": "crossref", "count": 12}]


@pytest.mark.parametrize("failure,expected", [(503, "stale"), (400, "unavailable"), (200, "unavailable")])
def test_stale_eligibility(setup, failure, expected):
    providers, redis = setup
    fetched = utc_now() - timedelta(seconds=policy_for(Op.LOCATION).fresh_seconds + 1)
    asyncio.run(RedisCache(redis).put(Op.LOCATION, query(), payload(), fetched_at=fetched))
    if failure == 200:
        providers.data[Op.LOCATION] = [{"private": "malformed"}]
    else:
        providers.fail[Op.LOCATION] = failure
    with client(setup) as api:
        response = api.get("/api/v1/location/search?q=Vadodara")
        assert "private" not in response.text
        data = response.json()
        assert data["status"] == expected
        if expected == "stale":
            assert data["meta"]["degradation_reason"] == "PROVIDER_UNAVAILABLE"
            assert data["meta"]["age_seconds"] >= 86400
        else:
            assert response.status_code == 503


@pytest.mark.parametrize("reads", [True, False])
def test_redis_failure(setup, reads):
    providers, redis = setup
    redis.fail_reads = reads
    redis.deny = True
    with client(setup) as api:
        assert api.get("/api/v1/dashboard?lat=1&lon=2").status_code == 503
        assert api.get("/health/live").status_code == 200
        assert not providers.calls


def test_client_limit(setup):
    with client(setup, client_requests_per_minute=1) as api:
        assert api.get("/api/v1/currency").status_code == 200
        response = api.get("/api/v1/dashboard")
        assert response.status_code == 429
        assert 0 < int(response.headers["Retry-After"]) <= 60
        assert api.get("/health/live").status_code == 200


def test_deadlines(setup):
    providers, _ = setup
    providers.slow.add(Op.WEATHER)
    with client(setup, dashboard_deadline_seconds=0.2, request_deadline_seconds=0.3) as api:
        response = api.get("/api/v1/dashboard")
        assert response.status_code == 200
        assert response.json()["weather"]["status"] == "unavailable"
        assert response.json()["currency"]["status"] == "fresh"
        assert providers.cancelled == {Op.WEATHER}
        assert api.get("/api/v1/weather?lat=2&lon=1").status_code == 503


@pytest.mark.asyncio
async def test_caller_cancellation(setup):
    providers, redis = setup
    providers.slow.update([Op.GITHUB, Op.LOCATION])
    async with httpx.AsyncClient(transport=httpx.MockTransport(providers)) as http:
        service = DataService(configuration(), redis, http)
        task = asyncio.create_task(service.dashboard(DashboardQuery(), None))
        async with asyncio.timeout(1):
            while not all(providers.calls[op] for op in providers.slow):
                await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert providers.cancelled == providers.slow


def test_empty_primary_and_failed_fallback_preserve_empty(setup):
    providers, _ = setup
    providers.data[Op.OPENALEX] = {"results": []}
    providers.fail[Op.CROSSREF] = 503
    with client(setup) as api:
        response = api.get("/api/v1/research?q=unknown")
        assert response.status_code == 200
        assert response.json()["status"] == "empty"
        assert response.json()["meta"]["sources"] == ["openalex"]
        assert providers.calls[Op.CROSSREF] == 1


@pytest.mark.asyncio
async def test_coalesced_service_reads(setup):
    providers, redis = setup

    async def delayed(request):
        await asyncio.sleep(0.02)
        return await providers(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(delayed)) as http:
        service = DataService(configuration(), redis, http)
        results = await asyncio.gather(*(
            service.standalone(Op.LOCATION, query()) for _ in range(6)
        ))
        assert providers.calls[Op.LOCATION] == 1
        assert len({result.meta.fetched_at for result in results}) == 1
        assert sum(result.meta.cache_status == "hit" for result in results) == 5
