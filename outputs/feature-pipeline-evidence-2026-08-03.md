# Point-in-time feature pipeline evidence — 2026-08-03

This note records the new fixture-to-gold-feature path. It is an implementation
check, not a claim of predictive or financial performance.

## Implemented path

1. A permitted structured feed is normalized into `NormalizedGameRecord` rows
   and an upcoming `NormalizedFixture`.
2. `PointInTimeFeaturePipeline.build(fixture, as_of)` selects only rows where
   the game finished before `as_of` **and** the source capture was available by
   `as_of`. Historical rows are joined on stable provider IDs, not display
   names.
3. The pipeline emits a deterministic `FeatureBundle` containing the feature
   snapshot, source IDs, and source-capture timestamps. Market prices, books,
   odds, and closing lines are not accepted or read by this layer.
4. `PointInTimeFeaturePipeline.freeze(...)` passes the bundle to the existing
   `PreMatchForecaster`. The forecast is frozen before the scheduled start and
   may then be compared with an executable quote by the separate paper-only
   decision layer.
5. `DailyPredictionWorkflow.freeze_slate(...)` applies that path to every
   eligible slate row, rejects missing fixtures without a fabricated
   probability, and is idempotent on retries. Post-freeze quote scanners now
   support both YES and NO sides and reject quotes outside the frozen window.
6. `GoldFeatureStore` persists the exact bundle, context, source IDs, and
   capture timestamps in append-only JSONL. Replaying the store reconstructs
   the same feature snapshot without consulting a market source.

The current feature schema includes recency-weighted form, map/patch/side form,
head-to-head history, observed games, roster continuity, rest, seven-day
schedule density, best-of format, patch-known status, and roster sizes.

## Verification

- 3 dedicated tests cover two-clock filtering, immutable game-only snapshots,
  future fixture rejection, ID mismatch rejection, and end-to-end freeze.
- 2 workflow tests cover daily orchestration, missing-fixture rejection, and
  append-only retry behavior; the paper scanner tests cover timestamp windows
  and NO-side evaluation.
- Full Python suite: **102 tests passed**.
- Web/API suite: **5 tests passed**.
- TypeScript and browser-script syntax checks passed.

## Release status

The accuracy and ROI release gates remain **unproven**. The repository does not
yet contain 500 prospective paper decisions over 90+ calendar days, 100
accepted predictions, licensed roster/patch/player coverage, or a qualifying
historical executable-book replay. Existing diagnostic results remain below the
configured calibration/accuracy standard, so no 70–90% accuracy or profitability
claim is made.

The append-only `ProspectiveRunStore` now provides the missing evidence boundary:
the live paper scanner can record every evaluated decision with prediction and
scheduled-start timestamps, and a run cannot be sealed until the required
decision count, accepted count, and calendar span are present. This is an
integrity mechanism, not evidence that the run has completed.
