import hashlib
import json
from types import MappingProxyType

from app.integrations.endpoints import ENDPOINTS, Operation

from app.schemas.requests import (
    CurrencyHistoryQuery,
    CurrencyQuery,
    GitHubQuery,
    LocationQuery,
    ResearchQuery,
    WeatherQuery,
)


CACHE_SCHEMA_VERSION = 1
CACHE_NAMESPACE = "insightgrid:v1:cache"


_QUERY_TYPES = MappingProxyType({
    Operation.LOCATION: LocationQuery,
    Operation.WEATHER: WeatherQuery,
    Operation.CURRENCY: CurrencyQuery,
    Operation.CURRENCY_HISTORY: CurrencyHistoryQuery,
    Operation.CURRENCY_CATALOG: type(None),
    Operation.OPENALEX: ResearchQuery,
    Operation.CROSSREF: ResearchQuery,
    Operation.GITHUB: GitHubQuery,
})


def build_cache_key(operation: Operation, query=None) -> str:
    if not isinstance(operation, Operation):
        raise ValueError("Unsupported cache operation")

    expected = _QUERY_TYPES[operation]

    if type(query) is not expected:
        raise ValueError("Incorrect cache request type")

    if query is None:
        parameters = {}

    else:
        validated = expected.model_validate(
            query.model_dump(mode="python")
        )

        parameters = validated.model_dump(
            mode="json",
            by_alias=False,
            exclude_none=False,
        )

    if operation in {
        Operation.CURRENCY,
        Operation.CURRENCY_HISTORY,
    }:
        parameters["quotes"] = sorted(
            parameters["quotes"]
        )

    if operation == Operation.WEATHER:
        for field in ("lat", "lon"):
            if parameters[field] == 0:
                parameters[field] = 0.0

    provider = ENDPOINTS[operation].provider

    canonical = json.dumps(
        {
            "schema_version": CACHE_SCHEMA_VERSION,
            "provider": provider,
            "operation": operation.value,
            "parameters": parameters,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")

    digest = hashlib.sha256(canonical).hexdigest()

    return (
        f"{CACHE_NAMESPACE}:"
        f"{provider}:{operation.value}:{digest}"
    )
