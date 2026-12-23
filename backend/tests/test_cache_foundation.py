import json
from datetime import date, datetime, timedelta, timezone

import pytest

from pydantic import ValidationError
from redis.exceptions import ConnectionError

from app.cache.keys import build_cache_key
from app.cache.policy import CachePolicy, policy_for
from app.cache.store import (
    MAX_CACHE_ENTRY_BYTES,
    CacheUnavailable,
    RedisCache,
)

from app.integrations.endpoints import Operation

from app.schemas.payloads import (
    CurrencyRate,
    LocationCandidate,
)

from app.schemas.requests import (
    CurrencyHistoryQuery,
    CurrencyQuery,
    GitHubQuery,
    LocationQuery,
    ResearchQuery,
    WeatherQuery,
)


NOW = datetime(
    2026, 12, 22, 12, 0, 0,
    tzinfo=timezone.utc,
)


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}
        self.failure = False
        self.set_calls = 0

    async def get(self, key):
        if self.failure:
            raise ConnectionError(
                "private redis connection details"
            )

        return self.values.get(key)

    async def set(self, key, value, *, px):
        if self.failure:
            raise ConnectionError(
                "private redis connection details"
            )

        self.values[key] = value
        self.ttls[key] = px
        self.set_calls += 1

        return True


class Clock:
    def __init__(self, value=NOW):
        self.value = value

    def __call__(self):
        return self.value


def location_query():
    return LocationQuery(
        q="Vadodara",
        country_code="IN",
    )


def location_data():
    return [
        LocationCandidate(
            identifier="synthetic:1",
            display_name="Synthetic Vadodara",
            country="India",
            latitude=22.3072,
            longitude=73.1812,
            attribution="Synthetic fixture",
        )
    ]


@pytest.mark.parametrize(
    "operation,fresh,maximum",
    [
        (Operation.LOCATION, 86400, 604800),
        (Operation.WEATHER, 900, 7200),
        (Operation.CURRENCY, 14400, 86400),
        (Operation.CURRENCY_HISTORY, 14400, 86400),
        (Operation.CURRENCY_CATALOG, 14400, 86400),
        (Operation.OPENALEX, 43200, 172800),
        (Operation.CROSSREF, 43200, 172800),
        (Operation.GITHUB, 2700, 14400),
    ],
)
def test_provider_policy(operation, fresh, maximum):
    policy = policy_for(operation)

    assert policy.fresh_seconds == fresh
    assert policy.max_age_seconds == maximum


@pytest.mark.parametrize(
    "fresh,maximum",
    [
        (0, 100),
        (-1, 100),
        (100, 99),
    ],
)
def test_invalid_cache_policy(fresh, maximum):
    with pytest.raises(ValueError):
        CachePolicy(fresh, maximum)


def test_location_key_normalization():
    first = LocationQuery(
        q="  Vadodara  ",
        country_code="in",
    )

    second = LocationQuery(
        q="Vadodara",
        country_code="IN",
    )

    key = build_cache_key(
        Operation.LOCATION,
        first,
    )

    assert key == build_cache_key(
        Operation.LOCATION,
        second,
    )

    assert "Vadodara" not in key

    assert key.startswith(
        "insightgrid:v1:cache:nominatim:location:"
    )

    assert len(key.rsplit(":", 1)[1]) == 64


def test_currency_quote_order_normalization():
    first = CurrencyQuery(
        base="inr",
        quotes=["usd", "EUR", "USD"],
    )

    second = CurrencyQuery(
        base="INR",
        quotes=["EUR", "USD"],
    )

    assert build_cache_key(
        Operation.CURRENCY,
        first,
    ) == build_cache_key(
        Operation.CURRENCY,
        second,
    )


def test_weather_negative_zero_normalization():
    assert build_cache_key(
        Operation.WEATHER,
        WeatherQuery(lat=-0.0, lon=1),
    ) == build_cache_key(
        Operation.WEATHER,
        WeatherQuery(lat=0.0, lon=1),
    )


