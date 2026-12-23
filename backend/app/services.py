import asyncio
from functools import partial

from app.cache.coalescing import CoalescingTimeout, RequestCoalescer
from app.cache.leases import LeaseLost
from app.cache.quota import RedisQuotaGate
from app.cache.store import CacheUnavailable, utc_now
from app.integrations import crossref, frankfurter, github, nominatim, open_meteo, openalex
from app.integrations.endpoints import ENDPOINTS, Operation as Op
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.research_common import merge_research_items
from app.integrations.transport import ProviderTransport
from app.schemas.requests import (
    CurrencyQuery, GitHubQuery, LocationQuery, ResearchQuery, WeatherQuery,
)
from app.schemas.responses import (
    CurrencyResponse, DashboardResponse, ErrorInfo, GitHubResponse,
    LocationResponse, ResearchResponse, ResponseMeta, WeatherResponse,
)


MODULES = {
    "location": Op.LOCATION, "weather": Op.WEATHER, "currency": Op.CURRENCY,
    "research": Op.OPENALEX, "github": Op.GITHUB,
}
RESPONSES = {
    Op.LOCATION: (LocationResponse, nominatim),
    Op.WEATHER: (WeatherResponse, open_meteo),
    Op.CURRENCY: (CurrencyResponse, frankfurter),
    Op.CURRENCY_HISTORY: (CurrencyResponse, frankfurter),
    Op.OPENALEX: (ResearchResponse, openalex),
    Op.CROSSREF: (ResearchResponse, crossref),
    Op.GITHUB: (GitHubResponse, github),
}
TEMPORARY = {
    FailureCode.UNAVAILABLE, FailureCode.TIMEOUT,
    FailureCode.RATE_LIMITED, FailureCode.QUOTA_UNAVAILABLE,
}


def unavailable(op, code):
    model, _ = RESPONSES[op]
    sources = [ENDPOINTS[op].provider]
    if op == Op.OPENALEX:
        sources.append("crossref")
    return model(
        status="unavailable",
        meta=ResponseMeta(sources=sources),
        error=ErrorInfo(code=code, message="Data is unavailable."),
    )


def disabled_dashboard(identifier):
    return DashboardResponse(
        request_id=identifier, generated_at=utc_now(),
        **{name: unavailable(op, "DATA_SERVICE_NOT_READY")
           for name, op in MODULES.items()},
    )


def envelope(op, entry, cache_status, reason=None):
    model, adapter = RESPONSES[op]
    data = entry.data
    status = entry.status
    source_time = None
    attribution = [adapter.ATTRIBUTION]
    if op == Op.LOCATION:
        attribution.append("https://www.openstreetmap.org/copyright")
        if len(data) > 1:
            status = "selection_required"
    elif op == Op.WEATHER:
        source_time = data.source_timestamp
    elif op in (Op.CURRENCY, Op.CURRENCY_HISTORY):
        dates = {row.effective_date for row in data}
        if len(dates) == 1:
            source_time = dates.pop()
    if not data or (op == Op.GITHUB and not data.repositories):
        status = "empty"
    return model(
        status=status, data=data,
        meta=ResponseMeta(
            sources=[ENDPOINTS[op].provider], attribution=attribution,
            fetched_at=entry.fetched_at, source_time=source_time,
            cache_status=cache_status, degradation_reason=reason,
            age_seconds=entry.age_seconds if cache_status == "stale" else None,
        ),
    )


