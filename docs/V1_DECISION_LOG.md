# InsightGrid V1 - Decision and evidence log

## Accepted evidence supplied by project owner
- IG-V1-01A: one planning directory, three DOCX hashes, no implementation or Git repository found, tools available, 77.36 GB free.
- IG-V1-01B: 3/3 original documents verified, Python 3.12.10, ports 5178/8088/6382 had no listeners, implementation path absent, Docker inventory recorded.
- IG-V1-01C: 6/6 providers and 7/7 checks passed; audit timestamp 2026-12-15T15:50:26.240853+00:00; no local project changes reported.

## V1 baseline decisions
- Preserve original PRD/SDD/LLD externally; create separate implementation workspace.
- Resolve alternatives in SDD to FastAPI and React/TypeScript/Vite. Use Python 3.12, Redis, no persistent database, REST polling and local Docker Compose.
- Include Redis in V1, despite PRD Phase 2 placement. Introduce versioned endpoints, health checks, history endpoint and independent module envelopes as engineering refinements.
- Use six named provider integrations grouped into five data modules; Frankfurter v2; optional API credentials; reproducible GitHub discovery rather than claiming official trending.
- Parallel aggregation with bounded deadlines and explicit degradation; fresh/stale TTLs, quota and performance criteria defined in companion specs.
- No V2 features. These are proposed implementation decisions established through the development workflow; running IG-V1-01D records this baseline for implementation. Future scope changes must be explicitly reviewed.

## Remaining uncertainty
Actual dependency versions, current image digests, optional credentials, rate-limit behavior under prolonged usage, browser timing, security audit and integration behavior are not yet verified. Port availability is a point-in-time observation. No application code or tests exist as of this baseline.
