import asyncio

import httpx
import pytest

from app.integrations.endpoints import ENDPOINTS, Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.transport import (
    ProviderTransport,
    retry_after_seconds,
)


class TestQuota:
    __test__ = False

    def __init__(self, allowed=True, error=False):
        self.allowed = allowed
        self.error = error
        self.calls = []

    async def reserve(self, provider, deadline):
        self.calls.append(provider)

        if self.error:
            raise RuntimeError("private quota backend information")

        return self.allowed


def unreachable(request):
    raise AssertionError("HTTP call must not occur")


def test_all_endpoints_are_https():
    assert len(ENDPOINTS) == 8

    for endpoint in ENDPOINTS.values():
        assert endpoint.url.startswith("https://")


@pytest.mark.parametrize("value,expected", [
    ("0", 0),
    ("10", 10),
    ("invalid", None),
    ("NaN", None),
    ("-1", None),
])
def test_retry_after_parsing(value, expected):
    assert retry_after_seconds(value) == expected


@pytest.mark.asyncio
async def test_successful_json_response():
    def handler(request):
        assert request.url.host == "api.open-meteo.com"
        return httpx.Response(200, json={"temperature": 25})

    quota = TestQuota()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        transport = ProviderTransport(client, quota)

        data = await transport.request_json(
            Operation.WEATHER,
            {"latitude": 22.3},
        )

        assert data == {"temperature": 25}
        assert quota.calls == ["open-meteo"]


@pytest.mark.asyncio
async def test_default_quota_fails_closed():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unreachable)
    ) as client:
        transport = ProviderTransport(client)

        with pytest.raises(ProviderFailure) as exc:
            await transport.request_json(Operation.LOCATION, {})

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [False, True])
async def test_quota_rejection_prevents_http(error):
    quota = TestQuota(allowed=False, error=error)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unreachable)
    ) as client:
        transport = ProviderTransport(client, quota)

        with pytest.raises(ProviderFailure) as exc:
            await transport.request_json(Operation.LOCATION, {})

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
        assert "private quota" not in str(exc.value)


@pytest.mark.asyncio
async def test_arbitrary_url_rejected():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unreachable)
    ) as client:
        transport = ProviderTransport(client, TestQuota())

        with pytest.raises(ValueError):
            await transport.request_json(
                "https://untrusted.example",
                {},
            )


@pytest.mark.asyncio
async def test_redirect_not_followed():
    calls = []

    def handler(request):
        calls.append(request.url.host)

        return httpx.Response(
            302,
            headers={"Location": "https://untrusted.example"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=True,
    ) as client:
        transport = ProviderTransport(client, TestQuota())

        with pytest.raises(ProviderFailure) as exc:
            await transport.request_json(Operation.WEATHER, {})

        assert exc.value.code == FailureCode.REJECTED
        assert calls == ["api.open-meteo.com"]


@pytest.mark.asyncio
async def test_transient_failure_retried():
    calls = []

    def handler(request):
        calls.append(request)

        if len(calls) == 1:
            return httpx.Response(503)

        return httpx.Response(200, json={"ok": True})

    quota = TestQuota()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        result = await ProviderTransport(client, quota).request_json(
            Operation.WEATHER,
            {},
        )

        assert result == {"ok": True}
        assert len(calls) == 2
        assert len(quota.calls) == 2


@pytest.mark.asyncio
async def test_retry_count_bounded():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        with pytest.raises(ProviderFailure):
            await ProviderTransport(
                client, TestQuota()
            ).request_json(Operation.WEATHER, {})

        assert len(calls) == 2


@pytest.mark.asyncio
async def test_retry_after_respects_deadline():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        with pytest.raises(ProviderFailure) as exc:
            await ProviderTransport(
                client, TestQuota()
            ).request_json(Operation.GITHUB, {})

        assert exc.value.code == FailureCode.RATE_LIMITED
        assert len(calls) == 1


@pytest.mark.asyncio
async def test_invalid_json_rejected():
    def handler(request):
        return httpx.Response(
            200,
            content=b"{malformed",
            headers={"Content-Type": "application/json"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        with pytest.raises(ProviderFailure) as exc:
            await ProviderTransport(
                client, TestQuota()
            ).request_json(Operation.OPENALEX, {})

        assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.asyncio
async def test_response_size_bounded():
    def handler(request):
        return httpx.Response(200, json={"value": "x" * 4096})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        transport = ProviderTransport(
            client,
            TestQuota(),
            max_response_bytes=128,
        )

        with pytest.raises(ProviderFailure) as exc:
            await transport.request_json(Operation.OPENALEX, {})

        assert exc.value.code == FailureCode.RESPONSE_TOO_LARGE


@pytest.mark.asyncio
async def test_total_deadline_cancels_slow_request():
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        transport = ProviderTransport(client, TestQuota())

        with pytest.raises(ProviderFailure) as exc:
            await transport.request_json(
                Operation.WEATHER,
                {},
                deadline=asyncio.get_running_loop().time() + 0.1,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
async def test_per_provider_concurrency_bounded():
    active = 0
    peak = 0

    async def handler(request):
        nonlocal active, peak

        active += 1
        peak = max(peak, active)

        try:
            await asyncio.sleep(0.02)
            return httpx.Response(200, json={})
        finally:
            active -= 1

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        transport = ProviderTransport(client, TestQuota())

        await asyncio.gather(*[
            transport.request_json(Operation.WEATHER, {})
            for _ in range(8)
        ])

        assert peak == 1


@pytest.mark.asyncio
async def test_unsafe_header_rejected():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unreachable)
    ) as client:
        transport = ProviderTransport(client, TestQuota())

        with pytest.raises(ValueError):
            await transport.request_json(
                Operation.WEATHER,
                {},
                headers={"Host": "untrusted.example"},
            )
