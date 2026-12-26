import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createApp, createDatabase } from "../src/server.ts";

class FakeRequest extends EventEmitter {
  method: string;
  url: string;
  constructor(method: string, url: string) { super(); this.method = method; this.url = url; }
  setEncoding(): void {}
}

class FakeResponse {
  statusCode = 200;
  headers: Record<string, string> = {};
  body = "";
  writeHead(status: number, headers: Record<string, string>): void { this.statusCode = status; this.headers = headers; }
  end(payload = ""): void { this.body = String(payload); }
}

type AppHandler = (request: FakeRequest, response: FakeResponse) => Promise<void>;

async function withServer(run: (app: AppHandler) => Promise<void>) {
  const directory = await mkdtemp(join(tmpdir(), "esports-monitor-"));
  const db = createDatabase(join(directory, "test.sqlite"));
  const app = createApp(db) as AppHandler;
  try { await run(app); } finally { db.close(); await rm(directory, { recursive: true, force: true }); }
}

async function request(app: AppHandler, path: string, method = "GET", body?: unknown) {
  const requestObject = new FakeRequest(method, path);
  const responseObject = new FakeResponse();
  const pending = app(requestObject, responseObject);
  if (body !== undefined) {
    queueMicrotask(() => { requestObject.emit("data", JSON.stringify(body)); requestObject.emit("end"); });
  }
  await pending;
  return { status: responseObject.statusCode, body: responseObject.body ? JSON.parse(responseObject.body) : {} };
}

const match = {
  match_id: "m1", title: "valorant", tournament: "Cup", team_a_id: "a", team_a_name: "Alpha", team_b_id: "b", team_b_name: "Beta",
  scheduled_start: "2026-08-04T18:00:00Z", match_format: "BO3", map_context: "veto pending", lineup_status: "CONFIRMED", mapping_confirmed: true, captured_at: "2026-08-04T10:00:00Z",
};

test("daily slate insert is idempotent", async () => withServer(async (app) => {
  const first = await request(app, "/api/slate", "POST", { matches: [match] });
  const second = await request(app, "/api/slate", "POST", { matches: [match] });
  assert.equal(first.status, 200); assert.equal(first.body.inserted, 1); assert.equal(second.body.inserted, 0);
  const quality = await request(app, "/api/quality"); assert.equal(quality.status, 200); assert.equal(quality.body.matches, 1); assert.equal(quality.body.unresolved_mappings, 0); assert.equal(quality.body.unconfirmed_lineups, 0);
}));

test("freeze rejects post-start and market-derived features", async () => withServer(async (app) => {
  await request(app, "/api/slate", "POST", { matches: [match] });
  const basePrediction = { prediction_id: "p1", match_id: "m1", model_version: "v1", scheduled_start: match.scheduled_start, prediction_timestamp: "2026-08-04T17:00:00Z", feature_snapshot: { elo_diff: 25 }, feature_timestamps: ["2026-08-04T16:30:00Z"], source_ids: ["licensed-fixture", "derived-game-data"], p_game: .65, p_low: .58, p_high: .71, confidence: .65, action: "WATCH" };
  const good = await request(app, "/api/predictions/freeze", "POST", basePrediction); assert.equal(good.status, 201);
  const duplicate = await request(app, "/api/predictions/freeze", "POST", basePrediction); assert.equal(duplicate.status, 200); assert.equal(duplicate.body.idempotent, true);
  const leaked = await request(app, "/api/predictions/freeze", "POST", { ...basePrediction, prediction_id: "p2", feature_snapshot: { closing_price: .3 } }); assert.equal(leaked.status, 400);
  const late = await request(app, "/api/predictions/freeze", "POST", { ...basePrediction, prediction_id: "p3", prediction_timestamp: "2026-08-04T19:00:00Z" }); assert.equal(late.status, 400);
  const futureFeature = await request(app, "/api/predictions/freeze", "POST", { ...basePrediction, prediction_id: "p4", feature_timestamps: ["2026-08-04T17:01:00Z"] }); assert.equal(futureFeature.status, 400);
  const beforeCapture = await request(app, "/api/predictions/freeze", "POST", { ...basePrediction, prediction_id: "p5", prediction_timestamp: "2026-08-04T09:00:00Z" }); assert.equal(beforeCapture.status, 400);
}));

