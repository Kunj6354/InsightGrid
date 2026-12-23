import asyncio
import os
import sys
from datetime import timedelta

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from app.cache.store import RedisCache, CacheUnavailable, utc_now
from app.cache.keys import build_cache_key
from app.cache.leases import RedisLeaseManager, LeaseLost
from app.cache.coalescing import RequestCoalescer
from app.cache.quota import RedisQuotaGate
from app.cache.quota_policy import quota_key
from app.cache.cooldown import cooldown_key

from app.integrations.endpoints import Operation
from app.schemas.requests import LocationQuery
from app.schemas.payloads import LocationCandidate


PORT = int(os.environ["IG_ACCEPTANCE_REDIS_PORT"])
PASSWORD = os.environ["IG_ACCEPTANCE_REDIS_PASSWORD"]

OPERATION = Operation.LOCATION


def client():
    return Redis(
        host="127.0.0.1",
        port=PORT,
        password=PASSWORD,
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
        retry=Retry(NoBackoff(), 0),
    )


def check(name, condition):
    if not condition:
        raise RuntimeError(name + "=FAIL")

    print(name + "=PASS", flush=True)


def deadline(seconds=3):
    return asyncio.get_running_loop().time() + seconds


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


async def native():
    a = client()
    b = client()

    try:
        check("REDIS_CONNECTION", await a.ping())
        check("ISOLATED_EMPTY_DATABASE", await a.dbsize() == 0)

        config = await a.config_get("maxmemory-policy")

        check(
            "NOEVICTION_POLICY",
            config["maxmemory-policy"] == "noeviction",
        )

        cache = RedisCache(a)
        q = LocationQuery(q="Vadodara")

        await cache.put(
            OPERATION,
            q,
            payload(),
            fetched_at=utc_now(),
        )

        hit = await RedisCache(b).get(OPERATION, q)

        check(
            "CROSS_CLIENT_CACHE_ROUNDTRIP",
            hit.status == "fresh" and hit.data == payload(),
        )

        key = build_cache_key(OPERATION, q)

        ttl = await a.pttl(key)

        check(
            "REAL_CACHE_RETENTION",
            604790000 < ttl <= 604800000,
        )

        expired_query = LocationQuery(q="Expiry fixture")

        await cache.put(
            OPERATION,
            expired_query,
            payload(),
            fetched_at=(
                utc_now() - timedelta(seconds=604799)
            ),
        )

        hit = await cache.get(OPERATION, expired_query)

        check("REAL_STALE_RECORD", hit.status == "stale")

        await asyncio.sleep(1.1)

        check(
            "REAL_KEY_EXPIRATION",
            await cache.get(OPERATION, expired_query) is None,
        )

        # Independent clients compete for the same quota.
        gates = [
            RedisQuotaGate(a if i % 2 else b)
            for i in range(20)
        ]

        reservations = await asyncio.gather(*(
            gate.reserve("github", deadline())
            for gate in gates
        ))

        check(
            "ATOMIC_DISTRIBUTED_QUOTA",
            sum(reservations) == 1,
        )

        check(
            "QUOTA_ACCOUNTING",
            await a.zcard(quota_key("github")) == 1,
        )

        # Seed only the disposable database to exercise
        # the rolling budget boundary without provider calls.
        sec, usec = await a.time()
        now = sec * 1000 + usec // 1000

        await a.zadd(
            quota_key("crossref"),
            {
                str(now - 10000 - i): now - 10000 - i
                for i in range(100)
            },
        )

        await a.pexpire(
            quota_key("crossref"),
            86400000,
        )

        check(
            "ROLLING_BUDGET_EXHAUSTION",
            not await RedisQuotaGate(b).reserve(
                "crossref",
                deadline(),
            ),
        )

        gate = RedisQuotaGate(a)

        check(
            "COOLDOWN_WRITE",
            await gate.record_rate_limit(
                "frankfurter", 2, deadline()
            ),
        )

        await gate.record_rate_limit(
            "frankfurter", 1, deadline()
        )

        check(
            "COOLDOWN_NOT_SHORTENED",
            await a.pttl(cooldown_key("frankfurter")) > 1000,
        )

        check(
            "CROSS_CLIENT_COOLDOWN",
            not await RedisQuotaGate(b).reserve(
                "frankfurter", deadline()
            ),
        )

        await asyncio.sleep(2.1)

        check(
            "COOLDOWN_EXPIRATION",
            await RedisQuotaGate(b).reserve(
                "frankfurter", deadline()
            ),
        )

        # Twenty requests across two actual Redis clients.
        calls = 0

        async def load(limit):
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return payload("Coalesced")

        instances = [
            RequestCoalescer(a if i % 2 else b)
            for i in range(20)
        ]

        request = LocationQuery(q="Coalescing fixture")

        results = await asyncio.gather(*(
            instance.get_or_load(
                OPERATION,
                request,
                load,
                deadline=deadline(),
            )
            for instance in instances
        ))

        check(
            "REAL_DISTRIBUTED_COALESCING",
            calls == 1
            and sum(r.cache_status == "miss" for r in results) == 1
            and all(r.entry.data == payload("Coalesced") for r in results),
        )

        print("CONCURRENT_REQUESTS=20")
        print(f"PROVIDER_LOADER_CALLS={calls}")

        first = RedisLeaseManager(a)
        second = RedisLeaseManager(b)

        lease_query = LocationQuery(q="Lease ownership fixture")

        old = await first.acquire(OPERATION, lease_query)

        check("REAL_LEASE_ACQUIRED", old is not None)

        check(
            "REAL_LEASE_EXCLUSIVITY",
            await second.acquire(OPERATION, lease_query) is None,
        )

        await a.pexpire(old.lock_key, 100)
        await asyncio.sleep(0.2)

        new = await second.acquire(OPERATION, lease_query)

        check("EXPIRED_LEASE_REACQUIRED", new is not None)

        await RedisCache(b).put(
            OPERATION,
            lease_query,
            payload("New owner"),
            fetched_at=utc_now(),
            lease=new,
        )

        try:
            await cache.put(
                OPERATION,
                lease_query,
                payload("Old owner"),
                fetched_at=utc_now(),
                lease=old,
            )

        except LeaseLost:
            print("EXPIRED_OWNER_WRITE_REJECTED=PASS")

        else:
            raise RuntimeError("Expired owner published data")

        check(
            "OLD_OWNER_RELEASE_REJECTED",
            not await first.release(old),
        )

        hit = await cache.get(OPERATION, lease_query)

        check(
            "SUCCESSOR_DATA_PRESERVED",
            hit.data == payload("New owner"),
        )

        check(
            "OWNED_LEASE_RELEASE",
            await second.release(new),
        )

        print("NATIVE_REDIS_ACCEPTANCE=PASS")

    finally:
        await a.aclose()
        await b.aclose()


async def outage():
    redis = client()

    try:
        check(
            "OUTAGE_QUOTA_FAIL_CLOSED",
            not await RedisQuotaGate(redis).reserve(
                "github", deadline(0.8)
            ),
        )

        calls = 0

        async def load(limit):
            nonlocal calls
            calls += 1
            return payload()

        try:
            await RequestCoalescer(redis).get_or_load(
                OPERATION,
                LocationQuery(q="Outage fixture"),
                load,
                deadline=deadline(),
            )

        except CacheUnavailable:
            print("OUTAGE_CACHE_ERROR=PASS")

        else:
            raise RuntimeError("Outage was not rejected")

        check("OUTAGE_PROVIDER_NOT_CALLED", calls == 0)

        print("REAL_REDIS_OUTAGE_ACCEPTANCE=PASS")

    finally:
        await redis.aclose()


async def main():
    if sys.argv[1:] == ["native"]:
        await native()

    elif sys.argv[1:] == ["outage"]:
        await outage()

    else:
        raise RuntimeError("Explicit acceptance mode required")


if __name__ == "__main__":
    asyncio.run(main())
