# Pre-match monitor architecture

The monitor is a paper-only application boundary around the existing game
probability engine.

```text
permitted fixture + market feeds -> independent contract/fixture join -> daily slate -> eligibility gate -> frozen game prediction
                                      |                    |
                                      |                    v
                                      +--------------> executable quote
                                                           |
                                              BET / WATCH / PASS
                                                           |
official result -> append-only resolution -> replay + evaluation metrics
```

## Persistence

`web/src/server.ts` creates a SQLite database with separate tables for
matches (including source ID/URL and capture time), predictions, market
snapshots, prediction events, paper trades, source health, and job runs.
Prediction rows are immutable. Quotes, decisions, paper fills, and
resolutions are appended as events/snapshots and are never folded back into
the feature snapshot. Feature-capture timestamps and source IDs are persisted
with the frozen row; future timestamps are rejected. Performance derives
accepted decisions from the latest post-freeze decision, not from a pre-freeze
placeholder action.

## API surface

- `GET /api/slate?date=YYYY-MM-DD` — same-day slate and latest frozen preview.
- `POST /api/slate` — idempotent provider-normalized match ingestion.
- `POST /api/predictions/freeze` — pre-start, game-only feature freeze.
- `POST /api/predictions/:id/quote` — post-freeze executable quote capture; it
  rejects quotes at/before freeze, at/after scheduled start, and conflicting
  duplicate snapshot IDs.
- `POST /api/predictions/:id/decision` — validated post-freeze YES/NO decision, cost breakdown, reason, and optional paper fill.
- `POST /api/predictions/:id/resolve` — idempotent official result append.
- `GET /api/replay/:id` — frozen snapshot, quote history, resolution, and leak guard.
- `GET /api/replay?date=...&title=...&tournament=...&match_id=...` — filtered replay index for selecting a prior snapshot.
- `GET /api/performance?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD&title=...&tournament=...` — filtered overall and accepted-subset accuracy/coverage plus paper P&L.
- `GET /api/health` — source and scheduled-job observability.
- `GET /api/quality` — stored slate/prediction quality counts, including
  unresolved mappings, lineup status, future captures, and rejected/frozen
  prediction totals.

Performance responses also expose ECE, Brier score, log loss, calibration
curves, an external executable-quote market Brier baseline, accepted-subset breakdowns by title, tournament, model version, date,
team, confidence bucket, and executable-price bucket, plus profit
concentration, after-cost paper ROI, turnover, fill rate, and max drawdown.
Grouped bootstrap intervals are returned where enough resolved paper rows exist.
VOID results are excluded from accuracy denominators.

The Python `GoldFeatureStore`, `PredictionLogStore`, and `DailySlate` provide
the same invariants for offline research and JSONL replay. Gold snapshots and
prediction rows are append-only; both prediction boundaries reject post-start
timestamps, legacy quote appends require a post-freeze observation timestamp,
and all boundaries recursively reject market-derived feature keys.

`PreMatchForecaster` freezes the game-only estimate before any quote is read;
`TitleModelRegistry` requires a separately registered forecaster for CS2, Dota
2, League of Legends, and VALORANT. `freeze_and_persist` records the frozen
row idempotently, including explicit rejected/PASS decisions.

## Scheduled jobs

`web/src/monitor-jobs.ts` defines injected jobs for upcoming-match refresh,
pre-match data refresh, market snapshots, prediction freezes, official
resolution, and metrics. `IdempotentJobRunner` deduplicates each job by a
time bucket, records status, and does not know how to place live orders.

The dashboard is intentionally empty until a permitted connector posts a
slate. This keeps missing data visible instead of manufacturing predictions.
The CLI accepts an independently normalized fixture JSONL alongside strict
market contracts; a unique participant/title/time join promotes stable fixture
IDs and lineup metadata, while unmatched contracts remain rejected.
