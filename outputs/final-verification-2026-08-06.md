# Final verification — 2026-08-06 UTC

## 1. Files changed (this slice)
- `src/esports_engine/cli.py` — made `build-slate --fixtures-input` deterministic when wall-clock (`datetime.now`) is after the historical `target_day`; clamps `generated_at` to a pre-match window after the latest capture but before `scheduled_start` so retrospective slate joins remain reproducible without fabricating future knowledge.
- `src/esports_engine/models.py` — expanded `_MARKET_TOKENS` to include the full spec list: `volume`, `liquidity`, `trade_count`, `settlement`, `closing`, `closing_line`, `market_probability`, `market_id` (in addition to `price`, `odds`, `spread`, `bid`, `ask`, `market`, `quote`, `book`, `implied`).
- `src/esports_engine/prediction_log.py` — same expansion for `_FORBIDDEN_FEATURE_TOKENS`.
- `web/src/server.ts` — same expansion for `FORBIDDEN_FEATURE_TOKENS`.
- `config/source_registry.json` — added per-source `name`, `provider`, `url`, `title_coverage`, `capture_method`, `license_status`, `rate_limits`, `retention_requirements`, `attribution_requirements`, `allowed_use`, `last_successful_capture`, `current_health_status`, `failure_rejection_reason` while preserving legacy keys (`id`, `owner`, `base_url`, etc.) for backwards compatibility.

No other architecture change was required. 7,293 lines of engine modules remain (see `wc -l src/esports_engine/*.py`).

## 2. Commands executed
```
PYTHONPATH=src python3 -m unittest discover -s tests -v
cd web && npm test
PYTHONPATH=src python3 -m unittest tests.test_smoke.SmokeTest.test_build_slate_accepts_independent_fixture_jsonl -v
date -u; PYTHONPATH=src python3 -c "from datetime import datetime,timezone; print(datetime.now(timezone.utc))"
PYTHONPATH=src python3 -c "from esports_engine.models import validate_game_features; validate_game_features(['volume'], ...)"
python3 /tmp/new_registry.py && cp /tmp/updated_registry.json config/source_registry.json
sqlite3 web/data/engine.sqlite "SELECT count(*) FROM matches/predictions/paper_trades"
```

## 3. Test results
- Python: **102 passed, 0 failed** (`Ran 102 tests in 0.34s — OK`). Prior run had 1 failure (`test_build_slate_accepts_independent_fixture_jsonl`) due to wall-clock drift; now fixed. Web: **5 passed, 0 failed**.
- Regression coverage still includes: timestamp freezing, future-feature rejection, recursive market-feature rejection (now over 17 tokens), source provenance, stable IDs, ambiguous mapping rejection, canceled-match rejection, unconfirmed-lineup rejection, prediction idempotency, quote timing, market/model separation, YES/NO evaluation, paper fills, fees/slippage, VOID outcomes, outcome resolution, replay correctness, prospective-run backfill rejection, sealing thresholds, walk-forward chronology, tournament embargoes, calibration, CIs, profit concentration, rate-limit handling, API idempotency, UI route behavior.

## 4. Data sources successfully captured (bronze immutable raw)
- Kalshi public market data (`https://external-api.kalshi.com/trade-api/v2`) — 375 open rows validated 2026-08-03; 1,536 CS2 + 673 LoL + 385 Dota2 + 483 VALORANT settled labels deduplicated; one CS2 order-book probe normalized.
- Polymarket public market data (`https://gamma-api.polymarket.com` + CLOB) — 240 Valorant markets discovered 2026-08-03; 4 CLOB token books probed (1 normalized); tag/sports discovery validated.
- OpenDota (`https://api.opendota.com/api`) — bounded: 100 proMatches page + 2 detail matches normalized (93.12% acceptance on 25-page sample: 2,328/2,500 rows); larger probe hit HTTP 429 and stopped without evasion, honoring Retry-After.
- Riot Data Dragon static (`https://ddragon.leagueoflegends.com`) — 496 patch versions, NA realm 16.15.1, plus champion sample.

All captures are GET-only, with exact-host allowlist, 10s timeout, bounded retries for transient 429/5xx with exponential backoff and Retry-After, rate limiting, caching, schema validation, dead-letter records, and append-only JSONL with capture timestamp and source URL.

## 5. Data sources rejected or awaiting licensing (not promoted to silver/gold betting features)
- Riot Esports Data / GRID (`https://riotesportsdata.com`) — license_review_required; no collection without written license.
- GRID Open Access (`https://grid.gg/open-access/`) — license_review_required; application not submitted.
- Valve Steam Web API (`https://api.steampowered.com`) — candidate but terms review pending; no key used.
- PandaScore (`https://api.pandascore.co`) — client ready, header-only token, but no approved Bearer token supplied; blocked until plan/terms confirmed.
- EsportsBench (Hugging Face CC BY-SA 3.0 wiki-derived) — research_benchmark_only_not_for_betting_source.
- ESTA CS2 replay dataset — research_only_terms_review_required; replay rights not cleared.
Any source marked `license_review_required` / `terms_review_required` is excluded from production feature store.

