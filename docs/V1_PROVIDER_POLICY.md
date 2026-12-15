# InsightGrid V1 - Provider policy

## Observed smoke test (IG-V1-01C, 2026-12-15 UTC)
7/7 checks and 6/6 providers passed from the development machine without credentials. Single samples, not an SLA. Weather 547 ms; location 1313 ms; currency latest 421 ms and history 625 ms; OpenAlex 1360 ms; Crossref 2828 ms; GitHub 578 ms. Crossref public response advertised 1 request/1s; GitHub remaining 9 after search. Recheck provider terms and limits before public deployment; documentation review is not commercial-use authorization.

| Provider | Base endpoint | Fresh TTL | Maximum total cache age (proposed) |
| --- | --- | --- | --- |
| Nominatim | https://nominatim.openstreetmap.org/search | 24h | 7d |
| Open-Meteo | https://api.open-meteo.com/v1/forecast | 15m | 2h |
| Frankfurter v2 | https://api.frankfurter.dev/v2/rates | 4h | 24h |
| OpenAlex | https://api.openalex.org/works | 12h | 48h |
| Crossref | https://api.crossref.org/works | 12h | 48h |
| GitHub | https://api.github.com/search/repositories | 45m | 4h |

- TTL refers to retrieval age, not freshness of underlying source observations. History uses the currency policy. Cache keys include normalized request parameters, provider and schema version, but no secrets.
- Nominatim: max 1 request/second across app, identifiable User-Agent with project contact configured for deployment, explicit submitted search only, attribution and OSM licence notice, configurable replacement endpoint. No bulk/systematic requests.
- Open-Meteo: non-commercial local free endpoint; respect documented quota, attribution and units. Commercial hosting is outside V1.
- Frankfurter: latest and historical reference exchange rates, not executable market prices; preserve date per quote.
- OpenAlex: support optional OPENALEX_API_KEY; handle quota/budget exhaustion and avoid repeated paid calls. Crossref fallback; no silent blending of citation counts. Crossref contact option CROSSREF_MAILTO; obey returned rate/concurrency limits; conservative 1 request/second until confirmed otherwise.
- GitHub: optional GITHUB_TOKEN server-side; official REST repository search; public default, respect rate-limit/reset/retry headers and incomplete results. Rank by total stars, not trending velocity.
- Proposed global controls: one app instance initially; maximum 6 in-flight outbound requests, tighter per-provider limits; standalone request deadline 8s, dashboard backend deadline 2.5s; at most two attempts including the initial attempt, only within budget. Tune after evidence. Return partial results instead of extending dashboard deadline. Provider headers and stricter policies override local ceilings.
- UI must display source attribution and actual source timestamps/dates. Refresh does not bypass quotas or cache TTL. Do not expose upstream credentials.
