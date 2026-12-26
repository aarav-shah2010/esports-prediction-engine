# Objective audit — 2026-08-03 UTC

This is a current-state audit of the esports prediction-market engine. It is
not a performance claim.

| Requirement | Evidence inspected | Status |
|---|---|---|
| Paper-only operation | `src/esports_engine/clients.py`, `web/src/server.ts`, `/api/health`, README policy | **Pass** — no live-order, wallet, account, or credential routes |
| Lawful source policy and provenance | `config/source_registry.json`, `outputs/data-source-review.md`, raw/silver capture files | **Partial** — connectors and provenance exist; licensed structured feeds are still pending approval |
| CS2/Dota 2/LoL/VALORANT title scope | `TitleModelRegistry`, readiness report, title-tag discovery | **Partial** — title dispatch exists, but only titles with sufficient permitted data may be promoted |
| Point-in-time game-only features | `validate_game_features`, `PointInTimeFeaturePipeline`, `PredictionRecord`, `PreMatchForecaster`, web freeze route, leakage tests | **Pass for the application boundary** — two-clock historical filtering, future/market-derived fields fail closed; title-specific training data is still pending |
| Independent calibrated game probability | ratings/logistic/boosted-stump/hierarchical partial-pooling/ensemble/calibration modules and walk-forward reports | **Partial** — dependency-free model tiers and calibration exist; licensed feature data and prospective evidence are still pending |
| Daily eligible slate | `DailySlate`, `NormalizedFixture`, `link_contract_to_fixture`, `build-slate --fixtures-input`, slate API | **Pass for rejection behavior and approved-fixture join** — current captured slate has 5 candidates and 0 eligible because no independent fixture/lineup file was available |
| Frozen predictions and replay | `DailyPredictionWorkflow`, `PredictionLogStore`, SQLite predictions, feature/source provenance, replay APIs, freeze tests | **Pass for the application boundary** — provider data and model registration remain prerequisites |
| Post-freeze market comparison | `DecisionEngine`, binary quote bridge, `/api/predictions/:id/decision`, side-aware backtester | **Pass for paper simulation** — quote is persisted only after the game probability is frozen |
| Feature/source provenance | Python `PredictionRecord` and SQLite `feature_timestamps_json`/`source_ids_json` | **Pass for the freeze boundary** — future timestamps fail closed; provenance still depends on approved feed captures |
| Historical prediction log | append-only JSONL events, SQLite snapshots/trades/resolution events | **Pass** |
| Chronological walk-forward and leakage probes | `evaluation.py`, tournament-aware folds, future-feature tests, walk-forward reports | **Partial** — explicit tournament/stage embargo is implemented; untouched prospective evidence is not yet available |
| Release-gate computation | `evaluate_release_gate`, grouped accuracy/ROI CIs, web performance metrics | **Pass for computation** — current report remains unproven because the required prospective sample is absent |
| 500 decisions over 90+ days | current captured corpus plus append-only `ProspectiveRunStore` boundary | **Not met** — the boundary is implemented, but no qualifying run has accumulated |
| At least 100 accepted predictions | current accepted paper ledger | **Not met** |
| ECE < 0.03 and Brier improvement | current diagnostic reports | **Not met/unproven** — available diagnostics include ECE 0.0563 and 0.1029 in tested samples |
| Positive after-cost ROI and positive lower ROI CI | paper ledger/backtester and reports | **Not met/unproven** — no qualifying prospective paper window exists |
| Profit concentration <=35% | performance/reporting code | **Unproven** — no qualifying accepted sample exists |
| 85–90% accepted accuracy with meaningful coverage | current untouched diagnostics | **Not met** — current CS2 diagnostic accuracy is 54.87%; no valid 90-day accepted subset exists |

## Current verification

- Python: 102 tests pass.
- Web: 5 tests pass.
- TypeScript and browser-script syntax checks pass.
- The captured August 6 slate replay produces 5 rejected candidates and no
  fabricated predictions or paper bets.

The release gate remains `UNPROVEN`. The next evidence-changing step is not
more tuning against the same historical rows; it is obtaining written approval
for structured match/roster/patch feeds, capturing executable books at the
documented intervals, and running a sealed 90-day prospective paper window.