class DataService:
    def __init__(self, settings, redis, client):
        self.settings = settings
        self.loads = RequestCoalescer(redis)
        transport = ProviderTransport(
            client, RedisQuotaGate(redis),
            concurrency=settings.max_outbound_concurrency,
            max_attempts=settings.max_provider_attempts,
            request_deadline_seconds=settings.request_deadline_seconds,
        )
        self.rates = frankfurter.FrankfurterAdapter(transport)
        self.fetch = {
            Op.LOCATION: nominatim.NominatimAdapter(
                transport, settings.nominatim_contact
            ).search,
            Op.WEATHER: open_meteo.OpenMeteoAdapter(transport).weather,
            Op.GITHUB: github.GitHubAdapter(transport, settings.github_token).trending,
            Op.OPENALEX: openalex.OpenAlexAdapter(
                transport, settings.openalex_api_key
            ).search,
            Op.CROSSREF: crossref.CrossrefAdapter(
                transport, settings.crossref_mailto
            ).search,
            Op.CURRENCY: self.rates.latest,
            Op.CURRENCY_HISTORY: self.rates.history,
        }

    async def _read(self, op, query, deadline):
        async def load(limit):
            if op == Op.CURRENCY_CATALOG:
                return await self.rates.supported_currencies(deadline=limit)
            fetch = partial(self.fetch[op], query)
            if op in (Op.CURRENCY, Op.CURRENCY_HISTORY):
                catalog, _, _ = await self._read(Op.CURRENCY_CATALOG, None, limit)
                fetch = partial(fetch, catalog.data)
            data = await fetch(deadline=limit)
            if op in (Op.OPENALEX, Op.CROSSREF):
                data = merge_research_items(data, [], query.limit)
            return data

        # Leave time for a validated reread after a slow refresh.
        remaining = deadline - asyncio.get_running_loop().time()
        limit = deadline - min(0.05, max(0, remaining * 0.1))
        try:
            result = await self.loads.get_or_load(op, query, load, deadline=limit)
            return result.entry, result.cache_status, None
        except ProviderFailure as exc:
            if exc.code not in TEMPORARY:
                raise
            reason = exc.code.value
        except CoalescingTimeout:
            reason = FailureCode.TIMEOUT.value

        cached = await self.loads.cache.get(op, query)
        if cached is None:
            raise ProviderFailure(FailureCode(reason))
        if cached.status == "fresh":
            return cached, "hit", None
        return cached, "stale", reason

    async def module(self, op, query, deadline):
        try:
            async with asyncio.timeout_at(deadline):
                if op == Op.OPENALEX:
                    # Reserve part of the shared budget for fallback.
                    now = asyncio.get_running_loop().time()
                    try:
                        primary = await self._read(op, query, now + (deadline - now) * 0.7)
                    except ProviderFailure:
                        primary = None
                    if primary and primary[0].data:
                        return envelope(op, *primary)
                    try:
                        fallback = await self._read(Op.CROSSREF, query, deadline)
                    except (ProviderFailure, CacheUnavailable, LeaseLost):
                        if primary:
                            return envelope(op, *primary)
                        raise
                    return envelope(Op.CROSSREF, *fallback)
                return envelope(op, *await self._read(op, query, deadline))
        except ProviderFailure as exc:
            return unavailable(op, exc.code.value)
        except (CacheUnavailable, LeaseLost):
            return unavailable(op, "CACHE_UNAVAILABLE")
        except TimeoutError:
            return unavailable(op, "DEADLINE_EXCEEDED")

    async def standalone(self, op, query):
        deadline = asyncio.get_running_loop().time() + self.settings.request_deadline_seconds
        return await self.module(op, query, deadline)

    async def dashboard(self, query, identifier):
        deadline = asyncio.get_running_loop().time() + self.settings.dashboard_deadline_seconds
        results = {}

        async def run(name, params):
            results[name] = await self.module(MODULES[name], params, deadline)

        async def local_weather():
            if query.city is None:
                # Coordinates require no search and carry no provider provenance.
                results["location"] = LocationResponse(
                    status="empty", data=[], meta=ResponseMeta(sources=[])
                )
                coords = WeatherQuery(lat=query.lat, lon=query.lon)
            else:
                await run("location", LocationQuery(q=query.city))
                location = results["location"]
                if not location.data or len(location.data) != 1:
                    results["weather"] = unavailable(Op.WEATHER, "LOCATION_UNRESOLVED")
                    return
                place = location.data[0]
                coords = WeatherQuery(lat=place.latitude, lon=place.longitude)
            await run("weather", coords)

        tasks = [
            asyncio.create_task(local_weather()),
            asyncio.create_task(run("currency", CurrencyQuery(
                base=query.base, quotes=query.quotes,
            ))),
            asyncio.create_task(run("research", ResearchQuery(q=query.topic))),
            asyncio.create_task(run("github", GitHubQuery())),
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return DashboardResponse(
            request_id=identifier, generated_at=utc_now(), **results
        )
