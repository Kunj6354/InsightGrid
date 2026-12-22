import re
from datetime import date

from pydantic import ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.research_common import (
    citation_list,
    clean_text,
    doi_url,
    normalize_doi,
    optional_year,
)
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import ResearchItem
from app.schemas.requests import ResearchQuery


ATTRIBUTION = "Scholarly metadata: Crossref"
ATTRIBUTION_URL = "https://www.crossref.org/"


def publication_details(entry):
    raw = entry.get("published")

    if raw is None:
        raw = entry.get("issued")

    if raw is None:
        return None, None

    if not isinstance(raw, dict):
        raise ValueError("Invalid date metadata")

    parts = raw["date-parts"]

    if not isinstance(parts, list) or not parts:
        raise ValueError("Invalid date parts")

    first = parts[0]

    if not isinstance(first, list) or not 1 <= len(first) <= 3:
        raise ValueError("Invalid publication date")

    if any(type(part) is not int for part in first):
        raise ValueError("Invalid publication date values")

    year = optional_year(first[0])

    if len(first) == 1:
        return year, None

    if len(first) == 2:
        # Validate month without inventing an exact publication day.
        if not 1 <= first[1] <= 12:
            raise ValueError("Invalid publication month")
        return year, None

    return year, date(*first)


class CrossrefAdapter:
    def __init__(
        self,
        transport: ProviderTransport,
        mailto: str | None = None,
    ):
        self.transport = transport
        self.mailto = mailto

    async def search(
        self,
        query: ResearchQuery,
        *,
        deadline: float | None = None,
    ) -> list[ResearchItem]:
        params = {
            "query.bibliographic": query.q,
            "rows": query.limit,
            "select": (
                "DOI,title,author,published,"
                "issued,is-referenced-by-count"
            ),
        }

        if self.mailto:
            if len(self.mailto) > 200 or not re.fullmatch(
                r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
                self.mailto,
            ):
                raise ProviderFailure(FailureCode.UNAVAILABLE)

            params["mailto"] = self.mailto

        payload = await self.transport.request_json(
            Operation.CROSSREF,
            params,
            deadline=deadline,
            headers={"User-Agent": "InsightGrid/0.1"},
        )

        return self.normalize(payload, query)

    @staticmethod
    def normalize(payload, query: ResearchQuery):
        try:
            if not isinstance(payload, dict) or payload.get("status") != "ok":
                raise ValueError("Invalid Crossref response")

            message = payload["message"]

            if not isinstance(message, dict):
                raise ValueError("Invalid Crossref message")

            results = message["items"]

            if not isinstance(results, list) or len(results) > query.limit:
                raise ValueError("Invalid result collection")

            items = []

            for entry in results:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid work")

                doi = normalize_doi(entry["DOI"])

                if doi is None:
                    raise ValueError("Missing Crossref DOI")

                titles = entry["title"]

                if not isinstance(titles, list) or not titles:
                    raise ValueError("Missing work title")

                authors = []
                source_authors = entry.get("author")

                if source_authors is None:
                    source_authors = []

                if not isinstance(source_authors, list):
                    raise ValueError("Invalid author collection")

                for author in source_authors:
                    if not isinstance(author, dict):
                        raise ValueError("Invalid author")

                    name = author.get("name")

                    if not name:
                        parts = []

                        for field in ("given", "family"):
                            value = author.get(field)

                            if value:
                                parts.append(clean_text(value, 300))

                        name = " ".join(parts)

                    if name:
                        authors.append(clean_text(name, 600))

                year, publication_date = publication_details(entry)

                items.append(
                    ResearchItem(
                        title=clean_text(titles[0]),
                        authors=authors,
                        publication_year=year,
                        publication_date=publication_date,
                        doi=doi,
                        provider_ids={"crossref": doi},
                        links=[doi_url(doi)],
                        citations=citation_list(
                            "crossref",
                            entry.get("is-referenced-by-count"),
                        ),
                    )
                )

            return items

        except (KeyError, TypeError, ValueError, ValidationError):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None