def test_all_eight_operations_have_distinct_keys():
    queries = {
        Operation.LOCATION: location_query(),
        Operation.WEATHER: WeatherQuery(
            lat=22.3,
            lon=73.1,
        ),
        Operation.CURRENCY: CurrencyQuery(),
        Operation.CURRENCY_HISTORY: CurrencyHistoryQuery(
            from_date=date(2026, 12, 1),
            to_date=date(2026, 12, 2),
        ),
        Operation.CURRENCY_CATALOG: None,
        Operation.OPENALEX: ResearchQuery(q="robotics"),
        Operation.CROSSREF: ResearchQuery(q="robotics"),
        Operation.GITHUB: GitHubQuery(),
    }

    keys = {
        build_cache_key(operation, query)
        for operation, query in queries.items()
    }

    assert len(keys) == 8


def test_key_distinguishes_request_parameters():
    assert build_cache_key(
        Operation.LOCATION,
        LocationQuery(q="Vadodara", limit=1),
    ) != build_cache_key(
        Operation.LOCATION,
        LocationQuery(q="Vadodara", limit=5),
    )


@pytest.mark.parametrize(
    "operation,query",
    [
        (Operation.LOCATION, None),
        (Operation.WEATHER, LocationQuery(q="Vadodara")),
        (Operation.CURRENCY_CATALOG, CurrencyQuery()),
        ("location", LocationQuery(q="Vadodara")),
    ],
)
def test_invalid_key_inputs_rejected(operation, query):
    with pytest.raises(ValueError):
        build_cache_key(operation, query)


@pytest.mark.asyncio
async def test_missing_entry():
    cache = RedisCache(
        FakeRedis(),
        clock=Clock(),
    )

    assert await cache.get(
        Operation.LOCATION,
        location_query(),
    ) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age,expected",
    [
        (0, "fresh"),
        (86399, "fresh"),
        (86400, "stale"),
        (604799, "stale"),
        (604800, None),
        (604801, None),
    ],
)
async def test_fresh_and_stale_boundaries(age, expected):
    redis = FakeRedis()
    clock = Clock()
    cache = RedisCache(redis, clock=clock)

    query = location_query()
    data = location_data()

    await cache.put(
        Operation.LOCATION,
        query,
        data,
        fetched_at=NOW,
    )

    key = build_cache_key(
        Operation.LOCATION,
        query,
    )

    assert redis.ttls[key] == 604800000

    clock.value = NOW + timedelta(seconds=age)

    result = await cache.get(
        Operation.LOCATION,
        query,
    )

    if expected is None:
        assert result is None

    else:
        assert result.status == expected
        assert result.age_seconds == age
        assert result.fetched_at == NOW
        assert result.data == data


@pytest.mark.asyncio
async def test_remaining_retention_from_original_fetch():
    redis = FakeRedis()

    clock = Clock(
        NOW + timedelta(seconds=3600)
    )

    cache = RedisCache(redis, clock=clock)

    query = location_query()

    await cache.put(
        Operation.LOCATION,
        query,
        location_data(),
        fetched_at=NOW,
    )

    key = build_cache_key(
        Operation.LOCATION,
        query,
    )

    assert redis.ttls[key] == (
        (604800 - 3600) * 1000
    )


@pytest.mark.asyncio
async def test_empty_valid_result_can_be_cached():
    redis = FakeRedis()
    cache = RedisCache(redis, clock=Clock())

    query = ResearchQuery(q="synthetic")

    await cache.put(
        Operation.OPENALEX,
        query,
        [],
        fetched_at=NOW,
    )

    result = await cache.get(
        Operation.OPENALEX,
        query,
    )

    assert result is not None
    assert result.status == "fresh"
    assert result.data == []


