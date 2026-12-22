# InsightGrid V1 - Dependency baseline

Acceptance date: 2026-12-22.
Phase: IG-V1-02.

## Development environment

- Windows AMD64, CPython 3.12.10.
- Node.js 22.23.2, npm 10.9.4.
- Docker 29.4.3, Docker Compose 5.1.4.
- Reserved frontend/backend/optional Redis ports: 5178/8088/6382.

## Verified acceptance evidence

- Six specification checksums passed.
- Existing Python and frontend dependency trees passed.
- Fresh Python installation passed with required SHA-256 hashes.
- Fresh npm ci passed with lifecycle scripts disabled.
- Backend dependency imports passed.
- TypeScript, Vite, Vitest and Playwright CLI smoke checks passed.
- Python OSV audit: 29 packages, zero reported findings.
- npm audit: zero reported vulnerabilities across severity levels.

## Audit evidence fingerprints

- python-osv-audit.json:
  E56AB2E9EAC5160EC34DC1A050F1D307A3AC75AA8AE3378B9889FD53E22B5135

- npm-audit.json:
  6CE1B07B0E4D8CD67DF705B12C9B18C047D79626F855F44AE9E365F8CA3238CD

## Limitations

- Windows Python lock is not a Linux container lock.
- Application functionality is not implemented.
- Browser execution and production builds remain unverified.
- Vulnerability findings are time-dependent.
- Environment variables are proposed configuration contracts;
  application parsing and validation belong to IG-V1-03.
- Live providers must not be contacted without applicable
  provider policy and quota controls.
- No public distribution or commercial-use authorization
  is established by this acceptance.
