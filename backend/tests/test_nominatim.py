import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.nominatim import NominatimAdapter, ATTRIBUTION
from app.integrations.transport import ProviderTransport
from app.schemas.requests import LocationQuery


FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "nominatim"
    / "search_success.json"
)

CONTACT = "test@example.invalid"


class FixtureQuota:
    async def reserve(self, provider, deadline):
        assert provider == "nominatim"
        return True


def fixture_data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_location_search_success():
    def handler(request):
        assert request.url.host == "nominatim.openstreetmap.org"
        assert request.url.path == "/search"
        assert request.url.params["q"] == "Vadodara"
        assert request.url.params["format"] == "jsonv2"
        assert request.url.params["addressdetails"] == "1"
        assert request.url.params["countrycodes"] == "in"
        assert request.url.params["limit"] == "5"
        assert request.headers["user-agent"] == (
            f"InsightGrid/1.0 ({CONTACT})"
        )

        return httpx.Response(200, json=fixture_data())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = NominatimAdapter(
            ProviderTransport(client, FixtureQuota()),
            CONTACT,
        )

        results = await adapter.search(
            LocationQuery(q="Vadodara", country_code="IN")
        )

        assert len(results) == 2
        assert results[0].country == "India"
        assert results[0].latitude == 22.3
        assert results[0].longitude == 73.2
        assert results[0].identifier == "osm:relation:200001"
        assert results[0].attribution == ATTRIBUTION


def test_ambiguous_results_are_preserved():
    results = NominatimAdapter.normalize(
        fixture_data(),
        LocationQuery(q="Vadodara"),
    )

    assert len(results) == 2
    assert results[0].identifier != results[1].identifier


def test_empty_payload():
    assert NominatimAdapter.normalize(
        [],
        LocationQuery(q="unknown"),
    ) == []


def test_duplicate_candidates_removed():
    entry = fixture_data()[0]

    results = NominatimAdapter.normalize(
        [entry, entry],
        LocationQuery(q="Vadodara"),
    )

    assert len(results) == 1


def test_osm_reference_fallback():
    entry = fixture_data()[0]

    entry.pop("osm_type")
    entry.pop("osm_id")

    results = NominatimAdapter.normalize(
        [entry],
        LocationQuery(q="Vadodara"),
    )

    assert results[0].identifier == "nominatim:100001"


@pytest.mark.parametrize("payload", [
    {},
    [None],
    [{"display_name": "Incomplete"}],
    [{"display_name": "", "lat": "22", "lon": "73"}],
])
def test_malformed_payload_rejected(payload):
    with pytest.raises(ProviderFailure) as exc:
        NominatimAdapter.normalize(
            payload,
            LocationQuery(q="Vadodara"),
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.parametrize(
    "field,value",
    [
        ("lat", "NaN"),
        ("lat", 91),
        ("lon", 181),
        ("lon", True),
        ("address", "invalid"),
        ("osm_id", False),
    ],
)
def test_invalid_location_values(field, value):
    entry = fixture_data()[0]
    entry[field] = value

    with pytest.raises(ProviderFailure) as exc:
        NominatimAdapter.normalize(
            [entry],
            LocationQuery(q="Vadodara"),
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


def test_country_mismatch_rejected():
    with pytest.raises(ProviderFailure) as exc:
        NominatimAdapter.normalize(
            fixture_data(),
            LocationQuery(q="Vadodara", country_code="US"),
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


def test_provider_result_limit_enforced():
    with pytest.raises(ProviderFailure) as exc:
        NominatimAdapter.normalize(
            fixture_data(),
            LocationQuery(q="Vadodara", limit=1),
        )

    assert exc.value.code == FailureCode.INVALID_PAYLOAD


@pytest.mark.asyncio
@pytest.mark.parametrize("contact", [
    None,
    "",
    "invalid",
    "bad\r\nInjected: header",
])
async def test_missing_or_invalid_contact_blocks_request(contact):
    def handler(request):
        raise AssertionError("Unexpected HTTP request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = NominatimAdapter(
            ProviderTransport(client, FixtureQuota()),
            contact,
        )

        with pytest.raises(ProviderFailure):
            await adapter.search(LocationQuery(q="Vadodara"))


@pytest.mark.asyncio
async def test_rate_limit_propagated_safely():
    def handler(request):
        return httpx.Response(
            429,
            headers={"Retry-After": "60"},
            content=b"private upstream details",
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = NominatimAdapter(
            ProviderTransport(client, FixtureQuota()),
            CONTACT,
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(LocationQuery(q="Vadodara"))

        assert exc.value.code == FailureCode.RATE_LIMITED
        assert "private upstream" not in str(exc.value)


@pytest.mark.asyncio
async def test_timeout_propagated_safely():
    async def handler(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = NominatimAdapter(
            ProviderTransport(client, FixtureQuota()),
            CONTACT,
        )

        deadline = asyncio.get_running_loop().time() + 0.1

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(
                LocationQuery(q="Vadodara"),
                deadline=deadline,
            )

        assert exc.value.code == FailureCode.TIMEOUT


@pytest.mark.asyncio
async def test_default_quota_blocks_nominatim():
    def handler(request):
        raise AssertionError("Unexpected outbound request")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        adapter = NominatimAdapter(
            ProviderTransport(client),
            CONTACT,
        )

        with pytest.raises(ProviderFailure) as exc:
            await adapter.search(LocationQuery(q="Vadodara"))

        assert exc.value.code == FailureCode.QUOTA_UNAVAILABLE
