# OpenDota structured-feed normalization report

Captured 2026-08-03 through the repository's GET-only OpenDota connector. The capture is intentionally a one-page partial sample (`allow_truncated=true`), not a complete historical corpus.

| Check | Result |
|---|---:|
| Raw professional-match rows | 100 |
| Normalized rows | 100 |
| Match-quality rows valid | 100/100 |
| Unique stable teams | 44 |
| Unique series IDs | 48 |
| Unique league IDs | 4 |
| Provider version values | `22` |
| Rows with both player rosters | 0/100 |
| Played-time range | 2026-07-31 19:44 UTC – 2026-08-03 19:03 UTC |
| Capture timestamp | 2026-08-03 20:41:51 UTC |

The normalizer preserved the provider's team IDs, `radiant_win` outcome, series/league identifiers, epoch `start_time`, and `version` field. It rejected no row in this page, but the absence of rosters means the page cannot satisfy the roster-history readiness check. The version field is retained as provider metadata; it is not assumed to be a semantic patch release without a separate patch registry.

The raw provenance-preserving page is [opendota_pro_pages_2026-08-03.jsonl](<local-path>). OpenDota remains research-only until intended-use, rate-limit, and retention terms are reviewed.
