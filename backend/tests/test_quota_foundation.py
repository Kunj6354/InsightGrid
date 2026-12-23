import asyncio

import httpx
import pytest

from redis.exceptions import ConnectionError

from app.cache.cooldown import cooldown_key
from app.cache.quota import (
    RESERVE_QUOTA_SCRIPT,
    RedisQuotaGate,
)
from app.cache.quota_policy import (
    QUOTA_POLICIES,
    QUOTA_WINDOW_MS,
    QuotaPolicy,
    quota_key,
)

from app.integrations.endpoints import (
    ENDPOINTS,
    Operation,
)
from app.integrations.errors import (
    FailureCode,
    ProviderFailure,
)
from app.integrations.transport import ProviderTransport


class ScriptRedis:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def eval(self, script, numkeys, *args):
        self.calls.append(
            (script, numkeys, args)
        )

        reply = self.replies.pop(0)

        if isinstance(reply, BaseException):
            raise reply

        return reply


class SlowRedis:
    def __init__(self):
        self.calls = 0

    async def eval(self, *args):
        self.calls += 1
        await asyncio.sleep(2)
        return [1, 0]


def deadline(seconds=1):
    return (
        asyncio.get_running_loop().time()
        + seconds
    )


def test_policy_covers_all_registered_providers():
    assert set(QUOTA_POLICIES) == {
        endpoint.provider
        for endpoint in ENDPOINTS.values()
    }

    assert len(QUOTA_POLICIES) == 6


@pytest.mark.parametrize(
    "provider,spacing,ceiling",
    [
        ("nominatim", 1000, 100),
        ("open-meteo", 1000, 200),
        ("frankfurter", 250, 100),
        ("openalex", 1000, 50),
        ("crossref", 1000, 100),
        ("github", 12000, 50),
    ],
)
def test_provider_policy(provider, spacing, ceiling):
    policy = QUOTA_POLICIES[provider]

    assert policy.min_spacing_ms == spacing
    assert policy.max_attempts_per_day == ceiling

    assert quota_key(provider) == (
        f"insightgrid:v1:quota:{provider}:attempts"
    )


@pytest.mark.parametrize(
    "spacing,ceiling",
    [
        (0, 100),
        (-1, 100),
        (1000, 0),
        (1000, -1),
        (True, 100),
        (1000, True),
        (1000, 10001),
    ],
)
def test_invalid_policies(spacing, ceiling):
    with pytest.raises(ValueError):
        QuotaPolicy(spacing, ceiling)


@pytest.mark.asyncio
async def test_atomic_script_called_with_expected_policy():
    redis = ScriptRedis([[1, 0]])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "nominatim",
        deadline(),
    ) is True

    assert redis.calls == [
        (
            RESERVE_QUOTA_SCRIPT,
            2,
            (
                quota_key("nominatim"),
                cooldown_key("nominatim"),
                1000,
                100,
                QUOTA_WINDOW_MS,
            ),
        )
    ]


@pytest.mark.asyncio
async def test_budget_exhaustion_denies_immediately():
    redis = ScriptRedis([[0, -1]])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "openalex",
        deadline(),
    ) is False

    assert len(redis.calls) == 1


@pytest.mark.asyncio
async def test_short_spacing_wait_can_reserve():
    redis = ScriptRedis([
        [0, 2],
        [1, 0],
    ])

    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "crossref",
        deadline(),
    ) is True

    assert len(redis.calls) == 2


@pytest.mark.asyncio
async def test_long_spacing_wait_denied():
    redis = ScriptRedis([
        [0, 12000],
    ])

    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "github",
        deadline(seconds=8),
    ) is False

    assert len(redis.calls) == 1


@pytest.mark.asyncio
async def test_expired_deadline_never_contacts_redis():
    redis = ScriptRedis([])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "github",
        deadline(seconds=-1),
    ) is False

    assert redis.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        True,
        None,
    ],
)
async def test_invalid_deadlines(value):
    redis = ScriptRedis([])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "openalex",
        value,
    ) is False

    assert redis.calls == []


