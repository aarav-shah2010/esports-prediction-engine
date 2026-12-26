# OpenDota detail-capture report

Two match details were captured through the explicit-ID, GET-only connector on 2026-08-03. This is a validation sample, not a production corpus.

| Match | Teams | Stable rosters | Patch | Series | League |
|---|---|:---:|---:|---:|---:|
| 8928050264 | LGD.Pinghu vs Rune Eaters | 5 + 5 | 60 | 1127169 | 19917 |
| 8927998383 | Team Liquid vs Vici Gaming | 5 + 5 | 60 | 1127197 | 20009 |

Both records normalized successfully. The detail payloads supplied player `account_id` values split by `player_slot`, a patch value, team IDs, `radiant_win`, `start_time`, series IDs, and league IDs. This demonstrates the rich-data path needed for Dota features, but two records cannot establish coverage, stability, calibration, or profitability.

The raw, provenance-preserving pages are [opendota_match_details_2026-08-03.jsonl](<local-path>). OpenDota remains research-only pending intended-use, rate-limit, and retention review.
