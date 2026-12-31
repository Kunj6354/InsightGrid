import re

from pydantic import ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import LocationCandidate
from app.schemas.requests import LocationQuery


ATTRIBUTION = "\u00a9 OpenStreetMap contributors"


def positive_identifier(value):
    if isinstance(value, bool):
        raise ValueError("Invalid identifier")

    if isinstance(value, int) and value > 0:
        return str(value)

    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and len(value) <= 30
        and int(value) > 0
    ):
        return str(int(value))

    raise ValueError("Invalid identifier")


class NominatimAdapter:
    def __init__(
        self,
        transport: ProviderTransport,
        contact: str | None = None,
    ):
        self.transport = transport
        self.contact = contact

    def user_agent(self):
        if (
            not self.contact
            or len(self.contact) > 200
            or not re.fullmatch(
                r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
                self.contact,
            )
        ):
            raise ProviderFailure(FailureCode.UNAVAILABLE)

        return f"InsightGrid/1.0 ({self.contact})"

    async def search(
        self,
        query: LocationQuery,
        *,
        deadline: float | None = None,
    ) -> list[LocationCandidate]:
        params = {
            "q": query.q,
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": query.limit,
        }

        if query.country_code:
            params["countrycodes"] = query.country_code.lower()

        payload = await self.transport.request_json(
            Operation.LOCATION,
            params,
            deadline=deadline,
            headers={"User-Agent": self.user_agent()},
        )

        return self.normalize(payload, query)

    @staticmethod
    def normalize(
        payload,
        query: LocationQuery,
    ) -> list[LocationCandidate]:
        if not isinstance(payload, list) or len(payload) > query.limit:
            raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

        candidates = []
        identifiers = set()

        try:
            for item in payload:
                if not isinstance(item, dict):
                    raise ValueError("Invalid location item")

                name = item["display_name"]

                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or len(name) > 1000
                ):
                    raise ValueError("Invalid display name")

                osm_type = item.get("osm_type")

                if (
                    osm_type in {"node", "way", "relation"}
                    and item.get("osm_id") is not None
                ):
                    identifier = (
                        f"osm:{osm_type}:"
                        f"{positive_identifier(item['osm_id'])}"
                    )

                else:
                    identifier = (
                        "nominatim:"
                        + positive_identifier(item["place_id"])
                    )

                address = item.get("address", {})

                if not isinstance(address, dict):
                    raise ValueError("Invalid address")

                country = address.get("country")
                country_code = address.get("country_code")

                if country is not None and not isinstance(country, str):
                    raise ValueError("Invalid country")

                if country_code is not None:
                    if (
                        not isinstance(country_code, str)
                        or not re.fullmatch(r"[A-Za-z]{2}", country_code)
                    ):
                        raise ValueError("Invalid country code")

                    if (
                        query.country_code
                        and country_code.upper() != query.country_code
                    ):
                        raise ValueError("Unexpected country")

                lat = item["lat"]
                lon = item["lon"]

                for coordinate in (lat, lon):
                    if isinstance(coordinate, bool):
                        raise ValueError("Invalid coordinate")

                candidate = LocationCandidate(
                    identifier=identifier,
                    display_name=name.strip(),
                    country=country,
                    latitude=lat,
                    longitude=lon,
                    attribution=ATTRIBUTION,
                )

                if identifier not in identifiers:
                    candidates.append(candidate)
                    identifiers.add(identifier)

        except (
            KeyError,
            TypeError,
            ValueError,
            ValidationError,
        ):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None

        return candidates