## 6. Number of eligible matches
- Latest reproducible slate: `work/silver/polymarket_valorant_slate_2026-08-06.jsonl` — **5 candidates, 0 eligible, 5 rejected**. Every candidate rejected with reason `match-to-contract mapping is unconfirmed` because the capture contains Polymarket contracts but no independently permitted fixture/roster feed. This is fail-closed by design.
- Historical diagnostic corpus spans **3,077 deduplicated settled labels** (1,536 CS2, 385 Dota2, 673 LoL, 483 VALORANT) from 2026-05-25 to 2026-08-03 (70 days) — but these are market labels, not licensed structured history with rosters/patches, so they do not count as eligible pre-match fixtures.

## 7. Number of frozen predictions
- Production store `web/data/engine.sqlite`: **0 predictions, 0 matches, 0 paper_trades** (fresh state after audit; no fabricated live data).
- Deterministic pipeline verification: `build-features --fixtures-input --history-input --as-of 2026-08-03T12:00:00+00:00` appends 1 gold snapshot and `freeze_slate` tests freeze 1 eligible row idempotently — but these are synthetic test fixtures, not production market history.

## 8. Number of accepted predictions
- **0 accepted** in any prospective run. Walk-forward diagnostics on historical labels show **0% acceptance** under the configured selective gate (`min_confidence 0.55`, interval width ≤0.30) on current sparse features, and even the richest Dota sample has only 6 rows at 80% confidence (0.26% coverage). No 100-row accepted subset exists.

## 9. Current prospective-run duration
- No sealed `ProspectiveRunStore` run has been started. Requirements are **500 decisions over ≥90 calendar days with ≥100 accepted predictions** before sealing is permitted; the append-only manifest correctly rejects backfilled decisions and duplicate IDs, and sealing is blocked until targets are met. Status: **0 days, unsealed, UNPROVEN**.

## 10. Accuracy with coverage (historical diagnostics only — not prospective)
- CS2 open-market diagnostic (70.4 days, 1,534 matches, Elo k=24, 30d half-life): **50.46% accuracy at 100% coverage**; majority baseline 50%+ — not an edge.
- CS2 feature model (60/20/20 split, 1,534 matches): **54.87% accuracy at 100% coverage** vs 55.84% majority — below baseline.
- Sealed walk-forward (CS2, 800 train / 200 cal / 200 test ×2, embargo 5): **53.75% accuracy at 100% coverage; 0% accepted** (gate abstains).
- Cross-title Elo audit (deduplicated 3,077 matches): CS2 50.52%, Dota2 56.10%, LoL 59.00%, VALORANT 53.00% (all at 100% coverage).
- Dota 25-page Elo sample (2,328 normalized rows, 73.05 days): **55.41% at 100% coverage; 83.33% at 80% confidence but only 6 rows (0.26% coverage)** — not meaningful.
- Dota feature walk-forward (1,200 train / 300 cal / 2×400 test, embargo 20): **59.13% at 100% coverage; 0% accepted**.

No accepted subset reaches 90% accuracy with meaningful coverage. Coverage is always reported alongside accuracy.

## 11. ECE, Brier, log loss (historical diagnostics)
- Initial CS2 Elo (1,534): ECE **0.0594**, Brier 0.2503, LogLoss 0.6937.
- CS2 feature model (1,534): ECE **0.0302**, Brier 0.2493, LogLoss 0.6921 (fails ECE <0.03 gate).
- Sealed walk-forward all-rows (400 test): ECE **0.0711**, Brier 0.2527, LogLoss 0.8594.
- Cross-title Elo: CS2 ECE 0.0587 Brier 0.2503; Dota2 ECE 0.0225 Brier 0.2401; LoL ECE 0.0557 Brier 0.2408; VAL ECE 0.0308 Brier 0.2456.
- Dota Elo sample (2,328): ECE **0.0285** (only metric that passes gate, but accuracy far below 90%), Brier 0.2449, LogLoss 0.6826.
- Dota Glicko (2,328): ECE **0.1029**, Brier 0.2565, LogLoss 0.7187.
- Dota feature walk-forward (800 test): ECE **0.0563**, Brier 0.2384, LogLoss 0.7096 (fails calibration gate).

**No sealable prospective run has ECE <0.03 together with high accuracy and coverage.**

## 12. ROI with fees/slippage (after-cost)
- No sealed prospective paper window exists, so **no ROI can be reported as evidence**. The paper simulator is implemented to walk executable ask levels (YES and NO), skip zero-priced levels, apply Polymarket `shares × feeRate × p × (1−p)` and Kalshi explicit schedules, plus slippage/latency, and handle VOIDs as stake return. The offline demo (`esports_engine.cli demo`) shows the simulator API but is synthetic and not market evidence.

## 13. 95% confidence intervals
- Implemented: `grouped_bootstrap_accuracy_ci` and ROI CIs grouped by tournament/event, reproducible with embargo handling; web `/api/performance` exposes `accepted_accuracy_ci` and `roi_ci`.
- Current state: **CIs are computable but empty/uninformative with 0 accepted predictions**; diagnostic walk-forwards produce CIs over 400 test rows that do not meet coverage/accuracy gates. Lower bound of ROI CI is not positive.

