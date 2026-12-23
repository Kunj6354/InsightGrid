import asyncio
import math

from redis.exceptions import RedisError

from app.cache.cooldown import (
    COOLDOWN_WRITE_TIMEOUT_SECONDS,
    EXTEND_COOLDOWN_SCRIPT,
    cooldown_duration_ms,
    cooldown_key,
)
from app.cache.quota_policy import (
    QUOTA_POLICIES,
    QUOTA_WINDOW_MS,
    quota_key,
)


MAX_RESERVATION_WAIT_SECONDS = 1.25


# Reply contract:
# {1, 0}   = reservation granted
# {0, -1}  = denied, rolling budget exhausted
# {0, n}   = denied temporarily; retry after n milliseconds
#
# Redis server time is authoritative across application clients.
# All checks and reservation writes execute atomically.

RESERVE_QUOTA_SCRIPT = """
local spacing = tonumber(ARGV[1])
local ceiling = tonumber(ARGV[2])
local window = tonumber(ARGV[3])

if not spacing or not ceiling or not window then
    return {0, -1}
end

if spacing < 1 or ceiling < 1 or window < spacing then
    return {0, -1}
end

local t = redis.call('TIME')

local now = (
    tonumber(t[1]) * 1000
    + math.floor(tonumber(t[2]) / 1000)
)

local cooldown_ttl = redis.call(
    'PTTL',
    KEYS[2]
)

-- Any active cooldown, including a persistent block,
-- denies reservation before quota accounting.
if cooldown_ttl >= -1 then
    return {0, -1}
end

local cutoff = now - window

redis.call(
    'ZREMRANGEBYSCORE',
    KEYS[1],
    '-inf',
    cutoff
)

local count = redis.call('ZCARD', KEYS[1])

if count >= ceiling then
    return {0, -1}
end

local last = redis.call(
    'ZREVRANGE',
    KEYS[1],
    0,
    0,
    'WITHSCORES'
)

if #last > 0 then
    local last_time = tonumber(last[2])
    local wait = last_time + spacing - now

    if wait > 0 then
        return {0, math.ceil(wait)}
    end
end

local member = string.format('%.0f', now)

local added = redis.call(
    'ZADD',
    KEYS[1],
    'NX',
    now,
    member
)

if added ~= 1 then
    return {0, -1}
end

redis.call(
    'PEXPIRE',
    KEYS[1],
    window
)

return {1, 0}
"""


class RedisQuotaGate:
    """Atomic, fail-closed outbound attempt reservation."""

    def __init__(self, redis_client):
        self._redis = redis_client
        self._blocked_until = {}

    async def reserve(
        self,
        provider: str,
        deadline: float,
    ) -> bool:
        if (
            type(provider) is not str
            or provider not in QUOTA_POLICIES
        ):
            return False

        if (
            type(deadline) not in (int, float)
            or not math.isfinite(deadline)
        ):
            return False

        loop = asyncio.get_running_loop()

        if deadline <= loop.time():
            return False

        if self._blocked_until.get(provider, 0) > loop.time():
            return False

        limit = min(
            deadline,
            loop.time() + MAX_RESERVATION_WAIT_SECONDS,
        )

        policy = QUOTA_POLICIES[provider]
        key = quota_key(provider)

        try:
            async with asyncio.timeout_at(limit):
                while loop.time() < limit:

                    result = await self._redis.eval(
                        RESERVE_QUOTA_SCRIPT,
                        2,
                        key,
                        cooldown_key(provider),
                        policy.min_spacing_ms,
                        policy.max_attempts_per_day,
                        QUOTA_WINDOW_MS,
                    )

                    if (
                        not isinstance(result, (list, tuple))
                        or len(result) != 2
                        or type(result[0]) is not int
                        or type(result[1]) is not int
                    ):
                        return False

                    decision, delay_ms = result

                    if decision == 1 and delay_ms == 0:
                        return loop.time() < limit

                    if decision != 0:
                        return False

                    if delay_ms <= 0:
                        return False

                    delay = delay_ms / 1000

                    if delay >= limit - loop.time():
                        return False

                    await asyncio.sleep(delay)

        except (RedisError, OSError, TimeoutError):
            return False

        return False


    async def record_rate_limit(
        self,
        provider: str,
        retry_after: float | None,
        deadline: float,
    ) -> bool:
        if (
            type(provider) is not str
            or provider not in QUOTA_POLICIES
        ):
            return False

        duration = cooldown_duration_ms(retry_after)

        loop = asyncio.get_running_loop()

        blocked_until = (
            math.inf
            if duration == 0
            else loop.time() + duration / 1000
        )

        # Protect this instance even if Redis persistence fails.
        self._blocked_until[provider] = max(
            self._blocked_until.get(provider, 0),
            blocked_until,
        )

        if (
            type(deadline) not in (int, float)
            or not math.isfinite(deadline)
        ):
            return False

        limit = min(
            deadline,
            loop.time() + COOLDOWN_WRITE_TIMEOUT_SECONDS,
        )

        if limit <= loop.time():
            return False

        try:
            async with asyncio.timeout_at(limit):

                result = await self._redis.eval(
                    EXTEND_COOLDOWN_SCRIPT,
                    1,
                    cooldown_key(provider),
                    duration,
                )

                return type(result) is int and result == 1

        except (RedisError, OSError, TimeoutError):
            return False
