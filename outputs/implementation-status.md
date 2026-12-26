# Implementation status

## Completed in this slice

- Read-only, exact-host HTTPS clients for Kalshi and Polymarket market data.
- Immutable market, order-book, trade, contract, API-page, and source-provenance schemas.
- Cursor/offset pagination helpers and append-only JSONL provenance output.
- Polymarket event collection uses the documented `tag_slug` filter and exposes read-only `/sports` metadata discovery; returned events still require independent esports contract resolution.
- Sequential Elo and Glicko-style uncertainty-aware rating baselines, game-only NumPy logistic model, deterministic dependency-free gradient-boosted stump matchup model, hierarchical Bayesian logistic partial-pooling component, weighted game-only ensemble, held-out isotonic calibration, conformal intervals, and selective abstention.
- Market-comparison layer with conservative edge, cost, liquidity, spread, mapping, time-to-close, fractional-Kelly controls, and separate YES/NO side evaluation.
- Paper simulator that walks ask levels, accounts for fees, handles voids, and reports coverage and ROI-related fields.
- Paper simulator safely skips zero-priced non-executable levels instead of producing infinite shares or dividing by zero.
- Append-only paper-trading ledger and CLI summary for the required prospective run.
- Ledger now has an idempotent `append_decision` bridge that records every paper BET/PASS recommendation, side, reason, conservative stake, shares, estimated costs, break-even probability, edge, depth, spread, model version, and source URL without order placement.
- Paper-only scanner orchestrates frozen game probabilities plus normalized quotes into ledger records; it exposes no order, wallet, or account operation.
- Walk-forward fold generation, embargo support, future-feature fail-closed checks, bootstrap confidence intervals, and explicit release-gate reporting.
- Reusable sealed walk-forward runner: fresh model per fold, held-out isotonic/conformal calibration, selective gate, and all/accepted metrics.
- Walk-forward runner can validate and fail closed on non-monotone event timestamps before fitting folds.
- Runner exercised on 400 untouched CS2 test rows; all-row accuracy was 53.75%, while the configured uncertainty gate accepted 0%, confirming that the current feature set cannot support high-confidence paper signals.
- Conservative entity alias resolution and point-in-time feature vectors.
- Participant-relative side-split feature logic with a regression test for team-B history.
- Exact best-of-series probability aggregation from map-level probabilities, with early stopping and format validation.
- Fail-closed Kalshi match-contract resolver that rejects ambiguous/non-winner questions.
- Raw market-row quality report for duplicate IDs, missing questions, invalid prices, and time-order errors.
- Historical label normalization deduplicates overlapping pagination captures by provider market ticker before grouping YES/NO legs.
- Quality checks now parse timestamps and reject invalid or timezone-naive open/close fields instead of comparing raw strings.
- Match-level quality checks now reject duplicate IDs, invalid participant/winner links, missing/naive timestamps, negative/non-numeric scores, and tied winner labels.
- Expanded the source registry with PandaScore (historical-plan candidate), EsportsBench (CC BY-SA research benchmark only), and ESTA (replay-feature research only); none is ingested for betting use before terms review.
- Added a read-only PandaScore client for approved-token fixtures, tournaments, matches, and title-specific games; tokens stay in request headers and are never persisted in URLs or raw provenance.
- Added bounded page-numbered PandaScore match ingestion with append-only provenance; it is ready for an approved token/plan but has not been called without one.
- Added a `collect-pandascore` CLI path that reads a token only from an explicitly named environment variable and never emits it.
- Added a read-only OpenDota professional-match client and bounded match-ID cursor collector; network capture is deferred while the source remains terms-review-only.
- Added source-health events/summaries for request success, failure codes, latency, row counts, and last-success tracking; health JSONL contains no URLs or credentials.
- PandaScore authorization headers are excluded from client representations, preventing accidental token leakage in diagnostics.
- Quote-specific provider fee helpers for Polymarket's documented nonlinear taker formula and explicit (versioned) fee schedules; no live fee schedule is hard-coded.
- Execution-policy units are explicit: `MarketQuote.depth` is executable shares/contracts, with dollar thresholds converted at the quoted ask.
- Read-only Kalshi acquisition captured current open CS2/Dota 2/LoL/VALORANT markets and four pages of settled CS2 winner contracts.
- Bounded explicit-ticker Kalshi order-book capture command with append-only provenance, depth limits, duplicate suppression, and no discovery/order methods.
- Provider-normalized Kalshi order books convert NO bids to executable YES asks in Decimal arithmetic; one live read-only probe is documented, with no profitability inference.
- Provider-normalized Polymarket CLOB token books now map direct bid/ask levels into the same immutable snapshot schema; one non-esports public token probe validated the adapter.
- Bounded explicit-asset Polymarket CLOB capture command mirrors the Kalshi book collector and remains GET-only.
- Public GET clients retry bounded transient transport/429/5xx failures with exponential backoff while failing closed on non-retryable errors.
- Contract resolver accepted 372/375 open esports rows; the three rejected rows were explicit `Tie` outcomes, intentionally excluded from the two-team winner model.
- Initial point-in-time CS2 feature baseline evaluated on a chronological holdout; results are documented separately.
- Offline demo and the current passing `unittest` suite (102 tests, including the title data-readiness gate, structured-feed normalizers, batch rejection accounting, rate-limit retry handling, Polymarket resolution, unique contract-to-match alignment, executable-book quote conversion, binary YES/NO quote evaluation, Glicko sequential uncertainty updates, prediction-log freezing, contract-to-slate rejection, slate eligibility, grouped accuracy confidence intervals, executable release-gate computation, recursive market-feature rejection, idempotent freeze persistence, tournament-aware folds, feature provenance, append-only gold snapshots, daily workflow dispatch, build-features CLI replay, boosted matchup modeling, post-freeze quote-window enforcement, and append-only prospective-run coverage/sealing).
- Cross-title diagnostic baseline now covers 3,077 deduplicated parsed CS2/Dota 2/League of Legends/VALORANT labels; see [outputs/cross-title-baseline-report.md](cross-title-baseline-report.md).
- Walk-forward smoke evidence is in [outputs/walk-forward-runner-report.md](walk-forward-runner-report.md).
- Title-entry readiness is evaluated in [outputs/data-readiness-report.md](data-readiness-report.md); current public labels do not satisfy the structured-history, roster, patch, and market-match requirements for any title.
- Added fail-closed PandaScore/OpenDota structured-feed normalizers: they retain provider IDs, child-game winners, series/tournament IDs, rosters, map/patch fields, timezone-aware play times, and raw capture time; parent-series winners are not copied onto multiple maps.
- Added regression coverage for ambiguous opponents, canceled matches, missing child winners, roster-side assignment, patch preservation, and provider timestamps.
- Captured one bounded, read-only OpenDota professional-match page (100 rows) through the official endpoint; all 100 normalized successfully, with stable team IDs and timestamps. The page currently supplies no player rosters and is retained as research-only evidence pending terms review.
- Added an explicit `allow_truncated` opt-in to bounded OpenDota collection so partial samples cannot be mistaken for complete pagination; the captured page and normalization statistics are documented in [outputs/opendota-normalization-report.md](opendota-normalization-report.md).
- Added explicit-ID OpenDota detail capture; two current matches normalized with 5+5 player IDs, patch values, series IDs, and league IDs. The validation sample is documented in [outputs/opendota-detail-report.md](opendota-detail-report.md) and is not treated as a performance result.
- OpenDota source health is documented in [outputs/opendota-rate-limit-report.md](opendota-rate-limit-report.md): a larger bounded attempt received HTTP 429 and was stopped without evasion; the client now honors `Retry-After` when provided.
- The 25-page OpenDota sample now has a game-only Elo audit in [outputs/opendota-baseline-report.md](opendota-baseline-report.md): 55.41% all-row accuracy and 83.33% at 80% confidence on only six rows. This is diagnostic evidence, not a release gate.
- The same OpenDota sample has a Glicko-style uncertainty baseline in [outputs/opendota-glicko-baseline-report.md](opendota-glicko-baseline-report.md): 55.71% accuracy, Brier 0.2565, and ECE 0.1029. It does not pass the calibration or selective-prediction gates.
- A point-in-time Dota feature walk-forward is documented in [outputs/opendota-feature-walk-forward-report.md](opendota-feature-walk-forward-report.md): 59.13% accuracy on 800 untouched rows, ECE 0.0563, and 0% selective coverage. It is not a tradable result.
- Added batch normalizer results that preserve page counts, raw/accepted counts, and every rejection reason for reproducible source-quality audits.
- Polymarket title-tag discovery and four explicit Valorant CLOB books are documented in [outputs/polymarket-esports-discovery-report.md](polymarket-esports-discovery-report.md); a false-positive `lcs` tag was rejected and no book was used as a game-model feature.
- Added a read-only Riot Data Dragon connector and captured a 496-entry patch/version registry; it is documented in [outputs/riot-patch-registry-report.md](riot-patch-registry-report.md) and does not substitute for licensed match/roster data.
- Extended contract resolution to Polymarket JSON-encoded outcomes/token IDs and BO3/BO5/map-winner questions; the captured Valorant page accepted 107 contracts and rejected props, totals, malformed timestamps, and non-match markets.
- Added scheduled-time-aware contract schemas and a fail-closed contract-to-structured-match alignment gate; no current Polymarket Valorant contract is promoted without a unique permitted match record.
- Added a provider-neutral `snapshot_to_market_quote` bridge that rejects mismatched IDs and empty asks, uses executable ask depth, and never substitutes midpoint/last-trade prices.
- The bridge correctly treats Polymarket's YES token ID as the executable book identity while retaining the parent market ID for the decision/ledger record; the two captured YES books remain unconfirmed until structured-match alignment succeeds.
- Added `PredictionRecord`/`PredictionLogStore` for immutable pre-match feature snapshots, post-freeze market quote events, outcome resolution, replay filters, and append-only JSONL persistence. Freezing rejects post-start timestamps and recursively rejects market-derived feature keys.
- Added `DailySlate`/`build_daily_slate` to retain every same-day candidate while failing closed on ambiguous mappings, stale/future captures, canceled matches, and unconfirmed lineups.
- Added `contracts_to_daily_candidates` and a reproducible `build-slate` CLI path. On the captured August 6 Valorant slate it deduplicates five series candidates and correctly promotes zero because no independently permitted fixture/roster mapping is available; evidence is in [outputs/daily-slate-capture-2026-08-06.md](daily-slate-capture-2026-08-06.md).
- Added a Node 25 TypeScript-compatible monitor in `web/` backed by persistent SQLite tables for matches (source ID/URL and capture time), predictions, market snapshots, prediction events, paper trades, source health, and observable job runs. It provides idempotent slate/freeze/quote/resolve routes, replay and performance APIs, a responsive dashboard skeleton with shadcn-style Card/Badge/Button primitives and a Chart.js calibration surface, plus injected scheduled-job definitions for refresh, snapshot, freeze, resolution, and metric tasks; it has no live-order routes.
- The monitor now has an idempotent post-freeze decision route that validates frozen probabilities, records YES/NO executable quote details, cost components, reasons, and optional paper fills. Performance derives accepted decisions from these post-freeze records, reports after-cost risk metrics plus an external market Brier baseline, and excludes VOID outcomes from accuracy denominators.
- The paper backtester now walks separate YES and NO ask books, resolves NO-side winners correctly, and records side on each simulated trade.
- Added `NormalizedFixture`/`normalize_pandascore_fixture(_pages)` and `link_contract_to_fixture`. `build-slate` can now accept an independently captured normalized-fixture JSONL, preserve stable provider IDs/rosters/patch/tournament metadata, and promote a contract only after a unique participant/title/time join.
- Added `PointInTimeFeaturePipeline`/`FeatureBundle` to convert normalized completed-game history plus an independently captured fixture into a deterministic gold snapshot. It filters on both `played_at < as_of` and `captured_at <= as_of`, derives rest/schedule density/format/patch/roster features, preserves source timestamps, and can freeze through `PreMatchForecaster` without reading a market quote.
- Added `DailyPredictionWorkflow` to freeze every eligible slate row with a registered title-specific forecaster, reject missing independent fixtures without fabricating a probability, and retry idempotently through the append-only prediction log.
- Added an append-only `GoldFeatureStore` and `build-features` CLI path for replayable point-in-time feature snapshots from approved fixture/history JSONL captures.
- Added `ProspectiveRunManifest`/`ProspectiveRunStore` and a `prospective-summary` CLI path. The paper scanner can now append every evaluated BET/PASS/WATCH decision to a named, timestamp-validated run; duplicate decisions are idempotent, backfilled decisions are rejected, and sealing is blocked until the 500-decision/90-day/100-accepted thresholds are reached.
- Prediction records now persist normalized feature-capture timestamps and source IDs; the web monitor persists the same provenance fields and rejects future feature timestamps.
- The walk-forward runner now supports explicit tournament/stage groups and removes test rows whose event group was already present in training or calibration. The web performance report now exposes ECE, Brier score, log loss, model/date/team breakdowns, and profit concentration.
- The Python prediction-log/slate/forecast/backtest/model/fixture/feature-pipeline/workflow/prospective-run tests and the web API/job tests pass; the Python suite now has 102 passing tests and the web suite has 5 passing tests. TypeScript and browser-script syntax checks also pass.
- Added `PreMatchForecaster.freeze_and_persist` and an explicit `TitleModelRegistry` for CS2, Dota 2, League of Legends, and VALORANT. Each title must register its own game-only forecaster; there is no cross-title fallback.
- Paper-ledger records now persist expected value alongside conservative edge, break-even probability, depth, spread, side, and reason.
- Release evaluation now exposes a reproducible grouped-bootstrap accuracy CI and the monitor reports accepted-subset accuracy/ROI CIs. The CI remains informational until a prospective paper set exists.
- The application boundary, tables, API routes, leak guards, and scheduled-job contract are summarized in [outputs/monitor-architecture.md](monitor-architecture.md).
- The current requirement-by-requirement audit is in [outputs/objective-audit-2026-08-03.md](objective-audit-2026-08-03.md).

## Not yet achieved

The 70–90% accepted-accuracy and positive-after-cost ROI release gates are **not proven**. The expanded settled corpus contains 1,536 CS2 and 673 League of Legends matches (about 70 days); it lacks the required 90-day prospective run, historical executable books, and licensed roster/patch/player features. The initial CS2 feature model achieved 54.87% on its untouched test window, below the 55.84% majority baseline. The new dashboard is an application skeleton until permitted feeds populate its database. No accuracy or profitability claim is made.

## Next authorized work

1. Complete provider applications and written source/license review for each feed in `config/source_registry.json`.
2. Acquire permitted historical match, roster, patch, tournament, and market-order-book data.
3. Build title-specific point-in-time feature tables and entity resolution.
4. Run sealed tournament-aware walk-forward evaluation and at least 90 days of paper trading.
5. Recompute `ReleaseGateReport`; keep the system in paper mode unless every gate passes.

Provider-access request drafts are prepared in [outputs/provider-access-request-drafts.md](provider-access-request-drafts.md); they have not been submitted.
