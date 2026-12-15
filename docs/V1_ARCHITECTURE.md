# InsightGrid V1 - Architecture baseline

## Decisions
- Python 3.12 (local 3.12.10 verified), FastAPI, Pydantic, async HTTPX.
- React + TypeScript + Vite; Node 22.23.2 and npm 10.9.4 observed locally.
- Redis; Docker Compose; Pytest, Vitest and Playwright.
- Modular monolith; no database; REST API and periodic/manual refresh.
- Dependency versions and container digests are to be resolved, pinned and audited in the environment phase, not assumed here.

## Boundaries
backend/app/{config,api,core,services,integrations,cache,models,schemas,utils,middleware}
frontend/src/{components,pages,widgets,services,store,utils}
infra/; docs/; backend/tests/; frontend tests and browser acceptance.
API -> services -> provider adapters and cache. Providers never called directly from browser. Shared client lifecycle; fixed/configured trusted HTTPS origins; no user-supplied arbitrary upstream URLs. Validate upstream payloads before caching. No secrets in client bundles, logs or repository.

## Orchestration
After validating request, load independent currency, research, GitHub and location concurrently; weather depends on a resolved location. If location is ambiguous or unavailable, return candidate/error state and keep independent widgets useful. Dashboard should not require historical rates or full DOI enrichment to finish. Fetch these on demand. Independent provider outcomes; cancel unfinished work on deadline; no unbounded background jobs.

## Failure and cache behavior
Use bounded async concurrency and shared provider quota coordination in Redis. Fresh cache first, refresh on miss, validated stale data on temporary failures within bounded stale age, otherwise unavailable. Coalesce concurrent identical misses; bound lock lifetimes. A Redis outage must not bypass hard provider quotas: cache misses requiring quota coordination fail closed while liveness remains available. Retry only eligible transient failures with jitter and Retry-After if within remaining deadline. No retry storms. Input or contract errors are not transient retries. Do not cache credentials, malformed payloads or arbitrary unbounded queries.

## Local deployment
Frontend host 127.0.0.1:5178; backend host 127.0.0.1:8088; Redis internal network only (6382 reserved if a dev-only loopback mapping is necessary). Recheck ports before startup. Dedicated Compose project and resources; do not reuse or stop other projects' containers. Same-origin proxy preferred for integrated UI; explicit dev CORS allowlist only if needed.

## Observability
Structured logs: request ID, route, provider, status, latency, cache status, safe error code. Redact API keys, authorization headers and raw upstream URL queries; avoid logging raw user searches. Health liveness independent of providers; readiness checks required local dependencies, not external API fan-out.
