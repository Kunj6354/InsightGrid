# InsightGrid V1 Provider Adapter Acceptance

Acceptance date: 2026-12-22

Baseline parent commit: 80fbed1878e4da43a0f007b56014e0787568400d

## Implementation

All six approved V1 providers have normalized asynchronous adapters:

- Nominatim: location search.
- Open-Meteo: current weather and seven-day forecast.
- Frankfurter: supported currency catalog, latest rates and history.
- OpenAlex: research metadata search.
- Crossref: research metadata search.
- GitHub: recent public repository discovery.

Eight trusted provider operations are registered.

The shared transport provides bounded asynchronous concurrency, fixed HTTPS endpoints, sanitized provider errors, request deadlines, bounded response handling and a default-deny quota gate.

Research normalization supports DOI-based merging while preserving independent citation counts.

## Acceptance results

| Component | Passing tests |
|---|---:|
| Backend foundation | 105 |
| Shared provider transport | 20 |
| Nominatim | 24 |
| Open-Meteo | 32 |
| Frankfurter | 31 |
| Research adapters | 36 |
| GitHub | 27 |
| Cross-provider integration | 7 |
| Total | 282 |

All targeted integration tests and the complete backend regression passed.

Cross-provider integration qualification includes:

- Six adapters sharing one asynchronous HTTP transport.
- Eight registered provider operations.
- Global and per-provider concurrency limits.
- Adapter-level credential isolation.
- Independent provider failure handling.
- Default-deny quota enforcement.
- Research DOI deduplication.
- Normalized payload serialization and validation.

The 24 provider implementation and test files were verified unchanged during acceptance.

## Evidence

External evidence directory name: IG-V1-04H-20261222-230011

| Evidence | SHA-256 |
|---|---|
| provider-regression.xml | 4DC1C8E74F83D336E09C276A74FE787F20229C451686AA5EA94FFF65E98538C7 |
| provider-integration.xml | 641F51E5D6244EBB11BE4EA262FE29AFA6E4BC22E1CED1B8C67F1AC65649A936 |
| provider-files.sha256 | 157D533979DE72F7D65B5F487668B1E08BF36D892DB7725E2C74A7D9E8387D1F |

Machine-specific evidence files are retained outside the source repository.

## Qualification boundaries

- No live provider requests were required for adapter acceptance.
- Provider responses were simulated using synthetic fixtures.
- Redis-backed quotas and caching remain unimplemented.
- Application provider routes remain inactive.
- Credential isolation was tested using a credential-free shared HTTP client and synthetic adapter-specific credentials.
- Live compatibility and provider attribution acceptance remain pending.
- One known Starlette TestClient deprecation warning remains.
- Dependency versions and original V1 specifications remain unchanged.

## Next phase

IG-V1-05: Redis caching, distributed quota enforcement and provider cooldown management.