@pytest.mark.asyncio
async def test_currency_date_preserved():
    cache = RedisCache(
        FakeRedis(),
        clock=Clock(),
    )

    query = CurrencyQuery(
        base="INR",
        quotes=["USD"],
    )

    data = [
        CurrencyRate(
            base="INR",
            quote="USD",
            rate=0.012,
            effective_date=date(2026, 12, 21),
        )
    ]

    await cache.put(
        Operation.CURRENCY,
        query,
        data,
        fetched_at=NOW,
    )

    result = await cache.get(
        Operation.CURRENCY,
        query,
    )

    assert result.data == data

    assert result.data[0].effective_date == (
        date(2026, 12, 21)
    )


@pytest.mark.asyncio
async def test_currency_catalog_roundtrip():
    cache = RedisCache(
        FakeRedis(),
        clock=Clock(),
    )

    supported = frozenset({
        "INR",
        "USD",
        "EUR",
    })

    await cache.put(
        Operation.CURRENCY_CATALOG,
        None,
        supported,
        fetched_at=NOW,
    )

    result = await cache.get(
        Operation.CURRENCY_CATALOG,
        None,
    )

    assert result.data == supported


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "damage",
    [
        "invalid_json",
        "wrong_schema",
        "wrong_key",
        "wrong_payload",
        "future_timestamp",
        "oversized",
    ],
)
async def test_corrupt_entries_treated_as_miss(damage):
    redis = FakeRedis()
    cache = RedisCache(redis, clock=Clock())

    query = location_query()

    await cache.put(
        Operation.LOCATION,
        query,
        location_data(),
        fetched_at=NOW,
    )

    key = build_cache_key(
        Operation.LOCATION,
        query,
    )

    value = json.loads(redis.values[key])

    if damage == "invalid_json":
        raw = b"{broken"

    elif damage == "oversized":
        raw = b"x" * (
            MAX_CACHE_ENTRY_BYTES + 1
        )

    else:
        if damage == "wrong_schema":
            value["schema_version"] = 99

        elif damage == "wrong_key":
            value["cache_key"] = "invalid"

        elif damage == "wrong_payload":
            value["data"] = [{"invalid": True}]

        elif damage == "future_timestamp":
            value["fetched_at"] = (
                NOW + timedelta(seconds=1)
            ).isoformat()

        raw = json.dumps(value).encode("utf-8")

    redis.values[key] = raw

    assert await cache.get(
        Operation.LOCATION,
        query,
    ) is None

    # Corrupt reads must not overwrite the cache.
    assert redis.set_calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["read", "write"])
async def test_redis_failure_sanitized(operation):
    redis = FakeRedis()
    redis.failure = True

    cache = RedisCache(redis, clock=Clock())
    query = location_query()

    with pytest.raises(CacheUnavailable) as caught:

        if operation == "read":
            await cache.get(
                Operation.LOCATION,
                query,
            )

        else:
            await cache.put(
                Operation.LOCATION,
                query,
                location_data(),
                fetched_at=NOW,
            )

    assert str(caught.value) == "CACHE_UNAVAILABLE"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "offset",
    [
        1,
        -604800,
        -604801,
    ],
)
async def test_invalid_retrieval_age_rejected(offset):
    redis = FakeRedis()
    cache = RedisCache(redis, clock=Clock())

    with pytest.raises(ValueError):
        await cache.put(
            Operation.LOCATION,
            location_query(),
            location_data(),
            fetched_at=(
                NOW + timedelta(seconds=offset)
            ),
        )

    assert redis.set_calls == 0


@pytest.mark.asyncio
async def test_invalid_payload_never_written():
    redis = FakeRedis()
    cache = RedisCache(redis, clock=Clock())

    with pytest.raises(ValidationError):
        await cache.put(
            Operation.LOCATION,
            location_query(),
            [{"malformed": True}],
            fetched_at=NOW,
        )

    assert redis.set_calls == 0


@pytest.mark.asyncio
async def test_naive_timestamp_rejected():
    redis = FakeRedis()
    cache = RedisCache(redis, clock=Clock())

    with pytest.raises(ValidationError):
        await cache.put(
            Operation.LOCATION,
            location_query(),
            location_data(),
            fetched_at=NOW.replace(tzinfo=None),
        )

    assert redis.set_calls == 0
