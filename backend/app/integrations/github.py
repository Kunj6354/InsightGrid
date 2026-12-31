import re
from datetime import datetime, timedelta, timezone

from pydantic import SecretStr, ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import GitHubData, GitHubRepository
from app.schemas.requests import GitHubQuery


ATTRIBUTION = "Repository metadata: GitHub REST API"
ATTRIBUTION_URL = "https://github.com/"

API_VERSION = "2026-03-10"


def utc_datetime(value):
    if not isinstance(value, str):
        raise ValueError("Invalid repository timestamp")

    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.tzinfo is None:
        raise ValueError("Timezone required")

    return parsed.astimezone(timezone.utc)


def optional_datetime(value):
    if value is None:
        return None

    return utc_datetime(value)


def nonnegative_integer(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid repository count")

    return value


def optional_text(value, maximum):
    if value is None:
        return None

    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("Invalid repository metadata")

    return value


def validate_full_name(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}",
        value,
    ):
        raise ValueError("Invalid repository name")

    if value.split("/", 1)[1] in {".", ".."}:
        raise ValueError("Invalid repository path")

    return value


class GitHubAdapter:
    def __init__(
        self,
        transport: ProviderTransport,
        token: SecretStr | None = None,
    ):
        self.transport = transport
        self.token = token

    async def trending(
        self,
        query: GitHubQuery,
        *,
        deadline: float | None = None,
        now: datetime | None = None,
    ) -> GitHubData:
        now = now or datetime.now(timezone.utc)

        if now.tzinfo is None:
            raise ValueError("Timezone-aware clock required")

        now = now.astimezone(timezone.utc)
        cutoff = now - timedelta(days=30)

        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "InsightGrid/1.0",
            "X-GitHub-Api-Version": API_VERSION,
        }

        if self.token:
            token = self.token.get_secret_value()

            if not re.fullmatch(
                r"[A-Za-z0-9._~-]{1,512}",
                token,
            ):
                raise ProviderFailure(FailureCode.UNAVAILABLE)

            headers["Authorization"] = f"Bearer {token}"

        payload = await self.transport.request_json(
            Operation.GITHUB,
            {
                "q": (
                    f"created:>={cutoff.date().isoformat()} "
                    "stars:>10 is:public archived:false"
                ),
                "sort": "stars",
                "order": "desc",
                "per_page": query.limit,
                "page": 1,
            },
            deadline=deadline,
            headers=headers,
        )

        return self.normalize(payload, query, now=now)

    @staticmethod
    def normalize(
        payload,
        query: GitHubQuery,
        *,
        now: datetime,
    ) -> GitHubData:
        try:
            if now.tzinfo is None:
                raise ValueError("Timezone-aware clock required")

            now = now.astimezone(timezone.utc)
            cutoff = now - timedelta(days=30)

            if not isinstance(payload, dict):
                raise ValueError("Invalid search response")

            incomplete = payload["incomplete_results"]
            total_count = nonnegative_integer(payload["total_count"])

            if type(incomplete) is not bool:
                raise ValueError("Invalid incomplete-results flag")

            items = payload["items"]

            if (
                not isinstance(items, list)
                or len(items) > query.limit
                or total_count < len(items)
            ):
                raise ValueError("Invalid repository collection")

            repositories = []
            seen = set()

            for entry in items:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid repository record")

                for field in ("private", "fork", "archived"):
                    if type(entry.get(field)) is not bool:
                        raise ValueError("Invalid repository visibility")

                # Apply eligibility checks before exposing metadata.
                if (
                    entry["private"]
                    or entry["fork"]
                    or entry["archived"]
                    or entry.get("visibility", "public") != "public"
                ):
                    incomplete = True
                    continue

                created = utc_datetime(entry["created_at"])
                stars = nonnegative_integer(entry["stargazers_count"])

                if (
                    created < cutoff
                    or created > now
                    or stars <= 10
                ):
                    incomplete = True
                    continue

                full_name = validate_full_name(entry["full_name"])
                key = full_name.lower()

                if key in seen:
                    incomplete = True
                    continue

                seen.add(key)

                repositories.append(
                    GitHubRepository(
                        full_name=full_name,
                        url=f"https://github.com/{full_name}",
                        description=optional_text(
                            entry.get("description"), 2000
                        ),
                        language=optional_text(
                            entry.get("language"), 200
                        ),
                        stars=stars,
                        forks=nonnegative_integer(
                            entry["forks_count"]
                        ),
                        created_at=created,
                        updated_at=optional_datetime(
                            entry.get("updated_at")
                        ),
                        pushed_at=optional_datetime(
                            entry.get("pushed_at")
                        ),
                    )
                )

            repositories.sort(
                key=lambda item: (
                    -item.stars,
                    item.full_name.lower(),
                )
            )

            return GitHubData(
                repositories=repositories,
                incomplete_results=incomplete,
            )

        except (
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
            ValidationError,
        ):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None
