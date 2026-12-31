# IG-V1-09 Security & Vulnerability Acceptance

Recorded: 2026-12-31.

## Tool Availability

On the Windows host used for this polish pass:
- `pip-audit`: not installed (not in `PATH` or `backend/.venv`).
- `trivy`: not installed on host `PATH`.
- `osv-scanner` / `safety`: not installed.

Existing container Trivy JSON scan artifacts generated on `2026-12-24` in the ignored `.local/scans/` directory (`backend.json`, `frontend.json`, `redis.json`) were parsed and recorded below alongside the pinned dependency inventory.

## Pinned Dependency Inventory

- **`backend/requirements-linux-py312.lock`:** 20 hash-pinned Python packages (`fastapi==0.168.1`, `starlette==1.10.0`, `uvicorn==0.57.0`, `httpx==0.29.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`, `redis==8.2.1`, etc.).
- **Application Python packages in Trivy scan:** **0 vulnerabilities** across all 20 pinned runtime packages.
- **Base image `pip 25.0.1` findings (6 total, `lang-pkgs`):**
  - `CVE-2025-8869` (`MEDIUM`, fix `25.3`)
  - `CVE-2026-13346` (`MEDIUM`, fix `26.2.0`)
  - `CVE-2026-3219` (`MEDIUM`, fix `26.1`)
  - `CVE-2026-6357` (`MEDIUM`, fix `26.1`)
  - `CVE-2026-8643` (`MEDIUM`, fix `26.1.2`)
  - `CVE-2026-1703` (`LOW`, fix `26.0`)

## Container Image Trivy Scan Summary (`2026-12-24`)

| Image Artifact | Base OS / Target | CRITICAL | HIGH | MEDIUM | LOW | UNKNOWN |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `.local/scans/backend.tar` | `debian 12.15` (`os-pkgs`) | 2 | 87 | 172 | 118 | 19 |
| `.local/scans/backend.tar` | `Python` (`python-pkg`) | 0 | 0 | 5 | 1 | 0 |
| `.local/scans/frontend.tar` | `alpine 3.24.2` (`os-pkgs`) | 5 | 34 | 36 | 60 | 0 |
| `.local/scans/redis.tar` | `debian 12.15` (`os-pkgs`) | 4 | 40 | 146 | 108 | 15 |

### `CRITICAL` Findings Detail

- **Backend (`debian 12.15`):**
  - `CVE-2025-7458` — `libsqlite3-0 3.40.1-2+deb12u2` (fix: `none`)
  - `CVE-2023-45853` — `zlib1g 1:1.2.13.dfsg-1+deb12u1` (fix: `none`)
- **Frontend (`alpine 3.24.2`):**
  - `CVE-2026-111497` — `brotli-libs 1.2.0-r1` (fix: `1.2.1-r0`)
  - `CVE-2026-113425`, `CVE-2026-121810`, `CVE-2026-123007`, `CVE-2026-123633` — `nginx 1.30.6-r1` (fix: `1.30.7-r0`)
- **Redis (`debian 12.15`):**
  - `CVE-2026-13221`, `CVE-2026-42496`, `CVE-2026-8376` — `perl-base 5.36.0-7+deb12u3` (fix: `5.36.0-7+deb12u4`)
  - `CVE-2023-45853` — `zlib1g 1:1.2.13.dfsg-1` (fix: `none`)

## Mitigations & Follow-Ups

- Runtime containers already run read-only root filesystems, `cap_drop: [ALL]`, `no-new-privileges:true`, non-root users, loopback-only published ports, CSP/security headers in `frontend/nginx.conf`, and an internal Redis network.
- Refresh pinned base image digests (`nginxinc/nginx-unprivileged:stable-alpine`, `redis:7`, `python:3.12-slim-bookworm`) and upgrade `pip` in a future maintenance release (`v1.0.1`) to clear the fixable `nginx`, `brotli-libs`, `perl-base`, and `pip` advisories.