test("replay preserves frozen features and outcome resolution is idempotent", async () => withServer(async (app) => {
  await request(app, "/api/slate", "POST", { matches: [match] });
  await request(app, "/api/predictions/freeze", "POST", { prediction_id: "p1", match_id: "m1", model_version: "v1", scheduled_start: match.scheduled_start, prediction_timestamp: "2026-08-04T17:00:00Z", feature_snapshot: { elo_diff: 25 }, p_game: .65, p_low: .58, p_high: .71, confidence: .65, action: "BET" });
  await request(app, "/api/predictions/p1/quote", "POST", { snapshot_id: "book-1", observed_at: "2026-08-04T17:05:00Z", provider: "polymarket", quote: { yes_ask: .3, depth: 10 } });
  const beforeFreeze = await request(app, "/api/predictions/p1/quote", "POST", { snapshot_id: "book-before", observed_at: "2026-08-04T16:59:00Z", provider: "polymarket", quote: { yes_ask: .3, depth: 10 } }); assert.equal(beforeFreeze.status, 400);
  const afterStart = await request(app, "/api/predictions/p1/quote", "POST", { snapshot_id: "book-after", observed_at: "2026-08-04T18:01:00Z", provider: "polymarket", quote: { yes_ask: .3, depth: 10 } }); assert.equal(afterStart.status, 400);
  const first = await request(app, "/api/predictions/p1/resolve", "POST", { final_result: "TEAM_A", resolved_at: "2026-08-04T19:00:00Z", paper_pnl: .12, paper_stake: 1 });
  const second = await request(app, "/api/predictions/p1/resolve", "POST", { final_result: "TEAM_A", resolved_at: "2026-08-04T19:00:00Z", paper_pnl: .12, paper_stake: 1 });
  assert.equal(first.status, 201); assert.equal(second.status, 200); assert.equal(second.body.idempotent, true);
  const replay = await request(app, "/api/replay/p1"); assert.equal(replay.status, 200); assert.equal(replay.body.feature_snapshot.elo_diff, 25); assert.equal(replay.body.market_snapshots.length, 1); assert.equal(replay.body.resolution.final_result, "TEAM_A"); assert.equal(replay.body.future_information_guard.post_match_fields_excluded, true);
  const replayIndex = await request(app, "/api/replay?date=2026-08-04&title=valorant"); assert.equal(replayIndex.status, 200); assert.equal(replayIndex.body.replays.length, 1);
  const performance = await request(app, "/api/performance"); assert.equal(performance.body.accepted_decisions, 1); assert.equal(performance.body.accepted_accuracy, 1); assert.equal(performance.body.accepted_coverage, 1); assert.equal(performance.body.accepted_accuracy_ci.length, 2); assert.equal(performance.body.roi_ci.length, 2); assert.equal(performance.body.ece, .35); assert.ok(Math.abs(performance.body.brier - .1225) < 1e-12); assert.ok(Math.abs(performance.body.market_brier - .49) < 1e-12); assert.equal(performance.body.calibration_curve[0].empirical_accuracy, 1); assert.equal(performance.body.fill_rate, 0); assert.equal(performance.body.max_drawdown, 0);
}));

test("post-freeze decision persists executable quote, costs, side, and paper trade idempotently", async () => withServer(async (app) => {
  await request(app, "/api/slate", "POST", { matches: [match] });
  await request(app, "/api/predictions/freeze", "POST", { prediction_id: "p1", match_id: "m1", model_version: "v1", scheduled_start: match.scheduled_start, prediction_timestamp: "2026-08-04T17:00:00Z", feature_snapshot: { elo_diff: 25 }, p_game: .65, p_low: .58, p_high: .71, confidence: .65, action: "WATCH" });
  const body = {
    quote_id: "book-1", observed_at: "2026-08-04T17:05:00Z", provider: "polymarket",
    quote: { yes_ask: .30, yes_bid: .28, depth: 10 },
    decision: { action: "BET", side: "YES", p_game: .65, p_low: .58, p_high: .71, executable_price: .30, expected_value: .27, edge: .27, break_even_probability: .30, max_paper_stake: 2, depth: 10, spread: .02, reason: "accepted", fees_per_share: .01, slippage_per_share: .002, latency_per_share: .001, estimated_execution_cost_per_share: .013 },
    paper_trade: { paper_trade_id: "trade-1", stake: 2, fees: .02, slippage: .004, latency: .002 },
  };
  const first = await request(app, "/api/predictions/p1/decision", "POST", body);
  const second = await request(app, "/api/predictions/p1/decision", "POST", body);
  assert.equal(first.status, 201); assert.equal(first.body.paper_trade_inserted, true); assert.equal(second.status, 200); assert.equal(second.body.idempotent, true);
  const late = await request(app, "/api/predictions/p1/decision", "POST", { ...body, quote_id: "book-late", observed_at: "2026-08-04T19:00:00Z" });
  assert.equal(late.status, 400);
  const history = await request(app, "/api/predictions");
  assert.equal(history.body.predictions[0].latest_decision.action, "BET");
  assert.equal(history.body.predictions[0].latest_decision.side, "YES");
  await request(app, "/api/predictions/p1/resolve", "POST", { final_result: "TEAM_A", resolved_at: "2026-08-04T19:00:00Z", paper_pnl: .15, paper_stake: 2 });
  const performance = await request(app, "/api/performance");
  assert.equal(performance.body.accepted_decisions, 1);
  assert.equal(performance.body.accepted_accuracy, 1);
  assert.ok(Array.isArray(performance.body.breakdowns.title));
  assert.ok(Array.isArray(performance.body.breakdowns.model_version));
  assert.ok(Array.isArray(performance.body.breakdowns.date));
  assert.ok(performance.body.profit_concentration.title >= 0);
  const filtered = await request(app, "/api/performance?date_from=2026-08-04&date_to=2026-08-04&title=valorant");
  assert.equal(filtered.body.decisions, 1);
  const invalidFilter = await request(app, "/api/performance?date_from=not-a-date");
  assert.equal(invalidFilter.status, 400);
  const replay = await request(app, "/api/replay/p1");
  assert.equal(replay.body.market_snapshots[0].payload.decision.expected_value, .27);
}));
