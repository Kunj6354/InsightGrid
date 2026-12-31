# InsightGrid

A local, non-commercial multi-source intelligence dashboard normalizing public data across location, weather, currency, research, and GitHub discovery. V1 (`1.0.0`) implements all seven versioned backend routes, Redis-backed caching and quota controls, the React/TypeScript dashboard, and isolated Docker Compose deployment. Provider access defaults to disabled.

## Baseline

- **Backend:** Python 3.12, FastAPI, async HTTPX, and Pydantic.
- **Frontend:** React, TypeScript, and Vite (served via nginx in Compose).
- **Cache & Runtime:** Redis 7 and Docker Compose; no permanent database or user accounts.
- **Six providers:** Nominatim, Open-Meteo, Frankfurter v2, OpenAlex, Crossref, and GitHub.

Read [V1 scope](docs/V1_SCOPE.md), [architecture](docs/V1_ARCHITECTURE.md), [API contracts](docs/V1_API_CONTRACTS.md), [provider policy](docs/V1_PROVIDER_POLICY.md), and [acceptance criteria](docs/V1_ACCEPTANCE.md) for the reconciled baseline specifications. The original PRD, SDD, and LLD DOCX files are maintained outside this repository.

Default loopback ports are `5178` (frontend), `8088` (backend), and `6382` (Redis, optional host mapping for local non-Compose runs). Do not reuse or stop unrelated services.

## Quickstart with Docker Compose

From the repository root:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Open [InsightGrid](http://127.0.0.1:5178) once all services report healthy:

- Frontend (nginx proxy): `http://127.0.0.1:5178/`
- Backend readiness: `http://127.0.0.1:8088/health/ready`
- Backend liveness: `http://127.0.0.1:8088/health/live`

Redis runs on an internal Docker network (`data`) with no host port exposure. Stop the stack with `docker compose down`.

## Optional Live Provider Configuration

Provider access stays disabled by default (`PROVIDERS_ENABLED=false`), so valid data requests return HTTP `503` (`DATA_SERVICE_NOT_READY`) and the UI renders explicit unavailable states.

To enable live providers in your ignored root `.env` (or `backend/.env` for local runs), review [provider policy](docs/V1_PROVIDER_POLICY.md) first and set:

```dotenv
PROVIDERS_ENABLED=true
NOMINATIM_CONTACT=you@example.com
# Optional server-side provider settings:
CROSSREF_MAILTO=
OPENALEX_API_KEY=
GITHUB_TOKEN=
```

Never commit `.env` or real credentials to source control.

## API & Behavior Notes

- The single-instance server allows `120` versioned requests per client address per rolling minute by default (`CLIENT_REQUESTS_PER_MINUTE`). HTTP `429` includes `Retry-After` in seconds. Redis coordinates outbound provider quotas separately.
- Standalone requests have an `8 s` budget and dashboard requests share `2.5 s` across modules. Check each module's `status` even on HTTP `200`.
- **Location (`IG-F01`):** City searches are submitted explicitly (no autocomplete); pass the selected `lat`/`lon` pair to resolve ambiguity.
- **Research (`IG-F04`):** OpenAlex is queried first with `70%` of the remaining research budget. Crossref is used as a fallback only when OpenAlex fails or returns empty results (no simultaneous dual-query merging or mandatory DOI enrichment). The existing DOI deduplication merge helper is retained, and provider citation counts stay separated by source.

## Local Development (Without Compose)

### Backend

From `backend` with the pinned Python 3.12 environment, run:

```powershell
.venv\Scripts\python.exe -m app
```

Configure a dedicated Redis instance at `REDIS_URL` (see [backend/.env.example](backend/.env.example)). Liveness checks the process and readiness checks Redis.

Run offline regression tests (419 tests):

```powershell
.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
```

### Frontend

With Node 22 and npm 10, run `npm ci` in `frontend` for a new checkout. Start the backend as above, then run `npm run dev` in `frontend` and open [InsightGrid](http://127.0.0.1:5178). Vite proxies `/api` to `127.0.0.1:8088`.

Run frontend checks:

```powershell
npm run typecheck
npm test
npm run build
npm run e2e
```

Stop the dev server or Compose frontend before running `npm run e2e` so Playwright's preview server can bind port `5178`.

## Verification & Acceptance Docs

- [Dependency baseline (IG-V1-02)](docs/V1_DEPENDENCY_BASELINE.md)
- [Backend foundation (IG-V1-03)](docs/V1_BACKEND_FOUNDATION.md)
- [Provider adapters (IG-V1-04)](docs/V1_PROVIDER_ADAPTERS.md)
- [Redis cache & quotas (IG-V1-05)](docs/V1_REDIS_ACCEPTANCE.md)
- [Service & HTTP routes (IG-V1-06)](docs/V1_SERVICE_ACCEPTANCE.md)
- [React dashboard (IG-V1-07)](docs/V1_FRONTEND_ACCEPTANCE.md)
- [Docker Compose & E2E (IG-V1-08)](docs/V1_COMPOSE_ACCEPTANCE.md)
- [Security & vulnerability review (IG-V1-09)](docs/V1_SECURITY_ACCEPTANCE.md)

## Licensing & Release Notes

See [CHANGELOG.md](CHANGELOG.md) for the `v1.0.0` summary. No license or public distribution grant is established by this repository unless a `LICENSE` file is added by the project owner.