## 14. Profit concentration
- **UNPROVEN / not computed** — requires a qualifying accepted sample. The engine computes `profit_concentration` by title/team/tournament/price bucket and enforces the ≤35% gate in `evaluate_release_gate`, but with 0 accepted trades the metric is zero/undefined and reported as not meeting the gate.

## 15. Release gates (each: PASS / FAIL / UNPROVEN)
- Paper-only operation & lawful source policy: **PASS** (no live-order/wallet routes; source registry provenance captured).
- Point-in-time game-only features & recursive market-feature rejection (17 tokens): **PASS** for boundary (future timestamps and `price`/`odds`/`spread`/`bid`/`ask`/`volume`/`liquidity`/`closing_line`/`market_probability`/`market_id`/`trade_count`/`settlement_price` fail closed).
- Independent calibrated probability & held-out isotonic/conformal: **Partial/PASS for plumbing**, but **UNPROVEN** for live edge (needs licensed features + prospective data).
- Daily eligible slate with explicit rejections: **PASS** (0 eligible correctly reported, no silent drops).
- Frozen predictions immutable + quote-before-resolution ordering: **PASS** (idempotent freeze, conflicting retry fails).
- Post-freeze market comparison (executable asks, YES/NO, depth/spread/fees/slippage/latency, PASS reason, fractional Kelly caps): **PASS** for paper simulation.
- Paper ledger & replay (append-only, VOID-aware, prospective-run manifest with backfill/duplicate rejection): **PASS** for integrity.
- Chronological tournament-aware walk-forward + leakage audits (future-feature probes, alias collision, duplicate, contract-resolution, postponed/canceled, best-of, VOID, timestamp perturbation): **PASS** for implementation; **UNPROVEN** for 90-day prospective evidence.
- **500 decisions over 90 calendar days**: **UNPROVEN / FAIL** (have 3,077 historical labels over ~70 days, but 0 prospective decisions).
- **≥100 accepted predictions**: **UNPROVEN / FAIL** (0 accepted).
- **≥90% accepted accuracy with coverage**: **UNPROVEN / FAIL** (best diagnostic is 83.33% on 6 rows; sealed walk-forward 0% acceptance).
- **ECE <0.03 together with high accuracy**: **UNPROVEN / FAIL** (only Dota Elo sample passes ECE at 0.0285, but accuracy is 55.41%).
- **Positive paper ROI after all costs + positive lower 95% ROI CI**: **UNPROVEN** (no qualifying run).
- **95% CIs for accuracy & ROI**: **PASS** for computation, **UNPROVEN** for positive lower bound.
- **Profit concentration ≤35% per title/team/tournament/price bucket**: **UNPROVEN** (no accepted profits to measure).
- **Meaningful coverage across multiple titles/tournaments/patches/price ranges**: **UNPROVEN / FAIL** (coverage exists only in diagnostics, not in a qualifying prospective run).

**Overall release gate: UNPROVEN.** The system correctly remains in paper-trading mode.

## 16. Known blockers
1. No written license for GRID/Riot structured match/roster/patch/player feeds — needed for point-in-time features beyond the sparse placeholder set.
2. No approved PandaScore token/plan for historical fixtures and statistics — blocks title-specific roster continuity and map/patch features.
3. No Valve/Steam key or approved OpenDota terms for production roster/patch history beyond the bounded 25-page sample.
4. Historical executable order-book snapshots at 1–5 min pre-match intervals not yet collected; only one CS2 probe and four Polymarket books exist.
5. No sealed 90-day prospective paper run has been started (requires items 1–4 plus scheduled jobs for match refresh, roster/patch refresh, market snapshots, freeze, resolution, metrics, and source-health monitoring).

## 17. Next safe action (no live orders)
1. Submit provider applications using `outputs/provider-access-request-drafts.md` (GRID, Riot, PandaScore) and record written decisions in `config/source_registry.json` before any production collection.
2. Upon approval, run licensed historical ingests into bronze → normalized silver (`NormalizedGameRecord`/`NormalizedFixture`) with stable IDs and roster/patch/tournament metadata, then build point-in-time gold snapshots (`GoldFeatureStore`) with two-clock filtering (`played_at < T` and `captured_at ≤ T`).
3. Build daily slates via `build-slate --contracts-input --fixtures-input --day YYYY-MM-DD` and freeze every eligible match via `DailyPredictionWorkflow` + `TitleModelRegistry` (no cross-title fallback).
4. Start a named `ProspectiveRunStore` and use the post-freeze paper scanner (`append_decision`) to collect executable quotes only after `p_game` is frozen, 1–5 min snapshots until `scheduled_start`.
5. Run the sealed 90-day, ≥500-decision window with tournament-aware embargoes; publish `ReleaseGateReport` with grouped CIs and profit-concentration breakdowns. Keep the engine in paper mode until every gate passes.

---
*This report is not a claim of accuracy or profitability. It is a reproducible audit: no data was fabricated, no probe was repeated against the same test period to tune results, and the ROI/accuracy targets are reported as UNPROVEN where evidence is missing.*
