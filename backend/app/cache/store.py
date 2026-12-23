import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Generic, Literal, TypeVar

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
)

from redis.exceptions import RedisError

from app.cache.keys import (
    CACHE_SCHEMA_VERSION,
    build_cache_key,
)
from app.cache.policy import policy_for
from app.cache.leases import (
    CacheLease,
    LeaseLost,
    PUBLISH_WITH_LEASE_SCRIPT,
    lock_key_for,
)
from app.integrations.endpoints import Operation

from app.schemas.payloads import (
    CurrencyRate,
    GitHubData,
    LocationCandidate,
    ResearchItem,
    WeatherData,
)

from app.schemas.requests import CurrencyCode


MAX_CACHE_ENTRY_BYTES = 2 * 1024 * 1024

T = TypeVar("T")


class CacheUnavailable(Exception):
    def __init__(self):
        super().__init__("CACHE_UNAVAILABLE")


class StoredEntry(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    cache_key: str
    fetched_at: AwareDatetime
    data: T

    @field_validator("fetched_at")
    @classmethod
    def validate_utc(cls, value):
        if value.utcoffset() != timedelta(0):
            raise ValueError("UTC timestamp required")

        return value


_ENTRY_TYPES = MappingProxyType({
    Operation.LOCATION: StoredEntry[list[LocationCandidate]],
    Operation.WEATHER: StoredEntry[WeatherData],
    Operation.CURRENCY: StoredEntry[list[CurrencyRate]],
    Operation.CURRENCY_HISTORY: StoredEntry[list[CurrencyRate]],
    Operation.CURRENCY_CATALOG: StoredEntry[frozenset[CurrencyCode]],
    Operation.OPENALEX: StoredEntry[list[ResearchItem]],
    Operation.CROSSREF: StoredEntry[list[ResearchItem]],
    Operation.GITHUB: StoredEntry[GitHubData],
})


@dataclass(frozen=True, slots=True)
class CacheHit(Generic[T]):
    data: T
    fetched_at: datetime
    age_seconds: float
    status: Literal["fresh", "stale"]


def utc_now():
    return datetime.now(timezone.utc)


class RedisCache:
    def __init__(
        self,
        redis_client,
        *,
        clock=utc_now,
    ):
        self._redis = redis_client
        self._clock = clock

    def _now(self) -> datetime:
        value = self._clock()

        if (
            not isinstance(value, datetime)
            or value.utcoffset() != timedelta(0)
        ):
            raise ValueError("Cache clock must return UTC")

        return value

    async def get(
        self,
        operation: Operation,
        query=None,
    ) -> CacheHit | None:
        key = build_cache_key(operation, query)
        policy = policy_for(operation)

        try:
            raw = await self._redis.get(key)

        except (RedisError, OSError, TimeoutError):
            raise CacheUnavailable() from None

        if raw is None:
            return None

        if not isinstance(raw, (str, bytes)):
            return None

        try:
            encoded = (
                raw.encode("utf-8")
                if isinstance(raw, str)
                else raw
            )

            if len(encoded) > MAX_CACHE_ENTRY_BYTES:
                return None

            entry = _ENTRY_TYPES[operation].model_validate_json(
                encoded,
                strict=True,
            )

        except (
            ValidationError,
            ValueError,
            UnicodeError,
            RecursionError,
        ):
            return None

        if entry.cache_key != key:
            return None

        now = self._now()

        age = (
            now - entry.fetched_at
        ).total_seconds()

        if age < 0 or age >= policy.max_age_seconds:
            return None

        status = (
            "fresh"
            if age < policy.fresh_seconds
            else "stale"
        )

        return CacheHit(
            data=entry.data,
            fetched_at=entry.fetched_at,
            age_seconds=age,
            status=status,
        )

    async def put(
        self,
        operation: Operation,
        query,
        data,
        *,
        fetched_at: datetime,
        lease: CacheLease | None = None,
    ) -> None:
        key = build_cache_key(operation, query)
        policy = policy_for(operation)

        if lease is not None:
            if (
                not isinstance(lease, CacheLease)
                or lease.cache_key != key
                or lease.lock_key != lock_key_for(key)
            ):
                raise ValueError("Cache lease does not match request")

        schema = _ENTRY_TYPES[operation]

        entry = schema.model_validate(
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "cache_key": key,
                "fetched_at": fetched_at,
                "data": data,
            },
            strict=True,
        )

        now = self._now()

        age = (
            now - entry.fetched_at
        ).total_seconds()

        if age < 0:
            raise ValueError(
                "Future retrieval timestamp"
            )

        if age >= policy.max_age_seconds:
            raise ValueError(
                "Cache entry already expired"
            )

        encoded = entry.model_dump_json().encode("utf-8")

        if len(encoded) > MAX_CACHE_ENTRY_BYTES:
            raise ValueError(
                "Cache entry exceeds size limit"
            )

        # Revalidate the serialized payload before storage.
        schema.model_validate_json(
            encoded,
            strict=True,
        )

        # Retention is measured from the original fetch.
        # Rewriting an existing fetched_at cannot extend it.
        remaining = (
            policy.max_age_seconds - age
        )

        ttl_ms = math.floor(remaining * 1000)

        if ttl_ms <= 0:
            raise ValueError(
                "Cache lifetime exhausted"
            )

        try:
            if lease is None:
                stored = await self._redis.set(
                    key,
                    encoded,
                    px=ttl_ms,
                )

                if stored is not True:
                    raise CacheUnavailable()

            else:
                stored = await self._redis.eval(
                    PUBLISH_WITH_LEASE_SCRIPT,
                    2,
                    lease.lock_key,
                    key,
                    lease.token,
                    encoded,
                    ttl_ms,
                )

                if type(stored) is not int:
                    raise CacheUnavailable()

                if stored == 0:
                    raise LeaseLost()

                if stored != 1:
                    raise CacheUnavailable()

        except (RedisError, OSError, TimeoutError):
            raise CacheUnavailable() from None
