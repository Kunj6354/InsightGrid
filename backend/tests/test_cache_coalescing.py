import asyncio
from datetime import timedelta

import pytest

from redis.exceptions import ConnectionError

from app.cache.coalescing import (
    CoalescingTimeout,
    RequestCoalescer,
)

from app.cache.keys import build_cache_key

from app.cache.leases import (
    LEASE_TTL_MS,
    LeaseLost,
    PUBLISH_WITH_LEASE_SCRIPT,
    RELEASE_LEASE_SCRIPT,
    RedisLeaseManager,
    lock_key_for,
)

from app.cache.store import (
    CacheUnavailable,
    RedisCache,
    utc_now,
)

from app.integrations.endpoints import Operation

from app.schemas.payloads import LocationCandidate
from app.schemas.requests import LocationQuery


OPERATION = Operation.LOCATION


def query(name="Vadodara"):
    return LocationQuery(q=name)


def payload(name="Synthetic location"):
    return [
        LocationCandidate(
            identifier="synthetic:1",
            display_name=name,
            country="India",
            latitude=22.3072,
            longitude=73.1812,
            attribution="Synthetic fixture",
        )
    ]


def deadline(seconds=2):
    return (
        asyncio.get_running_loop().time()
        + seconds
    )


class SimulatedRedis:
    def __init__(self):
        self.values = {}
        self.expiries = {}
        self.fail_acquire = False
        self.fail_reads = False
        self.publish_count = 0

    def read(self, key):
        expiry = self.expiries.get(key)

        if (
            expiry is not None
            and expiry <= asyncio.get_running_loop().time()
        ):
            self.values.pop(key, None)
            self.expiries.pop(key, None)

        return self.values.get(key)

    async def get(self, key):
        if self.fail_reads:
            raise ConnectionError("private redis details")

        return self.read(key)

    async def set(
        self,
        key,
        value,
        *,
        px,
        nx=False,
    ):
        if nx and self.fail_acquire:
            raise ConnectionError("private redis details")

        if nx and self.read(key) is not None:
            return None

        self.values[key] = value

        self.expiries[key] = (
            asyncio.get_running_loop().time()
            + px / 1000
        )

        return True

    async def eval(self, script, count, *args):
        if script == RELEASE_LEASE_SCRIPT:
            assert count == 1

            key, token = args

            if self.read(key) != token:
                return 0

            self.values.pop(key, None)
            self.expiries.pop(key, None)

            return 1

        if script == PUBLISH_WITH_LEASE_SCRIPT:
            assert count == 2

            lock, cache, token, data, ttl = args

            if self.read(lock) != token:
                return 0

            self.values[cache] = data

            self.expiries[cache] = (
                asyncio.get_running_loop().time()
                + ttl / 1000
            )

            self.publish_count += 1

            return 1

        raise AssertionError("Unexpected Lua script")


@pytest.mark.asyncio
async def test_lease_acquisition_exclusive():
    redis = SimulatedRedis()

    first = RedisLeaseManager(redis)
    second = RedisLeaseManager(redis)

    acquired = await first.acquire(
        OPERATION,
        query(),
    )

    assert acquired is not None

    assert await second.acquire(
        OPERATION,
        query(),
    ) is None

    remaining = (
        redis.expiries[acquired.lock_key]
        - asyncio.get_running_loop().time()
    )

    assert 0 < remaining <= LEASE_TTL_MS / 1000

    assert await first.release(acquired) is True

    successor = await second.acquire(
        OPERATION,
        query(),
    )

    assert successor is not None
    assert successor.token != acquired.token


@pytest.mark.asyncio
async def test_old_owner_cannot_release_new_owner():
    redis = SimulatedRedis()
    manager = RedisLeaseManager(redis)

    first = await manager.acquire(
        OPERATION,
        query(),
    )

    redis.expiries[first.lock_key] = 0

    second = await manager.acquire(
        OPERATION,
        query(),
    )

    assert second is not None
    assert second.token != first.token

    assert await manager.release(first) is False

    assert redis.read(second.lock_key) == second.token


@pytest.mark.asyncio
async def test_twenty_identical_misses_coalesce():
    redis = SimulatedRedis()

    instances = [
        RequestCoalescer(redis)
        for _ in range(20)
    ]

    outbound = 0

    async def loader(limit):
        nonlocal outbound

        outbound += 1

        await asyncio.sleep(0.03)

        return payload()

    results = await asyncio.gather(
        *(
            instance.get_or_load(
                OPERATION,
                query(),
                loader,
                deadline=deadline(),
            )
            for instance in instances
        )
    )

    assert outbound == 1
    assert redis.publish_count == 1

    assert all(
        result.entry.data == payload()
        for result in results
    )

    assert sum(
        result.cache_status == "miss"
        for result in results
    ) == 1

    assert sum(
        result.cache_status == "hit"
        for result in results
    ) == 19


@pytest.mark.asyncio
async def test_fresh_cache_skips_loader():
    redis = SimulatedRedis()
    cache = RedisCache(redis)

    await cache.put(
        OPERATION,
        query(),
        payload(),
        fetched_at=utc_now(),
    )

    async def loader(limit):
        raise AssertionError(
            "Fresh cache must skip loader"
        )

    result = await RequestCoalescer(
        redis
    ).get_or_load(
        OPERATION,
        query(),
        loader,
        deadline=deadline(),
    )

    assert result.cache_status == "hit"
    assert result.entry.data == payload()


