from dataclasses import dataclass
from types import MappingProxyType

from app.integrations.endpoints import Operation


@dataclass(frozen=True, slots=True)
class CachePolicy:
    fresh_seconds: int
    max_age_seconds: int

    def __post_init__(self):
        if not 0 < self.fresh_seconds <= self.max_age_seconds:
            raise ValueError("Invalid cache lifetime")


_POLICIES = MappingProxyType({
    Operation.LOCATION: CachePolicy(
        fresh_seconds=86400,
        max_age_seconds=604800,
    ),
    Operation.WEATHER: CachePolicy(
        fresh_seconds=900,
        max_age_seconds=7200,
    ),
    Operation.CURRENCY: CachePolicy(
        fresh_seconds=14400,
        max_age_seconds=86400,
    ),
    Operation.CURRENCY_HISTORY: CachePolicy(
        fresh_seconds=14400,
        max_age_seconds=86400,
    ),
    Operation.CURRENCY_CATALOG: CachePolicy(
        fresh_seconds=14400,
        max_age_seconds=86400,
    ),
    Operation.OPENALEX: CachePolicy(
        fresh_seconds=43200,
        max_age_seconds=172800,
    ),
    Operation.CROSSREF: CachePolicy(
        fresh_seconds=43200,
        max_age_seconds=172800,
    ),
    Operation.GITHUB: CachePolicy(
        fresh_seconds=2700,
        max_age_seconds=14400,
    ),
})


def policy_for(operation: Operation) -> CachePolicy:
    if not isinstance(operation, Operation):
        raise ValueError("Unsupported cache operation")

    return _POLICIES[operation]
