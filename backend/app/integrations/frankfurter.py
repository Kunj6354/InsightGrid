import math
import re
from datetime import date, datetime, timezone

from pydantic import ValidationError

from app.integrations.endpoints import Operation
from app.integrations.errors import FailureCode, ProviderFailure
from app.integrations.transport import ProviderTransport
from app.schemas.payloads import CurrencyRate
from app.schemas.requests import CurrencyHistoryQuery, CurrencyQuery


ATTRIBUTION = "Exchange reference rates: Frankfurter"
ATTRIBUTION_URL = "https://frankfurter.dev/"


class UnsupportedCurrencyError(ValueError):
    def __init__(self):
        super().__init__("One or more currencies are unsupported")


class FrankfurterAdapter:
    def __init__(self, transport: ProviderTransport):
        self.transport = transport

    async def supported_currencies(
        self,
        *,
        deadline: float | None = None,
    ) -> frozenset[str]:
        payload = await self.transport.request_json(
            Operation.CURRENCY_CATALOG,
            {},
            deadline=deadline,
        )

        return self.normalize_catalog(payload)

    @staticmethod
    def normalize_catalog(payload) -> frozenset[str]:
        if not isinstance(payload, list) or not payload:
            raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

        supported = set()

        try:
            for item in payload:
                if not isinstance(item, dict):
                    raise ValueError("Invalid currency item")

                code = item["iso_code"]
                asset_type = item["type"]
                name = item["name"]

                if not isinstance(code, str):
                    raise ValueError("Invalid currency code")

                if not isinstance(name, str) or not name.strip():
                    raise ValueError("Invalid currency name")

                if asset_type not in {"currency", "metal", "crypto"}:
                    raise ValueError("Unknown asset type")

                if (
                    asset_type == "currency"
                    and re.fullmatch(r"[A-Z]{3}", code)
                ):
                    supported.add(code)

            if not supported:
                raise ValueError("No supported currencies")

        except (KeyError, TypeError, ValueError):
            raise ProviderFailure(
                FailureCode.INVALID_PAYLOAD
            ) from None

        return frozenset(supported)

    @staticmethod
    def validate_supported(
        query: CurrencyQuery,
        supported: frozenset[str],
    ):
        if not supported:
            raise ProviderFailure(FailureCode.UNAVAILABLE)

        requested = {query.base, *query.quotes}

        if not requested.issubset(supported):
            raise UnsupportedCurrencyError()

    async def latest(
        self,
        query: CurrencyQuery,
        supported: frozenset[str],
        *,
        deadline: float | None = None,
    ) -> list[CurrencyRate]:
        self.validate_supported(query, supported)

        payload = await self.transport.request_json(
            Operation.CURRENCY,
            {
                "base": query.base,
                "quotes": ",".join(query.quotes),
            },
            deadline=deadline,
        )

        return self.normalize_rates(payload, query)

    async def history(
        self,
        query: CurrencyHistoryQuery,
        supported: frozenset[str],
        *,
        deadline: float | None = None,
    ) -> list[CurrencyRate]:
        self.validate_supported(query, supported)

        payload = await self.transport.request_json(
            Operation.CURRENCY_HISTORY,
            {
                "base": query.base,
                "quotes": ",".join(query.quotes),
                "from": query.from_date.isoformat(),
                "to": query.to_date.isoformat(),
            },
            deadline=deadline,
        )

        return self.normalize_rates(payload, query)

    @staticmethod
    def normalize_rates(
        payload,
        query: CurrencyQuery,
    ) -> list[CurrencyRate]:
        if not isinstance(payload, list):
            raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

        historical = isinstance(query, CurrencyHistoryQuery)

        maximum = len(query.quotes)

        if historical:
            maximum *= (
                query.to_date - query.from_date
            ).days + 1

        if len(payload) > maximum:
            raise ProviderFailure(FailureCode.INVALID_PAYLOAD)

        rates = []
        seen = set()
        today = datetime.now(timezone.utc).date()

        try:
            for item in payload:
                if not isinstance(item, dict):
                    raise ValueError("Invalid rate row")

                base = item["base"]
                quote = item["quote"]
                value = item["rate"]
                raw_date = item["date"]

                if base != query.base:
                    raise ValueError("Unexpected base currency")

                if quote not in query.quotes:
                    raise ValueError("Unexpected quote currency")

                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value <= 0
                ):
                    raise ValueError("Invalid rate")

                if not isinstance(raw_date, str):
                    raise ValueError("Invalid effective date")

                effective_date = date.fromisoformat(raw_date)

                if effective_date.isoformat() != raw_date:
                    raise ValueError("Non-standard date format")

                if effective_date > today:
                    raise ValueError("Future observation date")

                if historical:
                    if not (
                        query.from_date
                        <= effective_date
                        <= query.to_date
                    ):
                        raise ValueError("Rate outside requested dates")

                    key = (quote, effective_date)

                else:
                    key = quote

                if key in seen:
                    raise ValueError("Duplicate rate observation")

                seen.add(key)

                rates.append(
                    CurrencyRate(
                        base=base,
                        quote=quote,
                        rate=value,
                        effective_date=effective_date,
                    )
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

        return sorted(
            rates,
            key=lambda row: (row.quote, row.effective_date),
        )
