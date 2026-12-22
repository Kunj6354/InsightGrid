import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.github import GitHubAdapter
from app.integrations.transport import ProviderTransport
from app.schemas.requests import GitHubQuery


FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "github"
    / "search_success.json"
)

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


class FixtureQuota:
    async def reserve(self, provider, deadline):
        assert provider == "github"
        return True


def fixture_data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_repository_search_request():
    def handler(request):
        assert request.url.host == "api.github.com"
        assert request.url.path == "/search/repositories"

        params = request.url.params

        assert "created:>=2026-11-22" in params["q"]
        assert "stars:>10" in params["q"]
        assert "is:public" in params["q"]
        assert "archived:false" in params["q"]
        assert params["sort"] == "stars"
        assert params["order"] == "desc"
        assert params["per_page"] == "10"

        assert request.headers["X-GitHub-Api-Version"] == "2026-03-10"

        return httpx.Response(200, json=fixture_data())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        result = await adapter.trending(GitHubQuery(), now=NOW)

        assert len(result.repositories) == 2
        assert result.repositories[0].stars == 300
        assert result.repositories[1].stars == 150
        assert result.ranking == "total_stars_desc"


def test_canonical_repository_links():
    result = GitHubAdapter.normalize(
        fixture_data(),
        GitHubQuery(),
        now=NOW,
    )

    assert str(result.repositories[0].url) == (
        "https://github.com/synthetic-owner/example-typescript"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("private", True),
        ("fork", True),
        ("archived", True),
        ("visibility", "internal"),
        ("stargazers_count", 10),
        ("created_at", "2026-11-22T11:59:59Z"),
        ("created_at", "2026-12-23T00:00:00Z"),
    ],
)
def test_ineligible_repositories_excluded(field, value):
    payload = fixture_data()
    payload["items"][0][field] = value

    result = GitHubAdapter.normalize(
        payload,
        GitHubQuery(),
        now=NOW,
    )

    assert len(result.repositories) == 1
    assert result.incomplete_results is True


def test_exact_thirty_day_boundary():
    payload = fixture_data()

    payload["items"][0]["created_at"] = "2026-11-22T12:00:00Z"

    result = GitHubAdapter.normalize(
        payload,
        GitHubQuery(),
        now=NOW,
    )

    assert len(result.repositories) == 2


def test_incomplete_provider_flag_preserved():
    payload = fixture_data()
    payload["incomplete_results"] = True

    result = GitHubAdapter.normalize(
        payload,
        GitHubQuery(),
        now=NOW,
    )

    assert result.incomplete_results is True


def test_empty_results_preserved():
    result = GitHubAdapter.normalize(
        {
            "total_count": 0,
            "incomplete_results": False,
            "items": [],
        },
        GitHubQuery(),
        now=NOW,
    )

    assert result.repositories == []
    assert result.incomplete_results is False


def test_duplicate_repositories_removed():
    payload = fixture_data()
    payload["items"][1] = payload["items"][0]

    result = GitHubAdapter.normalize(
        payload,
        GitHubQuery(),
        now=NOW,
    )

    assert len(result.repositories) == 1
    assert result.incomplete_results is True


@pytest.mark.parametrize(
    "field,value",
    [
        ("private", "false"),
        ("forks_count", -1),
        ("stargazers_count", True),
        ("created_at", "invalid"),
        ("created_at", "2026-12-10T10:00:00"),
        ("full_name", "../invalid"),
        ("full_name", "synthetic-owner/.."),
        ("full_name", "https://untrusted.example"),
    ],
)
def test_malformed_repository_rejected(field, value):
    payload = fixture_data()
    payload["items"][0][field] = value

    with pytest.raises(ProviderFailure) as exc:
        GitHubAdapter.normalize(
            payload,
            GitHubQuery(),
            now=NOW,
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.asyncio
async def test_optional_token_sent_in_header():
    def handler(request):
        assert request.headers["Authorization"] == (
            "Bearer synthetic-token"
        )

        assert "synthetic-token" not in str(request.url)

        return httpx.Response(200, json=fixture_data())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(
            ProviderTransport(client, FixtureQuota()),
            SecretStr("synthetic-token"),
        )

        await adapter.trending(GitHubQuery(), now=NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 429])
async def test_github_rate_limits_not_retried(status):
    calls = []

    def handler(request):
        calls.append(request)

        return httpx.Response(
            status,
            headers={
                "X-RateLimit-Remaining": "0",
                "Retry-After": "60",
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.trending(GitHubQuery(), now=NOW)

        assert exc.value.code == FailureCode.RATE_LIMITED
        assert exc.value.retryable is False
        assert len(calls) == 1


@pytest.mark.asyncio
async def test_github_primary_reset_header():
    reset = int(datetime.now(timezone.utc).timestamp()) + 120

    def handler(request):
        return httpx.Response(
            403,
            headers={
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset),
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.trending(GitHubQuery(), now=NOW)

        assert exc.value.code == FailureCode.RATE_LIMITED
        assert exc.value.retry_after >= 100


@pytest.mark.asyncio
async def test_timeout_propagated():
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.trending(
                GitHubQuery(),
                now=NOW,
                deadline=asyncio.get_running_loop().time() + 0.1,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
async def test_default_quota_blocks_request():
    def handler(request):
        raise AssertionError("Unexpected outbound request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = GitHubAdapter(ProviderTransport(client))

        with pytest.raises(ProviderFailure) as exc:
            await adapter.trending(GitHubQuery(), now=NOW)

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
