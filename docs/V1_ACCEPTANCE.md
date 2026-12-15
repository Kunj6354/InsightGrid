# InsightGrid V1 - Engineering acceptance

Every phase: record commands, exit codes, relevant hashes, tests and known blockers. Do not label incomplete evidence PASS. Preserve original DOCX hashes. Do not modify unrelated repositories, containers or databases.

## Gates
1. IG-V1-02: initialize local repository, reproducible dependency setup, environment templates and secret exclusions; no remote push without deliberate publication step.
2. IG-V1-03: typed contracts, validation, health, safe exception handling and app lifecycle.
3. IG-V1-04: six adapters tested with fixtures for success, empty, malformed payloads, timeouts and rate limits. Live smoke checks are opt-in and quota-aware.
4. IG-V1-05: real isolated Redis integration tests for TTL, stale cutoff, key normalization, concurrent misses, distributed quota and outage behavior.
5. IG-V1-06: concurrent aggregation, dependent weather, partial outcomes, deadlines and cancellation; ensure no provider failure disables unrelated modules.
6. IG-V1-07: working widgets, search, selection, forecast/history, responsive layout, attribution and accessibility; no fake successful data on errors.
7. IG-V1-08: isolated Compose build, start, health, smoke and cleanup; existing services unchanged.
8. IG-V1-09/10: security and dependency review, full regression, performance and browser acceptance; no unresolved release-blocking failures.
9. IG-V1-11/12: README, architecture, configuration, licensing/attribution, operating guide, release notes, private GitHub publication and v1.0.0 tag; verify remote clone before move to GitHub-Completed.

## Proposed measurable quality protocol
- Deterministic acceptance: run at least 100 valid dashboard requests at documented moderate concurrency against controlled provider fixtures, including cold/warm cache cases. Report module success, HTTP success, complete dashboard success and latency separately; >95% complete valid dashboards in healthy fixtures. Do not count a partial response as complete success. Explicit failure-injection cases use their own expectations.
- Measure browser navigation to usable dashboard with visible terminal widget states; separate cold and warm cases, record hardware, sample count and p50/p95. Target p95 <3s for warm healthy local runs; also measure cold runs and report whether the PRD target is met, do not hide misses. Cold live measurements must respect provider quotas; no bulk load tests against public APIs. Live smoke tests and fixture performance are distinct evidence, neither establishes sustained external SLA.
- Security: no tracked real secrets, no arbitrary outbound URLs, bounded inputs/results, safe errors, loopback defaults, dependency/advisory findings assessed and documented.
- Release: all required functional gates, full regression and browser acceptance passed; any deviations from PRD targets require explicit owner review before release.
