# InsightGrid V1 - Scope and requirements

Baseline: IG-V1-01A through IG-V1-01C; 2026-12-15.
Source: original PRD sections 5-7 and 14, SDD, LLD. This implementation baseline reconciles the originals without editing them.

## Product
A local, non-commercial, multi-source intelligence dashboard for developers, students, researchers and analysts. Normalize external public data through a reusable backend.

## Required capabilities
- IG-F01 Location: explicit submitted city search; candidate names, country, latitude/longitude; user resolves ambiguity. No autocomplete against public Nominatim.
- IG-F02 Weather: current temperature, humidity, wind, precipitation, condition code and seven-day forecast, with provider time and units.
- IG-F03 Currency: user-selected supported base and quotes; latest reference rates and basic date-bounded history; display effective rate dates, not live market quotes.
- IG-F04 Research: topic search; OpenAlex and Crossref; titles, authors, year, DOI/links and source-labelled citation counts when available; DOI deduplication and graceful fallback.
- IG-F05 Developer discovery: public repositories created in the preceding 30 days, >10 stars, non-fork, non-archived, descending total stars. Display stars, forks, language, links and available activity metadata. Explain ranking; do not claim official GitHub Trending or recent star growth.
- IG-F06 Dashboard: unified location, weather, currency, research and GitHub widgets; independent loading, empty, stale and error states; refresh and responsive display.
- IG-F07 Backend: normalized, versioned REST contracts; validation; bounded concurrency; Redis cache, provider quotas, deadlines, partial results and safe logging.

## Quality goals
- PRD target: >95% API response success and dashboard load <3 seconds; measure separately from dependency failures using the explicit acceptance methodology. No performance claim before measurement.
- Reliable local deployment, repeatable tests and provider attribution.
- No permanent database or server-side user accounts.

## Exclusions
AI summaries, predictive analytics, subscriptions, persistent user personalization, alerts, multi-location tracking, complex authentication, enterprise scaling, streaming pipelines and microservices.

## Proposed defaults
Vadodara city, INR base, USD/EUR quote currencies, research topic "machine learning". User input overrides applicable defaults. Use HTTP refresh, not WebSocket. Redis is included in V1 to reconcile SDD/LLD with PRD Phase 2. Defaults and implementation refinements are project decisions, not verbatim original requirements.