@pytest.mark.asyncio
async def test_unknown_provider_denied():
    redis = ScriptRedis([])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "unknown-provider",
        deadline(),
    ) is False

    assert redis.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        None,
        [],
        [1],
        [1, 1],
        [2, 0],
        [True, 0],
        ["1", "0"],
    ],
)
async def test_malformed_script_reply_denies(reply):
    redis = ScriptRedis([reply])
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "github",
        deadline(),
    ) is False


@pytest.mark.asyncio
async def test_redis_outage_denies():
    redis = ScriptRedis([
        ConnectionError(
            "private redis connection information"
        ),
    ])

    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "nominatim",
        deadline(),
    ) is False


@pytest.mark.asyncio
async def test_redis_timeout_denies():
    redis = SlowRedis()
    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "nominatim",
        deadline(seconds=0.05),
    ) is False

    assert redis.calls == 1


@pytest.mark.asyncio
async def test_cancellation_is_not_swallowed():
    redis = SlowRedis()
    gate = RedisQuotaGate(redis)

    task = asyncio.create_task(
        gate.reserve(
            "crossref",
            deadline(),
        )
    )

    await asyncio.sleep(0)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_provider_quotas_use_distinct_keys():
    redis = ScriptRedis([
        [1, 0],
        [1, 0],
    ])

    gate = RedisQuotaGate(redis)

    assert await gate.reserve(
        "openalex",
        deadline(),
    ) is True

    assert await gate.reserve(
        "crossref",
        deadline(),
    ) is True

    first_key = redis.calls[0][2][0]
    second_key = redis.calls[1][2][0]

    assert first_key != second_key


@pytest.mark.asyncio
async def test_transport_denial_blocks_outbound_request():
    redis = ScriptRedis([[0, -1]])
    gate = RedisQuotaGate(redis)

    outbound = []

    async def handle(request):
        outbound.append(request)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=gate,
        )

        with pytest.raises(ProviderFailure) as caught:
            await transport.request_json(
                Operation.OPENALEX,
                {"search": "synthetic"},
            )

    assert caught.value.code == (
        FailureCode.QUOTA_UNAVAILABLE
    )

    assert outbound == []


@pytest.mark.asyncio
async def test_transport_retry_requires_another_reservation():
    redis = ScriptRedis([
        [1, 0],
        [1, 0],
    ])

    gate = RedisQuotaGate(redis)
    outbound = []

    async def handle(request):
        outbound.append(request)

        if len(outbound) == 1:
            return httpx.Response(
                503,
                headers={"Retry-After": "0"},
            )

        return httpx.Response(
            200,
            json={"synthetic": True},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=gate,
            max_attempts=2,
        )

        result = await transport.request_json(
            Operation.CROSSREF,
            {"query": "synthetic"},
        )

    assert result == {"synthetic": True}
    assert len(outbound) == 2
    assert len(redis.calls) == 2


@pytest.mark.asyncio
async def test_retry_denial_prevents_second_outbound_attempt():
    redis = ScriptRedis([
        [1, 0],
        [0, -1],
    ])

    gate = RedisQuotaGate(redis)
    outbound = []

    async def handle(request):
        outbound.append(request)

        return httpx.Response(
            503,
            headers={"Retry-After": "0"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle),
        trust_env=False,
    ) as client:

        transport = ProviderTransport(
            client,
            quota=gate,
            max_attempts=2,
        )

        with pytest.raises(ProviderFailure) as caught:
            await transport.request_json(
                Operation.CROSSREF,
                {"query": "synthetic"},
            )

    assert caught.value.code == (
        FailureCode.QUOTA_UNAVAILABLE
    )

    assert len(outbound) == 1
    assert len(redis.calls) == 2
