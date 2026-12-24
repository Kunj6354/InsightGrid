# InsightGrid

A local, non-commercial multi-source intelligence dashboard. V1 is under development; the seven backend data routes are implemented and provider access defaults to disabled.

## Baseline

- Backend: Python 3.12, FastAPI, async HTTPX and Pydantic.
- Frontend: React, TypeScript and Vite.
- Cache: Redis; deployment: Docker Compose; no permanent database.
- Six providers: Nominatim, Open-Meteo, Frankfurter, OpenAlex, Crossref and GitHub.

Read [V1 scope](docs/V1_SCOPE.md), [architecture](docs/V1_ARCHITECTURE.md), [API contracts](docs/V1_API_CONTRACTS.md), [provider policy](docs/V1_PROVIDER_POLICY.md) and [acceptance](docs/V1_ACCEPTANCE.md) before implementation. The original PRD, SDD and LLD are maintained outside this repository.

Local ports are provisionally 5178 (frontend), 8088 (backend), and 6382 (Redis only if a host mapping is needed). Do not reuse or stop unrelated services.

## Backend through IG-V1-06

From `backend` with the pinned Python 3.12 environment, run
`.venv\Scripts\python.exe -m app`. Use a dedicated Redis instance at
`REDIS_URL`. Liveness checks the process and readiness checks Redis.
With `PROVIDERS_ENABLED=false` valid data requests return 503.
Explicitly enable providers only for intended live use after reviewing
[provider policy](docs/V1_PROVIDER_POLICY.md) and configuring a genuine
`NOMINATIM_CONTACT`. Keep credentials out of source control.

The single-instance server allows 120 versioned requests per client address
per rolling minute by default (`CLIENT_REQUESTS_PER_MINUTE`). HTTP 429
includes Retry-After in seconds. Redis coordinates outbound quotas separately.
Standalone requests have an 8 s budget and dashboards share 2.5 s across
modules. Check each module's status even on HTTP 200. Submit city searches
explicitly and send the selected lat/lon pair to resolve ambiguity.

Run `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q` for offline
regression (419 tests). See [adapter](docs/V1_PROVIDER_ADAPTERS.md),
[Redis](docs/V1_REDIS_ACCEPTANCE.md) and [service acceptance](docs/V1_SERVICE_ACCEPTANCE.md)
for evidence and limitations.

## React dashboard through IG-V1-07

With Node 22 and npm 10, run `npm ci` in `frontend` for a new checkout.
Start the backend as above, then run `npm run dev` in `frontend` and open
[InsightGrid](http://127.0.0.1:5178). Vite proxies /api to 127.0.0.1:8088.
Provider access stays disabled by default. The UI displays unavailable
states until the backend has authorized provider access and working Redis.

Submit a city with an optional two-letter country code and choose among
matches. Enter three-letter currencies with comma-separated quotes.
Use Plot rates for dated observations and Search papers for a new topic.
Refresh all retains submitted selections. GitHub discovery ranks recent
repositories by total stars.

Run `npm run typecheck`, `npm test`, `npm run build` and `npm run e2e`.
Stop the dev server first so the browser suite can own port 5178.
See [frontend acceptance](docs/V1_FRONTEND_ACCEPTANCE.md) for Chromium
configuration, screenshot paths and controlled browser measurements.

Next is IG-V1-08 isolated Compose deployment. Live provider checks,
full browser qualification, attribution review and release remain pending.

No license or public distribution grant is established by this baseline.
