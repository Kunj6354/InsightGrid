import asyncio

import httpx
import pytest

from redis.exceptions import ConnectionError

from app.cache.cooldown import (
    EXTEND_COOLDOWN_SCRIPT,
    cooldown_duration_ms,
    cooldown_key,
)

from app.cache.quota import (
    RESERVE_QUOTA_SCRIPT,
    RedisQuotaGate,
)

from app.integrations.endpoints import Operation
from app.integrations.errors import (
    FailureCode,
    ProviderFailure,
)

from app.integrations.transport import ProviderTransport


class ScriptRedis:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def eval(self, script, numkeys, *args):
        self.calls.append(
            (script, numkeys, args)
        )

        result = self.responses.pop(0)

        if isinstance(result, BaseException):
            raise result

        return result


def deadline(seconds=2):
    return (
        asyncio.get_running_loop().time()
        + seconds
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, 60000),
        (0, 1000),
        (0.5, 1000),
        (1.001, 1001),
        (120, 120000),
        (-1, 60000),
        (True, 60000),
        (float("nan"), 60000),
        (float("inf"), 60000),
        (366 * 86400, 0),
    ],
)
def test_cooldown_duration_policy(value, expected):
    assert cooldown_duration_ms(value) == expected


def test_cooldown_keys_are_provider_specific():
    assert cooldown_key("openalex") != (
        cooldown_key("crossref")
    )

    with pytest.raises(ValueError):
        cooldown_key("unknown")


@pytest.mark.asyncio
async def test_rate_limit_feedback_calls_atomic_extension():
    redis = ScriptRedis([1])
    gate = RedisQuotaGate(redis)

    assert await gate.record_rate_limit(
        "github",
        120,
        deadline(),
    ) is True

    assert redis.calls == [
        (
            EXTEND_COOLDOWN_SCRIPT,
            1,
            (
                cooldown_key("github"),
                120000,
            ),
        )
    ]


@pytest.mark.asyncio
async def test_active_cooldown_blocks_next_reservation():
    redis = ScriptRedis([1])
    gate = RedisQuotaGate(redis)

    assert await gate.record_rate_limit(
        "openalex",
        60,
        deadline(),
    ) is True

    assert await gate.reserve(
        "openalex",
        deadline(),
    ) is False

    assert len(redis.calls) == 1


@pytest.mark.asyncio
async def test_shared_cooldown_is_checked_by_new_gate():
    redis = ScriptRedis([
        1,
        [0, -1],
    ])

    first = RedisQuotaGate(redis)
    second = RedisQuotaGate(redis)

    assert await first.record_rate_limit(
        "openalex",
        60,
        deadline(),
    ) is True

    assert await second.reserve(
        "openalex",
        deadline(),
    ) is False

    script, numkeys, args = redis.calls[1]

    assert script == RESERVE_QUOTA_SCRIPT
    assert numkeys == 2

    assert args[1] == cooldown_key("openalex")


@pytest.mark.asyncio
async def test_cooldown_does_not_block_unrelated_provider():
    redis = ScriptRedis([
        1,
        [1, 0],
    ])

    gate = RedisQuotaGate(redis)

    await gate.record_rate_limit(
        "github",
        120,
        deadline(),
    )

    assert await gate.reserve(
        "crossref",
        deadline(),
    ) is True


@pytest.mark.asyncio
async def test_failed_cooldown_write_preserves_local_block():
    redis = ScriptRedis([
        ConnectionError("private connection details"),
    ])

    gate = RedisQuotaGate(redis)

    assert await gate.record_rate_limit(
        "github",
        60,
        deadline(),
    ) is False

    assert await gate.reserve(
        "github",
        deadline(),
    ) is False

    assert len(redis.calls) == 1


@pytest.mark.asyncio
async def test_shorter_feedback_does_not_shorten_local_block():
    redis = ScriptRedis([1, 1])
    gate = RedisQuotaGate(redis)

    await gate.record_rate_limit(
        "crossref",
        120,
        deadline(),
    )

    original = gate._blocked_until["crossref"]

    await gate.record_rate_limit(
        "crossref",
        1,
        deadline(),
    )

    assert gate._blocked_until["crossref"] == original


@pytest.mark.asyncio
async def test_expired_feedback_deadline_still_protects_locally():
    redis = ScriptRedis([])
    gate = RedisQuotaGate(redis)

    assert await gate.record_rate_limit(
        "nominatim",
        30,
        deadline(seconds=-1),
    ) is False

    assert await gate.reserve(
        "nominatim",
        deadline(),
    ) is False

    assert redis.calls == []


@pytest.mark.asyncio
async def test_unusually_long_restriction_is_not_shortened():
    redis = ScriptRedis([1])
    gate = RedisQuotaGate(redis)

    assert await gate.record_rate_limit(
        "openalex",
        366 * 86400,
        deadline(),
    ) is True

    assert redis.calls[0][2][-1] == 0

    assert await gate.reserve(
        "openalex",
        deadline(),
    ) is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operation,status,headers,expected_ms",
    [
        (
            Operation.CROSSREF,
            429,
            {"Retry-After": "120"},
            120000,
        ),
        (
            Operation.OPENALEX,
            429,
            {},
            60000,
        ),
        (
            Operation.GITHUB,
            403,
            {"Retry-After": "60"},
            60000,
        ),
    ],
)
async def test_transport_records_rate_limit_without_retry(
    operation,
    status,
    headers,
    expected_ms,
):
    redis = ScriptRedis([
        [1, 0],
        1,
    ])

    gate = RedisQuotaGate(redis)

    outbound = []

    async def handle(request):
        outbound.append(request)

        return httpx.Response(
            status,
            headers=headers,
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
                operation,
                {},
            )

        assert caught.value.code == (
            FailureCode.RATE_LIMITED
        )

        assert caught.value.retryable is False
        assert len(outbound) == 1

        with pytest.raises(ProviderFailure) as denied:
            await transport.request_json(
                operation,
                {},
            )

        assert denied.value.code == (
            FailureCode.QUOTA_UNAVAILABLE
        )

    assert len(outbound) == 1
    assert len(redis.calls) == 2

    assert redis.calls[1][0] == (
        EXTEND_COOLDOWN_SCRIPT
    )

    assert redis.calls[1][2][-1] == expected_ms


@pytest.mark.asyncio
async def test_feedback_failure_prevents_retry():
    redis = ScriptRedis([
        [1, 0],
        ConnectionError("private redis details"),
    ])

    gate = RedisQuotaGate(redis)
    outbound = []

    async def handle(request):
        outbound.append(request)

        return httpx.Response(
            429,
            headers={"Retry-After": "30"},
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
                {},
            )

    assert caught.value.code == (
        FailureCode.RATE_LIMITED
    )

    assert caught.value.retryable is False

    assert await gate.reserve(
        "crossref",
        deadline(),
    ) is False

    assert len(outbound) == 1
    assert len(redis.calls) == 2
