# Esports Prediction-Market Engine: Research and Implementation Plan

## 1. Objective and non-negotiable definition of success

Build a research and decision-support engine for pre-match esports winner markets on Kalshi and Polymarket. Begin in paper-trading mode. The engine estimates a calibrated win probability, compares it with the executable market price, and produces **BET / PASS** recommendations with uncertainty and a maximum safe stake. It does not promise 90% accuracy and it does not automatically trade in the first release.

The headline target is **85–90% accuracy on the model's highest-confidence accepted subset**, not on every match. Coverage must always be reported beside accuracy. Profitability is judged after fees, spread, slippage, latency, voids, and resolution rules.

Release gates:

- Positive out-of-sample expected value and realized paper P&L after all costs.
- Calibration error (ECE) below 0.03 and Brier score better than both Elo and market-price baselines.
- At least 500 paper decisions across at least 90 calendar days, including multiple patches and tournaments.
- Lower bound of the 95% confidence interval for ROI above zero.
- No single game, team, tournament, or price bucket responsible for more than 35% of profits.
- No live-money use by a minor or where prediction-market participation is unlawful or prohibited.

## 2. Scope: start narrow, then expand

Do not build one universal model for every esport. Each title has different patches, formats, maps, sides, rosters, and telemetry. Start with the titles that have dense structured data and repeatable professional competition:

1. CS2 — map pool, map-specific team strength, side splits, LAN/online, roster stability.
2. Dota 2 — draft/patch sensitivity, player and team ratings, tournament tier, side and series format.
3. League of Legends — patch, side, league strength, roster, champion-draft and objective-control features.
4. VALORANT — map pool, attack/defense splits, roster and agent composition; add only after data licensing is clear.

Create one model per title and one small market-comparison layer. Add other games only when they pass a data-readiness score: at least 10,000 historical maps or 3,000 series, stable entity identifiers, reliable timestamps, roster history, patch/version data, and a sufficient number of matching prediction markets.

## 3. Data strategy

### A. Prediction-market data

Collect from official public APIs wherever possible:

- Kalshi: market/event metadata, rules, status, bid books, trades, volume, open/close times, and settlement. Its public REST market-data endpoints do not require authentication; use WebSockets only when authentication and use are approved.
- Polymarket: event/market/outcome identifiers, token IDs, prices, order books, trades, liquidity, rules, timestamps, and resolution.

Store immutable order-book snapshots at 1–5 minute intervals pre-match and faster only where the official interface and rate limits allow. A prediction must be joined to the price that was actually executable at that timestamp, never the final or closing price observed later.

### B. Match and telemetry data

Preferred source hierarchy:

1. Publisher/tournament official feeds and APIs.
2. Licensed official-data distributors such as GRID.
3. Open APIs and replay parsing where the license permits the intended use.
4. Public websites only with explicit permission, robots/terms compliance, conservative rate limits, attribution, and a documented provenance record.

Candidate sources:

- Riot official esports data / GRID for League of Legends and VALORANT.
- GRID Open Access for research prototypes in CS2 and Dota 2; obtain commercial/betting-use permission before production.
- Valve/Steam Web API and OpenDota for Dota 2; parse legally obtained public replay files for richer event timelines.
- Official tournament feeds, publisher patch notes, team announcements, and public roster registries.
- Licensed schedule/results APIs for cross-title identity and roster history.

Do **not** scrape around paywalls, authentication, CAPTCHAs, rate limits, or access controls. Do not use Liquipedia for a betting product without written permission: its current API page says betting-related projects are not accepted. Build a source registry containing owner, URL, fields, license, permitted purpose, rate limits, retention, attribution, and deletion obligations.

### C. Differentiated public signals

The advantage should come from engineering and timestamp discipline, not illicit access:

- Roster continuity, substitute announcements, coach changes, and role swaps.
- Patch age and team/player performance by patch archetype.
- Map veto tendencies and opponent-specific map interactions.
- LAN versus online performance, region, venue, travel distance/time-zone shift, days of rest, match density, and prior-series duration.
- Tournament incentives and format: elimination, group stage, best-of length, seeding, qualification already secured.
- Player-level form with shrinkage, opponent adjustment, and recency decay.
- Public scrim claims, interviews, and social posts as low-trust features only; timestamp, source, confidence, and later retractions must be stored.
- Broadcast-derived draft/map/lineup state for a separate live model, only where rebroadcast/data extraction rights allow it.

Never use private messages, leaked information, doxxed health data, or non-public personal data.

## 4. Data platform and point-in-time correctness

Use a bronze/silver/gold layout:

- Bronze: append-only raw API responses, snapshots, replay files, rules, and source metadata.
- Silver: normalized teams, players, aliases, rosters, matches, maps, patches, tournaments, and market contracts.
- Gold: point-in-time feature tables and labels used by training and inference.

Core services:

- Source connectors with retries, caching, rate limiting, schema checks, and dead-letter queues.
- Entity resolution that maps team aliases, renamed organizations, academy teams, and stand-ins without merging distinct rosters.
- Temporal roster graph with valid-from/valid-to timestamps.
- Contract resolver that maps a market question to the correct match, series format, participants, start time, and resolution rules; ambiguous mappings are rejected.
- Feature store that supports `as_of_time` queries so no future roster, result, closing line, or post-match statistic leaks into training.
- Data-quality monitor for missingness, duplicate matches, impossible scores, time-zone errors, and source disagreements.