@pytest.mark.asyncio
async def test_stale_entry_refreshes():
    redis = SimulatedRedis()
    cache = RedisCache(redis)

    await cache.put(
        OPERATION,
        query(),
        payload("Old value"),
        fetched_at=(
            utc_now() - timedelta(days=1)
        ),
    )

    async def loader(limit):
        return payload("Refreshed value")

    result = await RequestCoalescer(
        redis
    ).get_or_load(
        OPERATION,
        query(),
        loader,
        deadline=deadline(),
    )

    assert result.cache_status == "miss"
    assert result.entry.status == "fresh"

    assert result.entry.data == (
        payload("Refreshed value")
    )


@pytest.mark.asyncio
async def test_distinct_keys_are_independent():
    redis = SimulatedRedis()
    instance = RequestCoalescer(redis)

    calls = []

    async def first(limit):
        calls.append("first")
        await asyncio.sleep(0.01)
        return payload("First")

    async def second(limit):
        calls.append("second")
        await asyncio.sleep(0.01)
        return payload("Second")

    a, b = await asyncio.gather(
        instance.get_or_load(
            OPERATION,
            query("Vadodara"),
            first,
            deadline=deadline(),
        ),
        instance.get_or_load(
            OPERATION,
            query("Ahmedabad"),
            second,
            deadline=deadline(),
        ),
    )

    assert set(calls) == {"first", "second"}

    assert a.entry.data == payload("First")
    assert b.entry.data == payload("Second")


@pytest.mark.asyncio
async def test_follower_deadline_does_not_bypass_lease():
    redis = SimulatedRedis()

    manager = RedisLeaseManager(redis)

    lease = await manager.acquire(
        OPERATION,
        query(),
    )

    async def loader(limit):
        raise AssertionError(
            "Follower must not bypass leader"
        )

    with pytest.raises(CoalescingTimeout):
        await RequestCoalescer(
            redis
        ).get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(0.03),
        )

    assert redis.read(lease.lock_key) == lease.token


@pytest.mark.asyncio
async def test_expired_owner_cannot_publish():
    redis = SimulatedRedis()

    cache = RedisCache(redis)
    manager = RedisLeaseManager(redis)

    old = await manager.acquire(
        OPERATION,
        query(),
    )

    redis.expiries[old.lock_key] = 0

    new = await manager.acquire(
        OPERATION,
        query(),
    )

    await cache.put(
        OPERATION,
        query(),
        payload("New owner"),
        fetched_at=utc_now(),
        lease=new,
    )

    with pytest.raises(LeaseLost):
        await cache.put(
            OPERATION,
            query(),
            payload("Expired owner"),
            fetched_at=utc_now(),
            lease=old,
        )

    result = await cache.get(
        OPERATION,
        query(),
    )

    assert result.data == payload("New owner")


@pytest.mark.asyncio
async def test_lease_cannot_publish_to_different_key():
    redis = SimulatedRedis()

    cache = RedisCache(redis)
    manager = RedisLeaseManager(redis)

    lease = await manager.acquire(
        OPERATION,
        query("Vadodara"),
    )

    with pytest.raises(ValueError):
        await cache.put(
            OPERATION,
            query("Ahmedabad"),
            payload(),
            fetched_at=utc_now(),
            lease=lease,
        )

    assert redis.publish_count == 0


@pytest.mark.asyncio
async def test_loader_failure_releases_owned_lease():
    redis = SimulatedRedis()

    instance = RequestCoalescer(redis)

    async def loader(limit):
        raise RuntimeError("Synthetic provider failure")

    with pytest.raises(RuntimeError):
        await instance.get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(),
        )

    key = build_cache_key(
        OPERATION,
        query(),
    )

    assert redis.read(lock_key_for(key)) is None

    assert redis.read(key) is None


@pytest.mark.asyncio
async def test_cancellation_releases_owned_lease():
    redis = SimulatedRedis()

    instance = RequestCoalescer(redis)

    entered = asyncio.Event()

    async def loader(limit):
        entered.set()
        await asyncio.sleep(60)

    task = asyncio.create_task(
        instance.get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(),
        )
    )

    await entered.wait()

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    key = build_cache_key(
        OPERATION,
        query(),
    )

    assert redis.read(lock_key_for(key)) is None

    assert redis.read(key) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    ["read", "acquire"],
)
async def test_redis_failure_does_not_call_loader(failure):
    redis = SimulatedRedis()

    redis.fail_reads = failure == "read"
    redis.fail_acquire = failure == "acquire"

    async def loader(limit):
        raise AssertionError(
            "Redis outage must not bypass lease"
        )

    with pytest.raises(CacheUnavailable) as caught:
        await RequestCoalescer(
            redis
        ).get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(),
        )

    assert str(caught.value) == "CACHE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_expired_deadline_rejected():
    redis = SimulatedRedis()

    async def loader(limit):
        raise AssertionError(
            "Expired request must not invoke loader"
        )

    with pytest.raises(CoalescingTimeout):
        await RequestCoalescer(
            redis
        ).get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(-1),
        )

    assert redis.values == {}


@pytest.mark.asyncio
async def test_failed_refresh_preserves_existing_stale_data():
    redis = SimulatedRedis()

    instance = RequestCoalescer(redis)

    await instance.cache.put(
        OPERATION,
        query(),
        payload("Previous value"),
        fetched_at=(
            utc_now() - timedelta(days=1)
        ),
    )

    async def loader(limit):
        raise RuntimeError(
            "Synthetic refresh failure"
        )

    with pytest.raises(RuntimeError):
        await instance.get_or_load(
            OPERATION,
            query(),
            loader,
            deadline=deadline(),
        )

    previous = await instance.cache.get(
        OPERATION,
        query(),
    )

    assert previous.status == "stale"

    assert previous.data == (
        payload("Previous value")
    )
