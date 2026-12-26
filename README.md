# Esports Prediction-Market Engine

This repository is a read-only research and paper-trading scaffold. Its game-only probability estimate is separated from market prices: model features may not contain Kalshi, Polymarket, sportsbook, or closing-price data. Prices are used after prediction to evaluate executable edge.

## Current implementation

- Immutable, typed match and market-snapshot records.
- GET-only connector boundary with host allowlisting, request timeouts, and rate limiting.
- Time-decayed Elo and Glicko-style uncertainty-aware baselines, a dependency-free hierarchical Bayesian partial-pooling component, and a deterministic paper backtester.
- Probability calibration, uncertainty/abstention, conservative edge checks, and fractional-Kelly sizing.
- Separate executable YES and NO quote evaluation after the game-only probability is frozen.
- Cursor/offset pagination, append-only JSONL provenance output, embargoed walk-forward folds, and explicit release-gate reports.
- Leakage-resistant point-in-time feature validation hooks.
- Fail-closed PandaScore/OpenDota normalizers that preserve stable team/player IDs, game-versus-series structure, rosters, patches, and provider capture timestamps before feature generation.
- A point-in-time gold-feature pipeline that applies both event-time and source-capture-time filters, derives game-only rest/schedule/format/patch/roster features, and freezes through the title-specific forecaster.
- An idempotent daily prediction workflow that joins eligible slate rows to independent fixtures, uses the title registry, and persists feature-source provenance with each frozen forecast.
- Read-only Riot Data Dragon patch/realm metadata capture for League version alignment.
- No credentials, wallets, order placement, account creation, CAPTCHA handling, or paywall bypass.
- An optional read-only PandaScore adapter exists for a provider-approved Bearer token; no token is stored in this repository or required for the demo.
- A paper-only Node/TypeScript monitor lives in `web/`: persistent SQLite tables, idempotent daily-slate ingestion, pre-match freeze validation, append-only quote/outcome events, replay endpoints, a responsive dashboard shell with shadcn-style Card/Badge/Button primitives, and a Chart.js calibration surface.
- `PreMatchForecaster` freezes and persists each title-specific game-only forecast; `TitleModelRegistry` prevents a model trained for one title from silently serving another. The append-only paper ledger records side, expected value, conservative stake, liquidity, and costs.

## Local smoke test

```bash
PYTHONPATH=src python3 -m esports_engine.cli demo
# Read-only, append-only Kalshi collection:
PYTHONPATH=src python3 -m esports_engine.cli collect-kalshi --series KXCS2GAME --status open --output work/raw/cs2-pages.jsonl
# Bounded executable-book capture for already-resolved tickers:
PYTHONPATH=src python3 -m esports_engine.cli collect-kalshi-orderbooks --tickers TICKER1,TICKER2 --output work/raw/book-pages.jsonl
# Bounded Polymarket CLOB capture for already-resolved asset IDs:
PYTHONPATH=src python3 -m esports_engine.cli collect-polymarket-orderbooks --asset-ids ASSET1,ASSET2 --output work/raw/poly-book-pages.jsonl
# PandaScore requires an approved token in the environment; it never appears in the URL or output:
PANDASCORE_TOKEN=... PYTHONPATH=src python3 -m esports_engine.cli collect-pandascore --videogame-slug csgo --status finished --output work/raw/pandascore-cs2-pages.jsonl
# OpenDota professional matches are bounded and read-only; review source terms before use:
PYTHONPATH=src python3 -m esports_engine.cli collect-opendota --max-pages 2 --output work/raw/opendota-pro-pages.jsonl
# For a deliberately partial sample, opt in explicitly and keep it marked as truncated:
PYTHONPATH=src python3 -m esports_engine.cli collect-opendota --max-pages 1 --allow-truncated --output work/raw/opendota-pro-sample.jsonl
# Fetch richer fields only for explicitly selected match IDs:
PYTHONPATH=src python3 -m esports_engine.cli collect-opendota --match-ids 8928050264,8927998383 --output work/raw/opendota-match-details.jsonl
# Polymarket tag collection is read-only; validate the provider's tag slug first.
PYTHONPATH=src python3 -m esports_engine.cli collect-polymarket --tag-slug esports --output work/raw/polymarket-esports-pages.jsonl
# Summarize a paper ledger (no live account access):
PYTHONPATH=src python3 -m esports_engine.cli ledger-summary --output work/paper/paper.jsonl
# Join strict market contracts to an independently normalized fixture feed:
PYTHONPATH=src python3 -m esports_engine.cli build-slate --contracts-input work/silver/contracts.jsonl --fixtures-input work/silver/fixtures.jsonl --day 2026-08-04 --output work/silver/slate.jsonl
# Build replayable point-in-time gold features from approved fixture/history captures:
PYTHONPATH=src python3 -m esports_engine.cli build-features --fixtures-input work/silver/fixtures.jsonl --history-input work/silver/history.jsonl --as-of 2026-08-03T12:00:00+00:00 --output work/gold/features.jsonl
# Inspect a named prospective paper run (append-only; no live orders):
PYTHONPATH=src python3 -m esports_engine.cli prospective-summary --prospective-input work/paper/prospective.jsonl --run-id run-2026-08-03
```

The demo is synthetic and does not contact an exchange. Production connectors require a source/license review and must remain read-only until a separate legal and risk approval.

Current implementation status and unmet release gates are recorded in [outputs/implementation-status.md](outputs/implementation-status.md).

## Monitor dashboard

```bash
cd web
npm run dev
```

Open `http://127.0.0.1:8787`. The monitor has no live-order, wallet, account,
or credential routes. It exposes `GET /api/slate`, `GET /api/predictions`,
`GET /api/replay/:prediction_id`, and `GET /api/performance`, plus explicit
paper-only POST routes for slate ingestion, prediction freezing, quote capture,
post-freeze decision persistence, and result resolution. Performance responses
include accepted-subset accuracy and ROI confidence intervals. SQLite
persistence is append-only for prediction, decision, paper-fill, and resolution
history; injected scheduled-job definitions cover match refresh, pre-match data,
market snapshots, freezes, official resolutions, and metrics.
The test suite exercises timestamp freezing, model/market separation,
idempotency, replay, outcome resolution, side-aware fills, and leak prevention
(102 Python tests and 5 web tests at the current revision).

The structured-feed normalizers are library-only by design: a provider page must first be captured by an approved GET-only connector, then normalized and quality-checked before it can enter the silver/gold feature layers.

## Evidence standard

Do not claim 90% accepted accuracy until a sealed prospective paper-trading set contains at least 500 decisions over 90 days, at least 100 accepted predictions, and the calibration, ROI, confidence-interval, coverage, concentration, and leakage gates pass. Accuracy without coverage and after-cost P&L is insufficient.

## Data and use restrictions

Use official or expressly licensed feeds first. Preserve provenance and timestamps. Do not scrape around authentication, paywalls, CAPTCHAs, rate limits, or access controls. Do not use private or leaked information. Check exchange rules, jurisdiction, age, and responsible-use requirements before any financial activity.
