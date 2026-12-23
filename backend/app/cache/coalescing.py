import asyncio
import math
from dataclasses import dataclass
from typing import Literal

from app.cache.leases import (
    LeaseUnavailable,
    RedisLeaseManager,
)

from app.cache.store import (
    CacheHit,
    CacheUnavailable,
    RedisCache,
    utc_now,
)

from app.integrations.endpoints import Operation


MAX_COALESCING_SECONDS = 8.0
POLL_INTERVAL_SECONDS = 0.05
MAX_RELEASE_SECONDS = 0.25


class CoalescingTimeout(Exception):
    def __init__(self):
        super().__init__("CACHE_COALESCING_TIMEOUT")


@dataclass(frozen=True, slots=True)
class CoalescedResult:
    entry: CacheHit
    cache_status: Literal["hit", "miss"]


class RequestCoalescer:
    def __init__(
        self,
        redis_client,
        *,
        clock=utc_now,
    ):
        self.cache = RedisCache(
            redis_client,
            clock=clock,
        )

        self.leases = RedisLeaseManager(
            redis_client,
        )

        self._clock = clock

    async def get_or_load(
        self,
        operation: Operation,
        query,
        loader,
        *,
        deadline: float,
    ) -> CoalescedResult:

        if (
            type(deadline) not in (int, float)
            or not math.isfinite(deadline)
        ):
            raise ValueError("Invalid coalescing deadline")

        loop = asyncio.get_running_loop()

        limit = min(
            deadline,
            loop.time() + MAX_COALESCING_SECONDS,
        )

        if limit <= loop.time():
            raise CoalescingTimeout()

        try:
            async with asyncio.timeout_at(limit):
                return await self._run(
                    operation,
                    query,
                    loader,
                    limit,
                )

        except TimeoutError:
            raise CoalescingTimeout() from None

        except LeaseUnavailable:
            raise CacheUnavailable() from None

    async def _run(
        self,
        operation,
        query,
        loader,
        limit,
    ):
        loop = asyncio.get_running_loop()

        while loop.time() < limit:

            cached = await self.cache.get(
                operation,
                query,
            )

            if cached is not None and cached.status == "fresh":
                return CoalescedResult(
                    entry=cached,
                    cache_status="hit",
                )

            lease = await self.leases.acquire(
                operation,
                query,
            )

            if lease is None:
                remaining = limit - loop.time()

                if remaining <= 0:
                    raise CoalescingTimeout()

                await asyncio.sleep(
                    min(
                        POLL_INTERVAL_SECONDS,
                        remaining,
                    )
                )

                continue

            try:
                # The previous owner may have published
                # between our first read and acquisition.
                cached = await self.cache.get(
                    operation,
                    query,
                )

                if (
                    cached is not None
                    and cached.status == "fresh"
                ):
                    return CoalescedResult(
                        entry=cached,
                        cache_status="hit",
                    )

                if loop.time() >= limit:
                    raise CoalescingTimeout()

                data = await loader(limit)

                if loop.time() >= limit:
                    raise CoalescingTimeout()

                await self.cache.put(
                    operation,
                    query,
                    data,
                    fetched_at=self._clock(),
                    lease=lease,
                )

                published = await self.cache.get(
                    operation,
                    query,
                )

                if (
                    published is None
                    or published.status != "fresh"
                ):
                    raise CacheUnavailable()

                return CoalescedResult(
                    entry=published,
                    cache_status="miss",
                )

            finally:
                remaining = limit - loop.time()

                if remaining > 0:
                    try:
                        async with asyncio.timeout(
                            min(
                                MAX_RELEASE_SECONDS,
                                remaining,
                            )
                        ):
                            await self.leases.release(
                                lease,
                            )

                    except (
                        LeaseUnavailable,
                        TimeoutError,
                    ):
                        # The bounded lease will expire
                        # without an unsafe unconditional delete.
                        pass

        raise CoalescingTimeout()
