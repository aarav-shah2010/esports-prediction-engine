# OpenDota collection-rate report

The one-page and 25-page captures completed under the connector's conservative throttle. A subsequent 75-page attempt received HTTP 429 at the provider's `proMatches` endpoint after the provider cursor `8769508396`.

The attempt was stopped; no rate-limit evasion, parallel fan-out, or repeated aggressive retry was used, and the failed run did not publish a partial file. The existing 25-page provenance capture remains valid and contains 2,500 raw rows. The connector now honors an HTTP `Retry-After` response when supplied and supports explicit partial capture only when the caller opts in.

This is a source-health constraint, not evidence of missing matches. Future collection should resume after the provider's stated cooldown, at a lower documented rate, or through an approved higher-quota plan. OpenDota data remains research-only pending terms review.
