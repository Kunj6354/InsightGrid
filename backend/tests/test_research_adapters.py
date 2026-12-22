import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.integrations.crossref import CrossrefAdapter
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.openalex import OpenAlexAdapter
from app.integrations.research_common import (
    doi_url,
    merge_research_items,
    normalize_doi,
)
from app.integrations.transport import ProviderTransport
from app.schemas.requests import ResearchQuery


FIXTURES = Path(__file__).parent / "fixtures" / "research"
QUERY = ResearchQuery(q="machine learning")


def fixture(name):
    return json.loads(
        (FIXTURES / name).read_text(encoding="utf-8")
    )


class FixtureQuota:
    async def reserve(self, provider, deadline):
        assert provider in {"openalex", "crossref"}
        return True


@pytest.mark.parametrize(
    "value,expected",
    [
        ("10.99999/ABC", "10.99999/abc"),
        ("https://doi.org/10.99999/ABC", "10.99999/abc"),
        ("doi:10.99999/ABC", "10.99999/abc"),
        (None, None),
    ],
)
def test_doi_normalization(value, expected):
    assert normalize_doi(value) == expected


@pytest.mark.parametrize(
    "value",
    ["invalid", "https://untrusted.example/test", "10.99999/a b"],
)
def test_invalid_doi_rejected(value):
    with pytest.raises(ValueError):
        normalize_doi(value)


def test_doi_link_escaped():
    assert doi_url("10.99999/a#b") == (
        "https://doi.org/10.99999/a%23b"
    )


def test_openalex_metadata():
    results = OpenAlexAdapter.normalize(fixture("openalex.json"), QUERY)

    assert len(results) == 2
    assert results[0].doi == "10.99999/synthetic-001"
    assert results[0].citations[0].count == 15
    assert results[0].publication_year == 2025
    assert results[0].publication_date is None
    assert results[1].doi is None
    assert results[1].citations == []


def test_openalex_exact_publication_date():
    payload = fixture("openalex.json")
    payload["results"][0]["publication_date_precision"] = "day"

    result = OpenAlexAdapter.normalize(payload, QUERY)

    assert result[0].publication_date == date(2025, 1, 1)


def test_crossref_metadata():
    results = CrossrefAdapter.normalize(fixture("crossref.json"), QUERY)

    assert len(results) == 2
    assert results[0].authors == ["Example Researcher"]
    assert results[0].publication_date == date(2025, 3, 10)
    assert results[0].citations[0].count == 12
    assert results[1].publication_date is None
    assert results[1].publication_year == 2024
    assert results[1].citations[0].count == 0


def test_crossref_month_precision():
    payload = fixture("crossref.json")
    payload["message"]["items"][0]["published"] = {
        "date-parts": [[2025, 3]]
    }

    results = CrossrefAdapter.normalize(payload, QUERY)

    assert results[0].publication_year == 2025
    assert results[0].publication_date is None


def test_doi_merge_preserves_both_citation_sources():
    primary = OpenAlexAdapter.normalize(fixture("openalex.json"), QUERY)

    secondary = CrossrefAdapter.normalize(
        fixture("crossref.json"), QUERY
    )

    merged = merge_research_items(primary, secondary, 10)

    assert len(merged) == 3

    record = merged[0]

    assert record.doi == "10.99999/synthetic-001"
    assert set(record.provider_ids) == {"openalex", "crossref"}

    assert {
        citation.provider: citation.count
        for citation in record.citations
    } == {
        "openalex": 15,
        "crossref": 12,
    }

    assert record.publication_date == date(2025, 3, 10)


def test_results_without_doi_not_merged_by_title():
    primary = OpenAlexAdapter.normalize(fixture("openalex.json"), QUERY)

    records = merge_research_items(
        [primary[1]],
        [primary[1]],
        10,
    )

    assert len(records) == 2


def test_merge_respects_limit():
    primary = OpenAlexAdapter.normalize(fixture("openalex.json"), QUERY)

    secondary = CrossrefAdapter.normalize(
        fixture("crossref.json"), QUERY
    )

    results = merge_research_items(primary, secondary, 1)

    assert len(results) == 1
    assert len(results[0].citations) == 2


@pytest.mark.parametrize("value", [-1, True, "12"])
def test_invalid_openalex_citations(value):
    payload = fixture("openalex.json")
    payload["results"][0]["cited_by_count"] = value

    with pytest.raises(ProviderFailure):
        OpenAlexAdapter.normalize(payload, QUERY)


@pytest.mark.parametrize("value", [-1, True, "12"])
def test_invalid_crossref_citations(value):
    payload = fixture("crossref.json")
    payload["message"]["items"][0]["is-referenced-by-count"] = value

    with pytest.raises(ProviderFailure):
        CrossrefAdapter.normalize(payload, QUERY)


@pytest.mark.parametrize("payload", [None, {}, {"results": None}])
def test_invalid_openalex_collection(payload):
    with pytest.raises(ProviderFailure):
        OpenAlexAdapter.normalize(payload, QUERY)


@pytest.mark.parametrize("payload", [None, {}, {"status": "failed"}])
def test_invalid_crossref_collection(payload):
    with pytest.raises(ProviderFailure):
        CrossrefAdapter.normalize(payload, QUERY)


def test_empty_results():
    assert OpenAlexAdapter.normalize(
        {"results": []}, QUERY
    ) == []

    assert CrossrefAdapter.normalize(
        {"status": "ok", "message": {"items": []}}, QUERY
    ) == []


@pytest.mark.asyncio
async def test_openalex_request_and_bearer_header():
    def handler(request):
        assert request.url.host == "api.openalex.org"
        assert request.url.path == "/works"
        assert request.url.params["search"] == QUERY.q
        assert request.url.params["per-page"] == "10"

        assert request.headers["Authorization"] == (
            "Bearer synthetic-test-key"
        )

        assert "api_key" not in request.url.params

        return httpx.Response(200, json=fixture("openalex.json"))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = OpenAlexAdapter(
            ProviderTransport(client, FixtureQuota()),
            SecretStr("synthetic-test-key"),
        )

        assert len(await adapter.search(QUERY)) == 2


@pytest.mark.asyncio
async def test_crossref_request_and_contact():
    def handler(request):
        assert request.url.host == "api.crossref.org"
        assert request.url.params["query.bibliographic"] == QUERY.q
        assert request.url.params["rows"] == "10"
        assert request.url.params["mailto"] == "test@example.invalid"

        return httpx.Response(200, json=fixture("crossref.json"))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = CrossrefAdapter(
            ProviderTransport(client, FixtureQuota()),
            "test@example.invalid",
        )

        assert len(await adapter.search(QUERY)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_class", [
    OpenAlexAdapter,
    CrossrefAdapter,
])
async def test_rate_limit_propagated(adapter_class):
    def handler(request):
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = adapter_class(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(QUERY)

        assert exc.value.code == FailureCode.RATE_LIMITED


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_class", [
    OpenAlexAdapter,
    CrossrefAdapter,
])
async def test_timeout_propagated(adapter_class):
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = adapter_class(
            ProviderTransport(client, FixtureQuota())
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(
                QUERY,
                deadline=asyncio.get_running_loop().time() + 0.1,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_class", [
    OpenAlexAdapter,
    CrossrefAdapter,
])
async def test_default_quota_blocks_requests(adapter_class):
    def handler(request):
        raise AssertionError("Unexpected HTTP call")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = adapter_class(ProviderTransport(client))

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(QUERY)

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
