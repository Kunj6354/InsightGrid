# IG-V1-06 service and HTTP acceptance

Passed on 2026-12-23 from main aed0cfb, Windows 11 HP Victus,
PowerShell 5.1, Python 3.12.10. Original specifications and dependencies unchanged.

## Verification

Commands ran from backend with .venv\Scripts\python.exe, exit 0.

- `-m pytest -p no:cacheprovider tests/test_services.py -q --tb=short`
  passed 17 focused tests using simulated Redis and HTTPX MockTransport.
  Coverage includes cache coalescing, stale eligibility, malformed data,
  catalog rejection, ambiguity, fallback, cancellation, timeouts, quota denial,
  Redis failure, partial responses and client throttling.
- `-m pytest -p no:cacheprovider -q --tb=short` passed 419 tests in 16.34 s
  (402 baseline plus 17). Existing Starlette TestClient warning only.
- `-m compileall -q app tests qualify_services.py qualify_redis_runtime.py`
  passed. Git working and staged diff whitespace checks passed.

## Native acceptance

`qualify_services.py` exited 0 using Uvicorn over loopback TCP, disposable
Redis image sha256:71da9275c5f3fcb97d0fa0c8c5b36cc995327265420f17a04bfd544f458059f7
and injected fixture providers. Docker's internal network did not publish
the port on this host. A dedicated bridge with a random loopback mapping
worked. Cleanup verified unchanged container and network ID sets.

25 batches of four identical dashboard requests produced 100/100 HTTP 200,
100/100 complete dashboards and 500/500 fresh modules. Only six upstream
fixture calls occurred, including the currency catalog. Nearest-rank HTTP
latency in milliseconds follows.

| Cache | Requests | p50 | p95 |
| --- | ---: | ---: | ---: |
| Concurrent cold start | 4 | 468.11 | 471.44 |
| Warm | 96 | 43.65 | 148.75 |

All six standalone routes returned fresh results. Separate weather failure
injection preserved currency and HTTP 200. Stopping Redis returned 503 for
readiness and dashboard, 200 for liveness and zero additional provider calls.

## Operating choices and limits

Provider activation defaults off. Acceptance enabled it with mock HTTP,
one attempt, six outbound slots, 8 s standalone and 2.5 s dashboard budgets.
The configurable 120 requests/minute per peer limit is local to one process.
Coordinate mode skips location search and returns an empty candidate list.
OpenAlex gets 70% of the research budget before fallback. Crossref is used
on failure or empty results. DOI deduplication uses the existing merge helper
and preserves source-specific counts. No mandatory enrichment.

No live provider or browser measurements. These timings cover local fixture
HTTP only. IG-V1-07 adds widgets, selection, forecast/history, responsive
layout, attribution and accessibility.
