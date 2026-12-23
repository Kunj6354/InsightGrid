import asyncio
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

import httpx

from app.cache.store import utc_now
from app.config.settings import Settings
from app.integrations.endpoints import ENDPOINTS, Operation as Op


def configuration(**kwargs):
    return Settings(
        _env_file=None, app_env="test", providers_enabled=True,
        nominatim_contact="fixture@example.invalid", max_provider_attempts=1,
        openalex_api_key=None, github_token=None, crossref_mailto=None,
        **kwargs,
    )


def fixture(path):
    return json.loads((Path(__file__).parent / "fixtures" / path).read_bytes())


class Providers:
    def __init__(self):
        rates = fixture("frankfurter/responses.json")
        github = fixture("github/search_success.json")
        for item in github["items"]:
            for key in ("created_at", "updated_at", "pushed_at"):
                item[key] = (utc_now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.data = {
            Op.LOCATION: fixture("nominatim/search_success.json")[:1],
            Op.WEATHER: fixture("open_meteo/forecast_success.json"),
            Op.CURRENCY_CATALOG: rates["catalog"],
            Op.CURRENCY: rates["latest"],
            Op.CURRENCY_HISTORY: rates["history"],
            Op.OPENALEX: fixture("research/openalex.json"),
            Op.CROSSREF: fixture("research/crossref.json"),
            Op.GITHUB: github,
        }
        self.calls = Counter()
        self.fail = {}
        self.slow = set()
        self.cancelled = set()

    async def __call__(self, request):
        op = next(key for key, endpoint in ENDPOINTS.items()
                  if endpoint.url == str(request.url).split("?")[0])
        if op == Op.CURRENCY and "from" in request.url.params:
            op = Op.CURRENCY_HISTORY
        self.calls[op] += 1
        if op in self.slow:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                self.cancelled.add(op)
                raise
        if op in self.fail:
            return httpx.Response(self.fail[op], text="private upstream details")
        return httpx.Response(200, json=self.data[op])
