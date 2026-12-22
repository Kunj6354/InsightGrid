import re

from datetime import date
from urllib.parse import quote, unquote

from app.schemas.payloads import ResearchCitation, ResearchItem


def clean_text(value, maximum=2000):
    if not isinstance(value, str):
        raise ValueError("Invalid text")

    value = value.strip()

    if not value or len(value) > maximum:
        raise ValueError("Invalid text length")

    return value


def normalize_doi(value):
    if value is None:
        return None

    value = clean_text(value, 1000)

    match = re.match(
        r"^https?://(?:dx\.)?doi\.org/",
        value,
        flags=re.IGNORECASE,
    )

    if match:
        value = unquote(value[match.end():])

    elif value.lower().startswith("doi:"):
        value = value[4:].strip()

    if not re.fullmatch(
        r"10\.[0-9]{4,9}/[^\s\x00-\x1f\x7f]+",
        value,
    ):
        raise ValueError("Invalid DOI")

    return value.lower()


def doi_url(doi):
    return "https://doi.org/" + quote(doi, safe="/")


def optional_year(value):
    if value is None:
        return None

    if type(value) is not int or not 1 <= value <= 9999:
        raise ValueError("Invalid publication year")

    return value


def optional_date(value):
    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError("Invalid publication date")

    result = date.fromisoformat(value)

    if result.isoformat() != value:
        raise ValueError("Invalid publication date format")

    return result


def citation_list(provider, value):
    if value is None:
        return []

    if type(value) is not int or value < 0:
        raise ValueError("Invalid citation count")

    return [
        ResearchCitation(
            provider=provider,
            count=value,
        )
    ]


def merge_research_items(
    primary: list[ResearchItem],
    secondary: list[ResearchItem],
    limit: int,
) -> list[ResearchItem]:
    if not 1 <= limit <= 20:
        raise ValueError("Invalid merge result limit")

    merged = []
    positions = {}

    for item in [*primary, *secondary]:
        key = ("doi", item.doi) if item.doi else None

        if key is None:
            if len(merged) < limit:
                merged.append(item)
            continue

        if key not in positions:
            if len(merged) < limit:
                positions[key] = len(merged)
                merged.append(item)

            continue

        index = positions[key]
        original = merged[index]

        ids = dict(original.provider_ids)

        for provider, identifier in item.provider_ids.items():
            ids.setdefault(provider, identifier)

        counts = {
            citation.provider: citation
            for citation in original.citations
        }

        for citation in item.citations:
            counts.setdefault(citation.provider, citation)

        year = (
            original.publication_year
            if original.publication_year is not None
            else item.publication_year
        )

        publication_date = original.publication_date

        if publication_date is None and item.publication_date:
            if year is None or item.publication_date.year == year:
                publication_date = item.publication_date

        links = list(dict.fromkeys([
            *original.links,
            *item.links,
        ]))

        merged[index] = ResearchItem(
            title=original.title,
            authors=original.authors or item.authors,
            publication_year=year,
            publication_date=publication_date,
            doi=original.doi,
            provider_ids=ids,
            links=links,
            citations=list(counts.values()),
        )

    return merged
