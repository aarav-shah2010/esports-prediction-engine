# Cross-title game-only baseline audit

This audit uses the locally captured, settled Kalshi binary winner contracts as labels. It is a diagnostic data check, not a trading result: no market price, bid, ask, volume, closing line, or sportsbook field is used as a model feature. The baseline is a sequential time-decayed Elo model (30-day half-life, `k=24`) evaluated on every parsed label in event-time order.

| Title | Parsed matches | Distinct teams | Date span (UTC) | Accuracy | Brier | Log loss | ECE |
|---|---:|---:|---|---:|---:|---:|---:|
| CS2 | 1,536 | 429 | 2026-05-25 to 2026-08-03 | 50.52% | 0.2503 | 0.6937 | 0.0587 |
| Dota 2 | 385 | 112 | 2026-05-26 to 2026-08-03 | 56.10% | 0.2401 | 0.6732 | 0.0225 |
| League of Legends | 673 | 258 | 2026-05-25 to 2026-08-03 | 59.00% | 0.2408 | 0.6746 | 0.0557 |
| VALORANT | 483 | 170 | 2026-05-25 to 2026-08-03 | 53.00% | 0.2456 | 0.6841 | 0.0308 |

## Interpretation

- The four snapshots now contain **3,077 deduplicated parsed matches**, but none reaches the required 90-day prospective paper window.
- These are title-specific labels with a deliberately simple prior. They do not establish a profitable edge or validate the 85–90% selective-accuracy target.
- The Dota 2 and League of Legends numbers are above 50% but still require comparison with title-specific majority, Elo/Glicko variants, market-price benchmarks, and after-cost executable-book simulation.
- VALORANT labels were initially dropped because the exchange used `Valorant` in titles while the collector requested `VALORANT`. The parser now accepts game-title case variants while preserving team spelling; a regression test covers this failure mode.
- Rich licensed roster/player/patch/map data and historical executable order books are still required before model selection or ROI claims.

## Release status

This report does **not** pass any live-use gate. The engine remains read-only and paper-only. The next valid experiment is a sealed, title-specific walk-forward run with point-in-time licensed features, order-book replay, costs, calibration, uncertainty, and tournament-clustered confidence intervals.
