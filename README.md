# InsightGrid

A local, non-commercial multi-source intelligence dashboard. V1 is under development; the backend foundation and all six provider adapters have been implemented and verified with offline tests.

## Baseline

- Backend: Python 3.12, FastAPI, async HTTPX and Pydantic.
- Frontend: React, TypeScript and Vite.
- Cache: Redis; deployment: Docker Compose; no permanent database.
- Six providers: Nominatim, Open-Meteo, Frankfurter, OpenAlex, Crossref and GitHub.

Read [V1 scope](docs/V1_SCOPE.md), [architecture](docs/V1_ARCHITECTURE.md), [API contracts](docs/V1_API_CONTRACTS.md), [provider policy](docs/V1_PROVIDER_POLICY.md) and [acceptance](docs/V1_ACCEPTANCE.md) before implementation. The original PRD, SDD and LLD are maintained outside this repository.

Local ports are provisionally 5178 (frontend), 8088 (backend), and 6382 (Redis only if a host mapping is needed). Do not reuse or stop unrelated services.

## Status

The verified dependency baseline, backend foundation and six provider adapters are complete. The backend regression suite contains 282 passing tests, including seven cross-provider integration tests.

Provider adapters are verified using synthetic fixtures and isolated HTTP transport tests. Application data routes intentionally remain unavailable until Redis-backed caching, quota control and service orchestration are implemented.

Live provider acceptance, frontend implementation, Docker Compose deployment, attribution review and release remain pending.

See [provider adapter acceptance](docs/V1_PROVIDER_ADAPTERS.md).

No license or public distribution grant is established by this baseline.


Redis caching, provider quotas, cooldowns and request coalescing have passed native isolated Redis acceptance. See [Redis acceptance](docs/V1_REDIS_ACCEPTANCE.md). Service orchestration and application route activation are next.
