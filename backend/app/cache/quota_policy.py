from dataclasses import dataclass
from types import MappingProxyType

from app.integrations.endpoints import ENDPOINTS


QUOTA_WINDOW_MS = 86_400_000


@dataclass(frozen=True, slots=True)
class QuotaPolicy:
    min_spacing_ms: int
    max_attempts_per_day: int

    def __post_init__(self):
        if (
            type(self.min_spacing_ms) is not int
            or not 1 <= self.min_spacing_ms <= QUOTA_WINDOW_MS
        ):
            raise ValueError("Invalid provider request spacing")

        if (
            type(self.max_attempts_per_day) is not int
            or not 1 <= self.max_attempts_per_day <= 10_000
        ):
            raise ValueError("Invalid provider attempt ceiling")


QUOTA_POLICIES = MappingProxyType({
    "nominatim": QuotaPolicy(
        min_spacing_ms=1000,
        max_attempts_per_day=100,
    ),
    "open-meteo": QuotaPolicy(
        min_spacing_ms=1000,
        max_attempts_per_day=200,
    ),
    "frankfurter": QuotaPolicy(
        min_spacing_ms=250,
        max_attempts_per_day=100,
    ),
    "openalex": QuotaPolicy(
        min_spacing_ms=1000,
        max_attempts_per_day=50,
    ),
    "crossref": QuotaPolicy(
        min_spacing_ms=1000,
        max_attempts_per_day=100,
    ),
    "github": QuotaPolicy(
        min_spacing_ms=12000,
        max_attempts_per_day=50,
    ),
})


if set(QUOTA_POLICIES) != {
    endpoint.provider
    for endpoint in ENDPOINTS.values()
}:
    raise RuntimeError(
        "Provider quota policy coverage mismatch"
    )


def quota_key(provider: str) -> str:
    if (
        type(provider) is not str
        or provider not in QUOTA_POLICIES
    ):
        raise ValueError("Unsupported quota provider")

    return f"insightgrid:v1:quota:{provider}:attempts"
