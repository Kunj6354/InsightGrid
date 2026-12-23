import secrets
from dataclasses import dataclass

from redis.exceptions import RedisError

from app.cache.keys import build_cache_key
from app.integrations.endpoints import Operation


LEASE_TTL_MS = 10_000


class LeaseUnavailable(Exception):
    def __init__(self):
        super().__init__("CACHE_LEASE_UNAVAILABLE")


class LeaseLost(Exception):
    def __init__(self):
        super().__init__("CACHE_LEASE_LOST")


@dataclass(frozen=True, slots=True)
class CacheLease:
    cache_key: str
    lock_key: str
    token: str


def lock_key_for(cache_key: str) -> str:
    prefix = "insightgrid:v1:cache:"

    if not cache_key.startswith(prefix):
        raise ValueError("Invalid cache key namespace")

    return (
        "insightgrid:v1:lease:"
        + cache_key[len(prefix):]
    )


RELEASE_LEASE_SCRIPT = """
local owner = redis.call(
    'GET',
    KEYS[1]
)

if owner ~= ARGV[1] then
    return 0
end

return redis.call(
    'DEL',
    KEYS[1]
)
"""


PUBLISH_WITH_LEASE_SCRIPT = """
local owner = redis.call(
    'GET',
    KEYS[1]
)

if owner ~= ARGV[1] then
    return 0
end

redis.call(
    'SET',
    KEYS[2],
    ARGV[2],
    'PX',
    ARGV[3]
)

return 1
"""


class RedisLeaseManager:
    def __init__(self, redis_client):
        self._redis = redis_client

    async def acquire(
        self,
        operation: Operation,
        query=None,
    ) -> CacheLease | None:

        cache_key = build_cache_key(
            operation,
            query,
        )

        lock_key = lock_key_for(cache_key)

        token = secrets.token_hex(16)

        try:
            acquired = await self._redis.set(
                lock_key,
                token,
                nx=True,
                px=LEASE_TTL_MS,
            )

        except (RedisError, OSError, TimeoutError):
            raise LeaseUnavailable() from None

        if acquired is True:
            return CacheLease(
                cache_key=cache_key,
                lock_key=lock_key,
                token=token,
            )

        if acquired is None or acquired is False:
            return None

        raise LeaseUnavailable()

    async def release(
        self,
        lease: CacheLease,
    ) -> bool:

        if (
            not isinstance(lease, CacheLease)
            or lease.lock_key != lock_key_for(
                lease.cache_key
            )
        ):
            raise ValueError("Invalid cache lease")

        try:
            result = await self._redis.eval(
                RELEASE_LEASE_SCRIPT,
                1,
                lease.lock_key,
                lease.token,
            )

        except (RedisError, OSError, TimeoutError):
            raise LeaseUnavailable() from None

        if type(result) is not int or result not in (0, 1):
            raise LeaseUnavailable()

        return result == 1
