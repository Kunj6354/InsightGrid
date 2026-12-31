# Changelog

All notable changes to InsightGrid V1 are documented in this file.

## [1.0.0] - 2026-12-31

### Added
- **IG-V1-01 — Baseline specifications:** Reconciled V1 scope, architecture, API contracts, provider policy, acceptance criteria, and decision log with SHA-256 verification (`docs/V1_*.md`, `docs/V1_SPECIFICATIONS.sha256`).
- **IG-V1-02 — Repository & dependency baseline:** Pinned Python 3.12 lockfiles (`requirements-win-py312.lock`, `requirements-linux-py312.lock`), `package-lock.json`, environment templates, and secret/artifact `.gitignore` rules.
- **IG-V1-03 — Backend foundation:** FastAPI application (`version="1.0.0"`), validated Pydantic settings, HTTPX/Redis lifespan management, `/health/live`, `/health/ready`, request IDs, structured logs, explicit CORS allowlist, and sanitized error responses.
- **IG-V1-04 — Provider adapters:** Six async provider adapters (Nominatim, Open-Meteo, Frankfurter v2, OpenAlex, Crossref, GitHub) sharing a bounded HTTPS transport with default-deny quota gating and offline fixture tests.
- **IG-V1-05 — Redis cache & controls:** Typed cache storage, TTL and stale-cutoff enforcement, rolling quotas, cooldown tracking, distributed request coalescing, lease ownership protection, atomic publication, and fail-closed outage behavior.
- **IG-V1-06 — Data routes & orchestration:** Seven versioned GET routes (`/api/v1/location/search`, `/weather`, `/currency`, `/currency/history`, `/research`, `/github/trending`, `/dashboard`) with concurrent aggregation, dependent weather resolution, deadlines, cancellation, partial outcomes, and client rate limiting (419 offline pytest checks).
- **IG-V1-07 — React dashboard:** Strict TypeScript + React + Vite UI with all five widgets, explicit city search and disambiguation, 7-day forecast, currency rate history chart without interpolation, separate provider citation counts, GitHub discovery ranking metadata, safe HTTPS link filtering, responsive layout, and Vitest/Playwright tests.
- **IG-V1-08 — Docker Compose deployment:** Hardened multi-stage Dockerfiles (`backend/Dockerfile`, `frontend/Dockerfile`), `.dockerignore` files, `frontend/nginx.conf` reverse proxy with CSP headers, pinned image digests, read-only root filesystems, dropped capabilities, non-root users, and root `.env.example` / `compose.yaml`.

### Scope & Known Notes
- **Providers disabled by default:** `PROVIDERS_ENABLED=false` in templates; live external calls require explicit opt-in and a valid `NOMINATIM_CONTACT`.
- **Research fallback (`IG-F04`):** OpenAlex is queried first (70% budget); Crossref is used as a fallback on failure or empty results rather than simultaneous dual-query merging. Citation counts remain separated by provider.
- **Single-instance rate limiting:** `CLIENT_REQUESTS_PER_MINUTE` is enforced in-process; behind nginx (`proxy_set_header X-Forwarded-For ""`), proxied requests share the proxy IP (acceptable for local single-user V1).
- **Test warning:** FastAPI/Starlette emits one `StarletteDeprecationWarning` regarding `httpx` with `starlette.testclient`.
- **Pending external/optional items:** Opt-in live provider smoke check (`PROVIDERS_ENABLED=true`) and licensing confirmation (`LICENSE`). Compose & E2E acceptance is recorded in `docs/V1_COMPOSE_ACCEPTANCE.md`, and container/dependency scan results are recorded in `docs/V1_SECURITY_ACCEPTANCE.md`.
