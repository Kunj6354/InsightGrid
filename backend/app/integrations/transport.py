import asyncio
import json
import math
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Mapping, Protocol

import httpx

from app.integrations.endpoints import ENDPOINTS, Operation
from app.integrations.errors import FailureCode, ProviderFailure


class QuotaGate(Protocol):
    async def reserve(self, provider: str, deadline: float) -> bool:
        ...


class DenyAllQuota:
    async def reserve(self, provider: str, deadline: float) -> bool:
        return False


def retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None

    try:
        seconds = float(value)

        if math.isfinite(seconds) and seconds >= 0:
            return seconds

    except ValueError:
        pass

    try:
        timestamp = parsedate_to_datetime(value)

        if timestamp.tzinfo is None:
            return None

        return max(
            0.0,
            (timestamp - datetime.now(timezone.utc)).total_seconds(),
        )

    except (TypeError, ValueError, OverflowError):
        return None


def reject_json_constant(value):
    raise ValueError("Non-finite JSON constant")


class ProviderTransport:
    def __init__(
        self,
        client: httpx.AsyncClient,
        quota: QuotaGate | None = None,
        *,
        concurrency: int = 6,
        max_attempts: int = 2,
        max_response_bytes: int = 2 * 1024 * 1024,
        request_deadline_seconds: float = 8,
    ):
        if not 1 <= concurrency <= 6:
            raise ValueError("Invalid outbound concurrency")

        if not 1 <= max_attempts <= 2:
            raise ValueError("Invalid attempt count")

        if max_response_bytes <= 0:
            raise ValueError("Invalid response size limit")

        if not 0 < request_deadline_seconds <= 8:
            raise ValueError("Invalid request deadline")

        self.client = client
        self.quota = quota if quota is not None else DenyAllQuota()
        self.max_attempts = max_attempts
        self.max_response_bytes = max_response_bytes
        self.request_deadline_seconds = request_deadline_seconds

        self.global_slots = asyncio.Semaphore(concurrency)

        self.provider_slots = {
            endpoint.provider: asyncio.Semaphore(1)
            for endpoint in ENDPOINTS.values()
        }

    async def request_json(
        self,
        operation: Operation,
        params: Mapping[str, str | int | float],
        *,
        deadline: float | None = None,
        headers: Mapping[str, str] | None = None,
    ):
        if not isinstance(operation, Operation):
            raise ValueError("Unsupported provider operation")

        endpoint = ENDPOINTS[operation]
        loop = asyncio.get_running_loop()

        maximum_deadline = (
            loop.time() + self.request_deadline_seconds
        )

        if deadline is not None and not math.isfinite(deadline):
            raise ValueError("Invalid deadline")

        deadline = (
            maximum_deadline
            if deadline is None
            else min(deadline, maximum_deadline)
        )

        safe_headers = {"Accept": "application/json"}

        for key, value in (headers or {}).items():
            normalized = key.lower()

            if normalized == "x-github-api-version":
                if endpoint.provider != "github" or value != "2026-03-10":
                    raise ValueError("Unsupported API version header")
            elif normalized not in {"accept", "user-agent", "authorization"}:
                raise ValueError("Unsupported provider header")

            if normalized == "authorization" and endpoint.provider not in {"github", "openalex"}:
                raise ValueError("Authorization header not permitted")

            safe_headers[key] = value

        try:
            async with asyncio.timeout_at(deadline):
                for attempt in range(self.max_attempts):
                    try:
                        async with self.provider_slots[endpoint.provider]:
                            async with self.global_slots:
                                await self._reserve_quota(
                                    endpoint.provider,
                                    deadline,
                                )

                                try:
                                    return await self._fetch(
                                        endpoint.url,
                                        params,
                                        safe_headers,
                                        deadline,
                                    )

                                except ProviderFailure as exc:
                                    if exc.code == FailureCode.RATE_LIMITED:
                                        feedback = getattr(
                                            self.quota,
                                            "record_rate_limit",
                                            None,
                                        )

                                        if callable(feedback):
                                            try:
                                                await feedback(
                                                    endpoint.provider,
                                                    exc.retry_after,
                                                    deadline,
                                                )
                                            except Exception:
                                                # Feedback errors must not
                                                # trigger another request.
                                                pass

                                            raise ProviderFailure(
                                                FailureCode.RATE_LIMITED,
                                                retryable=False,
                                                retry_after=exc.retry_after,
                                            ) from None

                                    raise

                    except ProviderFailure as exc:
                        if (
                            not exc.retryable
                            or attempt + 1 >= self.max_attempts
                        ):
                            raise

                        delay = exc.retry_after

                        if delay is None:
                            delay = (
                                1.0
                                if exc.code == FailureCode.RATE_LIMITED
                                else 0.1 + random.uniform(0, 0.1)
                            )

                        delay = max(0.1, delay)

                        if loop.time() + delay >= deadline:
                            raise

                        await asyncio.sleep(delay)

        except TimeoutError:
            raise ProviderFailure(FailureCode.TIMEOUT) from None

        raise ProviderFailure(FailureCode.UNAVAILABLE)

    async def _reserve_quota(self, provider, deadline):
        try:
            permitted = await self.quota.reserve(provider, deadline)

        except Exception:
            raise ProviderFailure(
                FailureCode.QUOTA_UNAVAILABLE
            ) from None

        if permitted is not True:
            raise ProviderFailure(FailureCode.QUOTA_UNAVAILABLE)

    async def _fetch(self, url, params, headers, deadline):
        remaining = deadline - asyncio.get_running_loop().time()

        if remaining <= 0:
            raise ProviderFailure(FailureCode.TIMEOUT)

        try:
            async with self.client.stream(
                "GET",
                url,
                params=params,
                headers=headers,
                follow_redirects=False,
                timeout=remaining,
            ) as response:
                status = response.status_code

                retry_after = retry_after_seconds(
                    response.headers.get("Retry-After")
                )

                if url == ENDPOINTS[Operation.GITHUB].url:
                    remaining_header = response.headers.get(
                        "X-RateLimit-Remaining"
                    )

                    github_limited = status == 429 or (
                        status == 403
                        and (
                            remaining_header == "0"
                            or retry_after is not None
                        )
                    )

                    if github_limited:
                        reset_delay = None

                        if remaining_header == "0":
                            try:
                                reset = float(
                                    response.headers.get(
                                        "X-RateLimit-Reset", ""
                                    )
                                )

                                if math.isfinite(reset):
                                    reset_delay = max(
                                        0,
                                        reset - datetime.now(
                                            timezone.utc
                                        ).timestamp(),
                                    )

                            except ValueError:
                                pass

                        delays = [
                            value
                            for value in (retry_after, reset_delay)
                            if value is not None
                        ]

                        raise ProviderFailure(
                            FailureCode.RATE_LIMITED,
                            retryable=False,
                            retry_after=max(delays) if delays else 60,
                        )

                if status == 429:
                    raise ProviderFailure(
                        FailureCode.RATE_LIMITED,
                        retryable=True,
                        retry_after=retry_after,
                    )

                if status in {408, 500, 502, 503, 504}:
                    raise ProviderFailure(
                        FailureCode.UNAVAILABLE,
                        retryable=True,
                        retry_after=retry_after,
                    )

                if not 200 <= status < 300:
                    raise ProviderFailure(FailureCode.REJECTED)

                content_type = response.headers.get(
                    "Content-Type", ""
                ).split(";")[0].strip().lower()

                if (
                    content_type != "application/json"
                    and not content_type.endswith("+json")
                ):
                    raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

                body = bytearray()

                async for chunk in response.aiter_bytes(
                    chunk_size=65536
                ):
                    if len(body) + len(chunk) > self.max_response_bytes:
                        raise ProviderFailure(
                            FailureCode.RESPONSE_TOO_LARGE
                        )

                    body.extend(chunk)

                try:
                    result = json.loads(
                        body,
                        parse_constant=reject_json_constant,
                    )

                except (ValueError, UnicodeError, RecursionError):
                    raise ProviderFailure(
                        FailureCode.INVALID_PAYLOAD
                    ) from None

                if not isinstance(result, (dict, list)):
                    raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

                return result

        except httpx.TimeoutException:
            raise ProviderFailure(
                FailureCode.TIMEOUT,
                retryable=True,
            ) from None

        except (httpx.NetworkError, httpx.RemoteProtocolError):
            raise ProviderFailure(
                FailureCode.UNAVAILABLE,
                retryable=True,
            ) from None

        except httpx.RequestError:
            raise ProviderFailure(
                FailureCode.UNAVAILABLE
            ) from None
