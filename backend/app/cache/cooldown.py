import math

from app.cache.quota_policy import QUOTA_POLICIES


DEFAULT_COOLDOWN_SECONDS = 60
MIN_COOLDOWN_SECONDS = 1
MAX_TIMED_COOLDOWN_SECONDS = 365 * 86400

COOLDOWN_WRITE_TIMEOUT_SECONDS = 1.0


def cooldown_key(provider: str) -> str:
    if (
        type(provider) is not str
        or provider not in QUOTA_POLICIES
    ):
        raise ValueError("Unsupported cooldown provider")

    return f"insightgrid:v1:quota:{provider}:cooldown"


def cooldown_duration_ms(retry_after) -> int:
    if (
        type(retry_after) not in (int, float)
        or not math.isfinite(retry_after)
        or retry_after < 0
    ):
        retry_after = DEFAULT_COOLDOWN_SECONDS

    if retry_after > MAX_TIMED_COOLDOWN_SECONDS:
        # Zero represents a persistent protective block.
        # Never shorten an unusually long provider restriction.
        return 0

    seconds = max(
        MIN_COOLDOWN_SECONDS,
        retry_after,
    )

    return math.ceil(seconds * 1000)


EXTEND_COOLDOWN_SCRIPT = """
local duration = tonumber(ARGV[1])

if not duration or duration < 0 then
    return 0
end

local current_ttl = redis.call(
    'PTTL',
    KEYS[1]
)

-- A persistent block must never be shortened.
if current_ttl == -1 then
    return 1
end

-- Zero duration represents a persistent protective block.
if duration == 0 then
    redis.call('SET', KEYS[1], '1')
    return 1
end

-- Only extend the existing restriction.
if current_ttl < duration then
    redis.call(
        'SET',
        KEYS[1],
        '1',
        'PX',
        duration
    )
end

return 1
"""