Recommended stack: Python, Polars/DuckDB for research, PostgreSQL plus object storage for production, dbt for transforms, Dagster or Prefect for orchestration, MLflow for experiments, and Great Expectations or equivalent validation. Keep raw data reproducible and every model prediction versioned.

## 5. Modeling architecture

Use an ensemble in layers:

1. **Strength prior:** time-decayed Glicko-2, TrueSkill, or Bayesian dynamic ratings at player, roster, team, map, side, region, and tournament-tier levels.
2. **Structured matchup model:** CatBoost or LightGBM using only features available before the quoted price. It handles nonlinear roster, patch, map, rest, and matchup interactions.
3. **Hierarchical Bayesian model:** partial pooling for new teams, small leagues, roster changes, and cross-region uncertainty.
4. **Independent game-probability ensemble:** combine the ratings, structured matchup model, and Bayesian model without any Kalshi, Polymarket, sportsbook, or betting-price feature. This produces the canonical sports estimate `p_game`.
5. **Calibrator:** isotonic, beta, or temperature calibration fitted only on held-out rolling windows and segmented by title/format where sample size permits.
6. **Selective-prediction gate:** abstain when entity mapping is uncertain, lineups are unconfirmed, data is stale, models disagree, the match is on a new patch, liquidity is poor, or uncertainty is too wide.

Market prices are isolated from the predictive model. They are used only after `p_game` is frozen: (a) as an external benchmark during evaluation and (b) by the decision engine to calculate whether the offered contract has enough edge. Maintain an optional market-aware challenger model for research diagnostics, but never substitute its output for the independent game probability in the core strategy.

For series, estimate map-level probabilities and aggregate them with the actual best-of format and veto/draft information. Train separate pre-match and live models; never mix live telemetry into a pre-match backtest.

## 6. Decision and pricing engine

For a YES share offered at executable price `q`, first freeze the independent game-only estimate `p_game` and compute a conservative probability `p_low` from the lower bound of its calibrated uncertainty interval. Only then read the market price. Estimate all-in cost `c` from fees, spread, slippage, and latency.

Only signal a trade when:

`p_low - q - c >= edge_threshold`

Also require minimum depth, maximum spread, confirmed contract mapping, and adequate time before market close. Rank opportunities by conservative expected log growth, not raw confidence. Use fractional Kelly at no more than 0.10–0.25 Kelly, with hard caps per match, team, title, day, and correlated tournament cluster. Paper trading should simulate walking the actual book; midpoint fills are forbidden.

Important: buying at $0.30 and settling at $1.00 is a 233% return on the $0.30 stake, not merely “2x,” but it loses the full $0.30 when wrong. A 30-cent contract needs probability above the all-in break-even level, not 90% confidence.

## 7. Validation protocol

Use tournament-aware, time-ordered walk-forward testing:

- Train on the past, calibrate on the next block, test on a later untouched block.
- Embargo adjacent matches from the same tournament stage to reduce correlated leakage.
- Freeze aliases, rosters, patches, source data, and features exactly as known at prediction time.
- Compare against: naive favorite, title-specific Elo/Glicko, closing market price, and no-vig sportsbook consensus where legally/licensably available.
- Report accuracy, coverage, log loss, Brier score, ECE, calibration curves, precision by confidence bucket, ROI, maximum drawdown, turnover, fill rate, and profit by price/league/title.
- Bootstrap confidence intervals by tournament or event, not by individual map alone.
- Run placebo tests: shuffled labels, future-feature probes, timestamp perturbation, and closing-line removal.
- Run adversarial audits for renamed teams, stand-ins, patch transitions, postponed matches, voids, best-of changes, and incorrect market resolution mappings.

The 85–90% claim is accepted only if it holds on an untouched prospective set, has meaningful coverage disclosed, and beats the market after costs. If it holds only for expensive favorites or fewer than roughly 100 independent decisions, it is not a valid result.

## 8. Agent workstreams

### Agent 1 — Market and compliance

Inventory current esports markets, contract rules, fees, geography/age restrictions, public APIs, rate limits, and terms. Produce the source registry and a written list of forbidden collectors.

### Agent 2 — Data acquisition

Build read-only collectors, immutable snapshots, source-health dashboards, replay ingestion, and provenance. No browser scraping until Agent 1 approves the source and method.

### Agent 3 — Identity and feature engineering

Build canonical IDs, roster history, tournament hierarchy, patch/map tables, and point-in-time feature definitions. Own leakage tests.

### Agent 4 — Baselines and per-title models

Implement Elo/Glicko/TrueSkill baselines, then boosted and Bayesian models. Produce ablations showing the incremental value of each data family.

### Agent 5 — Calibration and uncertainty

Own calibration, conformal/selective prediction, confidence intervals, disagreement rules, and coverage-versus-accuracy curves.

### Agent 6 — Backtest and execution simulator

Replay historical books with latency, partial fills, slippage, fees, market close, voids, and settlement. Independently verify every P&L calculation.

### Agent 7 — Red team and monitoring

Search for leakage, survivorship bias, duplicate matches, bad entity links, stale lineups, suspiciously high results, and data-source outages. Can block release.

## 10. Final go/no-go rule

Go live only if all release gates pass prospectively. Otherwise diagnose by title, league, price bucket, and feature family; improve the data or model and start a new sealed paper-trading window. Never tune repeatedly against the same test period, and never lower the validation standard just to reach a desired 85–90% number.
