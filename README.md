# InsightGrid

A local, non-commercial multi-source intelligence dashboard. V1 is under development. The backend foundation is implemented and verified; provider integrations and the frontend remain pending.

## Baseline

- Backend: Python 3.12, FastAPI, async HTTPX and Pydantic.
- Frontend: React, TypeScript and Vite.
- Cache: Redis; deployment: Docker Compose; no permanent database.
- Six providers: Nominatim, Open-Meteo, Frankfurter, OpenAlex, Crossref and GitHub.

Read [V1 scope](docs/V1_SCOPE.md), [architecture](docs/V1_ARCHITECTURE.md), [API contracts](docs/V1_API_CONTRACTS.md), [provider policy](docs/V1_PROVIDER_POLICY.md) and [acceptance](docs/V1_ACCEPTANCE.md) before implementation. The original PRD, SDD and LLD are maintained outside this repository.

Local ports are provisionally 5178 (frontend), 8088 (backend), and 6382 (Redis only if a host mapping is needed). Do not reuse or stop unrelated services.

## Status

Dependency baseline and backend foundation completed. Seven versioned application routes and two health endpoints are registered. Application data routes intentionally return unavailable responses until real provider integrations are implemented. Redis caching, provider services, frontend, deployment, attribution review and release remain pending. No license or public distribution grant is established by this baseline.
