# IG-V1-08 Docker Compose & E2E Acceptance

Recorded: 2026-12-31.

## Docker Compose Stack

Isolated stack defined in [compose.yaml](../compose.yaml) with pinned digests, read-only root filesystems, dropped capabilities, non-root users, and an internal `data` network for Redis.

| Service | Image / Container | Verification | Result |
| --- | --- | --- | --- |
| Redis | `redis:7@sha256:71da92...` | Healthcheck (`redis-cli ping`) | Healthy in `6.1s` |
| Backend | `insightgrid-v1-backend` | `GET /health/ready` | Healthy in `11.9s`; returned `{"status":"ready"}` |
| Frontend (nginx) | `insightgrid-v1-frontend` | `GET http://127.0.0.1:5178/` | `HTTP/1.1 200 OK` |
| Proxied API | `GET http://127.0.0.1:5178/api/v1/dashboard` | Same-origin nginx proxy with `PROVIDERS_ENABLED=false` | Returned expected `DATA_SERVICE_NOT_READY` envelope |

- Teardown: `docker compose down` completed cleanly.

## Browser E2E Verification

- Playwright E2E suite (`npm run e2e`): **`11/11` passed**.

## Release Notes

- Offline backend pytest (`419 passed, 1 warning`) and frontend `typecheck`, `vitest` (`20 passed`), and production `build` are green.
- Live provider checks remain opt-in (`PROVIDERS_ENABLED=false` by default).
