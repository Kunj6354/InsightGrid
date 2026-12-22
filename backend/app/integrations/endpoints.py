from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType


class Operation(str, Enum):
    LOCATION = "location"
    WEATHER = "weather"
    CURRENCY = "currency"
    CURRENCY_HISTORY = "currency_history"
    CURRENCY_CATALOG = "currency_catalog"
    OPENALEX = "openalex"
    CROSSREF = "crossref"
    GITHUB = "github"


@dataclass(frozen=True)
class Endpoint:
    provider: str
    url: str


ENDPOINTS = MappingProxyType({
    Operation.LOCATION: Endpoint(
        "nominatim",
        "https://nominatim.openstreetmap.org/search",
    ),
    Operation.WEATHER: Endpoint(
        "open-meteo",
        "https://api.open-meteo.com/v1/forecast",
    ),
    Operation.CURRENCY: Endpoint(
        "frankfurter",
        "https://api.frankfurter.dev/v2/rates",
    ),
    Operation.CURRENCY_HISTORY: Endpoint(
        "frankfurter",
        "https://api.frankfurter.dev/v2/rates",
    ),
    Operation.CURRENCY_CATALOG: Endpoint(
        "frankfurter",
        "https://api.frankfurter.dev/v2/currencies",
    ),
    Operation.OPENALEX: Endpoint(
        "openalex",
        "https://api.openalex.org/works",
    ),
    Operation.CROSSREF: Endpoint(
        "crossref",
        "https://api.crossref.org/works",
    ),
    Operation.GITHUB: Endpoint(
        "github",
        "https://api.github.com/search/repositories",
    ),
})
