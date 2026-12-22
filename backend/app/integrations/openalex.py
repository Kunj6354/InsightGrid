import re

from pydantic import SecretStr, ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.research_common import (
    citation_list,
    clean_text,
    doi_url,
    normalize_doi,
    optional_date,
    optional_year,
)
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import ResearchItem
from app.schemas.requests import ResearchQuery


ATTRIBUTION = "Scholarly metadata: OpenAlex (CC0)"
ATTRIBUTION_URL = "https://openalex.org/"


class OpenAlexAdapter:
    def __init__(
        self,
        transport: ProviderTransport,
        api_key: SecretStr | None = None,
    ):
        self.transport = transport
        self.api_key = api_key

    async def search(
        self,
        query: ResearchQuery,
        *,
        deadline: float | None = None,
    ) -> list[ResearchItem]:
        headers = {}

        if self.api_key:
            key = self.api_key.get_secret_value()

            if not re.fullmatch(r"[A-Za-z0-9._~-]{1,512}", key):
                raise ProviderFailure(FailureCode.UNAVAILABLE)

            headers["Authorization"] = f"Bearer {key}"

        payload = await self.transport.request_json(
            Operation.OPENALEX,
            {
                "search": query.q,
                "per-page": query.limit,
                "select": (
                    "id,doi,display_name,authorships,"
                    "publication_year,publication_date,"
                    "publication_date_precision,cited_by_count"
                ),
            },
            deadline=deadline,
            headers=headers,
        )

        return self.normalize(payload, query)

    @staticmethod
    def normalize(payload, query: ResearchQuery):
        try:
            if not isinstance(payload, dict):
                raise ValueError("Invalid OpenAlex response")

            results = payload["results"]

            if not isinstance(results, list) or len(results) > query.limit:
                raise ValueError("Invalid result collection")

            items = []

            for entry in results:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid work")

                identifier = entry["id"]

                if not isinstance(identifier, str) or not re.fullmatch(
                    r"https://openalex\.org/W[0-9]+",
                    identifier,
                ):
                    raise ValueError("Invalid OpenAlex identifier")

                doi = normalize_doi(entry.get("doi"))

                authorships = entry.get("authorships")

                if authorships is None:
                    authorships = []

                if not isinstance(authorships, list):
                    raise ValueError("Invalid authorships")

                authors = []

                for authorship in authorships:
                    if not isinstance(authorship, dict):
                        raise ValueError("Invalid authorship")

                    author = authorship.get("author")

                    if author is None:
                        continue

                    if not isinstance(author, dict):
                        raise ValueError("Invalid author")

                    name = author.get("display_name")

                    if name:
                        authors.append(clean_text(name, 300))

                year = optional_year(entry.get("publication_year"))
                precision = entry.get("publication_date_precision")
                publication_date = None

                if precision == "day":
                    publication_date = optional_date(
                        entry.get("publication_date")
                    )

                    if publication_date is None:
                        raise ValueError("Missing exact publication date")

                    if year is not None and publication_date.year != year:
                        raise ValueError("Conflicting publication date")

                    year = publication_date.year

                elif precision not in {None, "month", "year"}:
                    raise ValueError("Invalid date precision")

                links = [identifier]

                if doi:
                    links.append(doi_url(doi))

                items.append(
                    ResearchItem(
                        title=clean_text(entry["display_name"]),
                        authors=authors,
                        publication_year=year,
                        publication_date=publication_date,
                        doi=doi,
                        provider_ids={"openalex": identifier},
                        links=links,
                        citations=citation_list(
                            "openalex",
                            entry.get("cited_by_count"),
                        ),
                    )
                )

            return items

        except (KeyError, TypeError, ValueError, ValidationError):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None
