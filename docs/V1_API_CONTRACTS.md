# InsightGrid V1 - API contract baseline

All application routes are GET, JSON, under /api/v1; health routes are unversioned. This is the design contract to implement and test, not a claim that endpoints already exist.

| Route | Inputs and purpose |
| --- | --- |
| /health/live | Process liveness |
| /health/ready | Local dependency readiness; 503 if unavailable |
| /api/v1/location/search | q, optional country_code; bounded candidate list |
| /api/v1/weather | lat, lon; current and seven-day forecast |
| /api/v1/currency | base, quotes; latest rates |
| /api/v1/currency/history | base, quotes, from, to; bounded date interval |
| /api/v1/research | q, limit; bounded normalized results |
| /api/v1/github/trending | limit; documented discovery ranking |
| /api/v1/dashboard | city or coordinate pair, base, quotes, topic; independent module outcomes |

## Validation
City and topic: trimmed 1-120 characters; ISO country code optional; lat [-90,90], lon [-180,180], finite; coordinate pair required together; city and coordinate inputs mutually exclusive. Currency codes normalized uppercase, checked against supported provider codes; at most 10 distinct quotes; exclude base from quotes. Date range inclusive, ordered, no future date, at most 366 calendar days. Research and GitHub limit 1-20 (default 10); location limit 5. Invalid input -> 422 with sanitized details. Unknown or empty valid search -> explicit empty outcome. Exact schema fixtures and OpenAPI assertions required before implementation acceptance.

## Response envelope
Each module uses status (fresh, stale, empty, unavailable, selection_required where applicable), data (typed value or null), meta (source(s), fetched_at UTC, cache status, source time/date if known, attribution) and error (nullable safe code/message). Stale responses include age and degradation reason. Unknown source timestamps remain null, never fabricated. Dashboard returns request_id, generated_at UTC, and location/weather/currency/research/github module envelopes. HTTP 200 for valid partial dashboard results; 422 for invalid request; 429 for client rate limits with Retry-After; 503 for unavailable standalone dependencies or wholly unavailable dashboard; unexpected faults use sanitized 500. Define all payloads in Pydantic and test actual schema. No raw upstream exception text or secrets.

## Normalized payloads
- Location: candidate identifier, display name, country, coordinates, attribution; selection ambiguity is explicit.
- Weather: coordinates, source timestamp with offset/timezone, current values/units, dated daily records with min/max temperature, precipitation and weather code.
- Currency: base and quote, positive finite rate, effective date per row; sorted history by quote/date; no interpolated missing days.
- Research: title, author list, publication year/date when known, normalized DOI, provider IDs/links, provider-specific citation count(s); null for unavailable values. No sum of incompatible citation metrics.
- GitHub: full name, URL, description, language, stars, forks, creation and updated/pushed timestamps where supplied; ranking metadata and incomplete-results flag.
