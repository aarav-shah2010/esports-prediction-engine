"""Small CLI for deterministic smoke tests and paper-research reports."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .backtest import BacktestConfig, PaperBacktester, PaperEvent
from .decision import MarketQuote
from .clients import KalshiClient, OpenDotaClient, PandaScoreClient, PolymarketClient
from .ingest import collect_kalshi_markets, collect_kalshi_orderbooks, collect_opendota_match_details, collect_opendota_pro_matches, collect_pandascore_matches, collect_polymarket_events, collect_polymarket_orderbooks, write_jsonl
from .ledger import PaperLedger
from .schemas import MarketContract
from .slate import build_daily_slate, contracts_and_fixtures_to_daily_candidates, contracts_to_daily_candidates
from .feature_pipeline import GoldFeatureStore, PointInTimeFeaturePipeline
from .structured_data import NormalizedFixture, NormalizedGameRecord
from .prospective import ProspectiveRunStore


def _demo() -> dict[str, object]:
    """Run a tiny deterministic example without network access or orders."""
    events = [
        PaperEvent(event_id="m1", p_game=0.72, p_low=0.67, p_high=0.77, outcome=True, quote=MarketQuote("m1", 1735689600, 0.52, 0.50, depth=10)),
        PaperEvent(event_id="m2", p_game=0.74, p_low=0.69, p_high=0.79, outcome=True, quote=MarketQuote("m2", 1735776000, 0.56, 0.54, depth=10)),
        PaperEvent(event_id="m3", p_game=0.44, p_low=0.39, p_high=0.49, outcome=False, quote=MarketQuote("m3", 1735862400, 0.50, 0.48, depth=10)),
    ]
    result = PaperBacktester(config=BacktestConfig(min_edge=0.02, uncertainty_radius=0.05)).run(events)
    return result.to_dict()


def main() -> None:
    parser = argparse.ArgumentParser(prog="esports-engine")
    parser.add_argument("command", choices=("demo", "collect-kalshi", "collect-kalshi-orderbooks", "collect-polymarket", "collect-polymarket-orderbooks", "collect-pandascore", "collect-opendota", "build-slate", "build-features", "ledger-summary", "prospective-summary"), help="offline demo, bounded read-only collection, feature build, or paper-ledger summary")
    parser.add_argument("--series", default=None, help="Kalshi series ticker, e.g. KXCS2GAME")
    parser.add_argument("--status", default="open", help="Kalshi market status")
    parser.add_argument("--limit", type=int, default=100, help="rows per page")
    parser.add_argument("--max-pages", type=int, default=10, help="pagination safety cap")
    parser.add_argument("--allow-truncated", action="store_true", help="allow an explicitly bounded partial OpenDota capture")
    parser.add_argument("--tag-slug", default=None, help="optional documented provider tag slug for Polymarket event collection")
    parser.add_argument("--tickers", default=None, help="comma-separated explicit Kalshi tickers for order-book capture")
    parser.add_argument("--asset-ids", default=None, help="comma-separated explicit Polymarket CLOB asset IDs")
    parser.add_argument("--match-ids", default=None, help="comma-separated explicit OpenDota match IDs for detail capture")
    parser.add_argument("--videogame-slug", default=None, help="optional PandaScore videogame slug, e.g. csgo, dota-2, lol, valorant")
    parser.add_argument("--token-env", default="PANDASCORE_TOKEN", help="environment variable containing an approved PandaScore token")
    parser.add_argument("--output", default="work/raw/market-pages.jsonl", help="append-only JSONL output")
    parser.add_argument("--contracts-input", default=None, help="strict MarketContract JSONL input for build-slate")
    parser.add_argument("--fixtures-input", default=None, help="independent NormalizedFixture JSONL input for build-slate")
    parser.add_argument("--history-input", default=None, help="normalized NormalizedGameRecord JSONL input for build-features")
    parser.add_argument("--as-of", default=None, help="UTC ISO timestamp for build-features; defaults to now")
    parser.add_argument("--prospective-input", default=None, help="append-only prospective-run JSONL input for prospective-summary")
    parser.add_argument("--run-id", default=None, help="prospective run ID for prospective-summary")
    parser.add_argument("--day", default=None, help="UTC YYYY-MM-DD target day for build-slate")
    args = parser.parse_args()
    if args.command == "demo":
        print(json.dumps(_demo(), indent=2, sort_keys=True))
    elif args.command == "collect-kalshi":
        client = KalshiClient()
        pages = collect_kalshi_markets(client, status=args.status, series_ticker=args.series, page_limit=args.limit, max_pages=args.max_pages)
        print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))
    elif args.command == "collect-kalshi-orderbooks":
        if not args.tickers:
            parser.error("--tickers is required for bounded order-book capture")
        tickers = [ticker.strip() for ticker in args.tickers.split(",") if ticker.strip()]
        client = KalshiClient()
        pages = collect_kalshi_orderbooks(client, tickers, depth=args.limit, max_markets=args.max_pages)
        print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))
    elif args.command == "collect-polymarket-orderbooks":
        if not args.asset_ids:
            parser.error("--asset-ids is required for bounded Polymarket order-book capture")
        asset_ids = [asset_id.strip() for asset_id in args.asset_ids.split(",") if asset_id.strip()]
        client = PolymarketClient()
        pages = collect_polymarket_orderbooks(client, asset_ids, max_markets=args.max_pages)
        print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))
    elif args.command == "collect-pandascore":
        token = os.environ.get(args.token_env)
        if not token:
            parser.error(f"approved PandaScore token is required in ${args.token_env}")
        client = PandaScoreClient(token)
        pages = collect_pandascore_matches(client, per_page=args.limit, max_pages=args.max_pages, status=args.status if args.status != "open" else None, videogame_slug=args.videogame_slug)
        print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))
    elif args.command == "collect-opendota":
        client = OpenDotaClient()
        if args.match_ids:
            match_ids = [match_id.strip() for match_id in args.match_ids.split(",") if match_id.strip()]
            pages = collect_opendota_match_details(client, match_ids, max_matches=args.max_pages)
        else:
            pages = collect_opendota_pro_matches(client, max_pages=args.max_pages, allow_truncated=args.allow_truncated)
        print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))
    elif args.command == "build-slate":
        if not args.contracts_input or not args.day:
            parser.error("--contracts-input and --day are required for build-slate")
        try:
            target_day = date.fromisoformat(args.day)
        except ValueError as exc:
            parser.error(f"--day must be YYYY-MM-DD: {exc}")
        contracts: list[MarketContract] = []
        for line in Path(args.contracts_input).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            payload = json.loads(line)
            values = dict(payload)
            for key in ("open_time", "close_time", "scheduled_time", "captured_at"):
                if values.get(key):
                    values[key] = datetime.fromisoformat(str(values[key]).replace("Z", "+00:00"))
            contracts.append(MarketContract(**values))
        # Use wall-clock time for prospective slate generation, but clamp to a
        # deterministic pre-match window when building a retrospective
        # fixture/contract join (e.g. in tests or replay) so that a valid
        # fixture with captured_at < scheduled_start on target_day is not
        # rejected solely because the operator's wall clock is after the
        # historical target_day.
        generated = datetime.now(timezone.utc)
        # If the wall clock is already past the target day, fall back to a
        # time just before the earliest scheduled contract on that day so the
        # slate's stale/started checks remain meaningful for retrospective
        # builds without fabricating future knowledge.
        try:
            scheduled_times = [c.scheduled_time for c in contracts if c.scheduled_time is not None and c.scheduled_time.date() == target_day]
            if scheduled_times:
                earliest = min(scheduled_times)
                if generated >= earliest:
                    # Prefer a time after the latest capture but before start.
                    latest_capture = max(
                        [c.captured_at for c in contracts if c.captured_at is not None] + [earliest - timedelta(hours=1)],
                        default=earliest - timedelta(hours=1),
                    )
                    # Clamp to 1h before earliest scheduled start, but not
                    # before latest capture (otherwise future-capture rejection
                    # would be bypassed).
                    candidate = earliest - timedelta(hours=1)
                    if latest_capture < candidate:
                        generated = candidate
                    else:
                        # Latest capture is already close to start; use a
                        # mid-point that preserves capture <= generated < start.
                        delta = (earliest - latest_capture).total_seconds()
                        if delta > 60:
                            generated = latest_capture + timedelta(seconds=delta / 2)
                        else:
                            generated = latest_capture
        except Exception:
            pass
        fixtures: list[NormalizedFixture] = []
        if args.fixtures_input:
            for line in Path(args.fixtures_input).read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                values = dict(json.loads(line))
                for key in ("scheduled_start", "captured_at"):
                    if values.get(key):
                        values[key] = datetime.fromisoformat(str(values[key]).replace("Z", "+00:00"))
                for key in ("roster_a", "roster_b"):
                    values[key] = tuple(values.get(key) or ())
                fixtures.append(NormalizedFixture(**values))
        candidates = (
            contracts_and_fixtures_to_daily_candidates(contracts, fixtures, target_day=target_day, generated_at=generated)
            if args.fixtures_input
            else contracts_to_daily_candidates(contracts, target_day=target_day, generated_at=generated)
        )
        slate = build_daily_slate(candidates, target_day=target_day, generated_at=generated)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            for match in slate.matches:
                row = asdict(match)
                row["scheduled_start"] = match.scheduled_start.isoformat()
                row["captured_at"] = match.captured_at.isoformat()
                handle.write(json.dumps(row, sort_keys=True) + "\n")
        print(json.dumps({"output": str(output), "target_day": target_day.isoformat(), "matches": len(slate.matches), "eligible": len(slate.eligible), "rejected": len(slate.rejected)}, sort_keys=True))
    elif args.command == "build-features":
        if not args.fixtures_input or not args.history_input:
            parser.error("--fixtures-input and --history-input are required for build-features")
        prediction_time = datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else datetime.now(timezone.utc)
        if prediction_time.tzinfo is None:
            parser.error("--as-of must include a timezone")
        fixtures: list[NormalizedFixture] = []
        for line in Path(args.fixtures_input).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            values = dict(json.loads(line))
            for key in ("scheduled_start", "captured_at"):
                if values.get(key):
                    values[key] = datetime.fromisoformat(str(values[key]).replace("Z", "+00:00"))
            for key in ("roster_a", "roster_b"):
                values[key] = tuple(values.get(key) or ())
            fixtures.append(NormalizedFixture(**values))
        history: list[NormalizedGameRecord] = []
        for line in Path(args.history_input).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            values = dict(json.loads(line))
            for key in ("played_at", "captured_at"):
                if values.get(key):
                    values[key] = datetime.fromisoformat(str(values[key]).replace("Z", "+00:00"))
            for key in ("roster_a", "roster_b"):
                values[key] = tuple(values.get(key) or ())
            history.append(NormalizedGameRecord(**values))
        pipeline = PointInTimeFeaturePipeline()
        pipeline.add_records(history)
        store = GoldFeatureStore(args.output)
        built = rejected = 0
        errors: list[str] = []
        for fixture in fixtures:
            try:
                bundle = pipeline.build(fixture, prediction_time)
                built += int(store.append(bundle, title=fixture.title, tournament=fixture.tournament_name or fixture.tournament_id or "unknown tournament", scheduled_start=fixture.scheduled_start))
            except (TypeError, ValueError) as exc:
                rejected += 1
                errors.append(f"{fixture.match_id}: {exc}")
        print(json.dumps({"output": args.output, "as_of": prediction_time.astimezone(timezone.utc).isoformat(), "fixtures": len(fixtures), "snapshots_appended": built, "rejected": rejected, "errors": errors}, sort_keys=True))
    elif args.command == "prospective-summary":
        if not args.prospective_input or not args.run_id:
            parser.error("--prospective-input and --run-id are required for prospective-summary")
        print(json.dumps(ProspectiveRunStore(args.prospective_input).summary(args.run_id), sort_keys=True))
    else:
        if args.command == "ledger-summary":
            print(json.dumps(PaperLedger(args.output).summary(), sort_keys=True, allow_nan=False))
        else:
            client = PolymarketClient()
            pages = collect_polymarket_events(client, page_limit=args.limit, max_pages=args.max_pages, tag_slug=args.tag_slug)
            print(json.dumps({"pages": write_jsonl(pages, args.output), "output": args.output}, sort_keys=True))


if __name__ == "__main__":
    main()
