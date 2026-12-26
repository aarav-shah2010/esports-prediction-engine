import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { readFile } from "node:fs/promises";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { DatabaseSync } from "node:sqlite";

type JsonObject = Record<string, unknown>;

const here = dirname(fileURLToPath(import.meta.url));
const webRoot = resolve(here, "..");
const publicRoot = join(webRoot, "public");
const dataRoot = join(webRoot, "data");
mkdirSync(dataRoot, { recursive: true });
const databasePath = process.env.ESPORTS_DB_PATH || join(dataRoot, "engine.sqlite");

const FORBIDDEN_FEATURE_TOKENS = ["price", "odds", "quote", "bid", "ask", "spread", "market", "book", "closing", "implied", "volume", "liquidity", "trade_count", "trade-count", "settlement", "closing_line", "market_probability", "market_id"];

export function createDatabase(path = databasePath): DatabaseSync {
  const db = new DatabaseSync(path);
  db.exec(`
    PRAGMA journal_mode = WAL;
    PRAGMA foreign_keys = ON;
    CREATE TABLE IF NOT EXISTS matches (
      match_id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      tournament TEXT NOT NULL,
      team_a_id TEXT NOT NULL,
      team_a_name TEXT NOT NULL,
      team_b_id TEXT NOT NULL,
      team_b_name TEXT NOT NULL,
      scheduled_start TEXT NOT NULL,
      match_format TEXT NOT NULL DEFAULT '',
      map_context TEXT NOT NULL DEFAULT '',
      lineup_status TEXT NOT NULL,
      mapping_confirmed INTEGER NOT NULL DEFAULT 0,
      captured_at TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'ELIGIBLE',
      rejection_reason TEXT NOT NULL DEFAULT '',
      source_id TEXT NOT NULL DEFAULT 'unknown',
      source_url TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS predictions (
      prediction_id TEXT PRIMARY KEY,
      match_id TEXT NOT NULL REFERENCES matches(match_id),
      model_version TEXT NOT NULL,
      prediction_timestamp TEXT NOT NULL,
      scheduled_start TEXT NOT NULL,
      lineup_snapshot_json TEXT NOT NULL,
      feature_snapshot_json TEXT NOT NULL,
      feature_timestamps_json TEXT NOT NULL DEFAULT '[]',
      source_ids_json TEXT NOT NULL DEFAULT '[]',
      p_game REAL NOT NULL,
      p_low REAL NOT NULL,
      p_high REAL NOT NULL,
      confidence REAL NOT NULL,
      influential_factors_json TEXT NOT NULL,
      action TEXT NOT NULL,
      expected_value REAL,
      max_paper_stake REAL NOT NULL DEFAULT 0,
      status TEXT NOT NULL,
      rejection_reason TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS prediction_events (
      event_id INTEGER PRIMARY KEY AUTOINCREMENT,
      prediction_id TEXT NOT NULL REFERENCES predictions(prediction_id),
      event_type TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE(prediction_id, event_type)
    );
    CREATE TABLE IF NOT EXISTS market_snapshots (
      snapshot_id TEXT PRIMARY KEY,
      prediction_id TEXT NOT NULL REFERENCES predictions(prediction_id),
      observed_at TEXT NOT NULL,
      provider TEXT NOT NULL,
      payload_json TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS paper_trades (
      paper_trade_id TEXT PRIMARY KEY,
      prediction_id TEXT NOT NULL REFERENCES predictions(prediction_id),
      action TEXT NOT NULL,
      stake REAL NOT NULL,
      pnl REAL,
      side TEXT NOT NULL DEFAULT 'YES',
      quote_id TEXT NOT NULL DEFAULT '',
      executable_price REAL NOT NULL DEFAULT 0,
      expected_value REAL,
      edge REAL,
      break_even_probability REAL,
      fees REAL NOT NULL DEFAULT 0,
      slippage REAL NOT NULL DEFAULT 0,
      latency REAL NOT NULL DEFAULT 0,
      depth REAL NOT NULL DEFAULT 0,
      spread REAL,
      reason TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS source_health (
      source_id TEXT PRIMARY KEY,
      status TEXT NOT NULL,
      last_success_at TEXT,
      latency_ms REAL,
      detail TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS job_runs (
      job_name TEXT NOT NULL,
      dedupe_key TEXT NOT NULL,
      status TEXT NOT NULL,
      started_at TEXT NOT NULL,
      completed_at TEXT,
      detail TEXT NOT NULL DEFAULT '',
      retry_count INTEGER NOT NULL DEFAULT 0,
      input_count INTEGER NOT NULL DEFAULT 0,
      output_count INTEGER NOT NULL DEFAULT 0,
      rejection_count INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY (job_name, dedupe_key)
    );
  `);
  // Lightweight forward migrations keep a local database usable after an
  // application upgrade without rewriting historical rows.
  for (const statement of [
    "ALTER TABLE matches ADD COLUMN source_id TEXT NOT NULL DEFAULT 'unknown'",
    "ALTER TABLE matches ADD COLUMN source_url TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE predictions ADD COLUMN feature_timestamps_json TEXT NOT NULL DEFAULT '[]'",
    "ALTER TABLE predictions ADD COLUMN source_ids_json TEXT NOT NULL DEFAULT '[]'",
    "ALTER TABLE paper_trades ADD COLUMN side TEXT NOT NULL DEFAULT 'YES'",
    "ALTER TABLE paper_trades ADD COLUMN quote_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE paper_trades ADD COLUMN executable_price REAL NOT NULL DEFAULT 0",
    "ALTER TABLE paper_trades ADD COLUMN expected_value REAL",
    "ALTER TABLE paper_trades ADD COLUMN edge REAL",
    "ALTER TABLE paper_trades ADD COLUMN break_even_probability REAL",
    "ALTER TABLE paper_trades ADD COLUMN fees REAL NOT NULL DEFAULT 0",
    "ALTER TABLE paper_trades ADD COLUMN slippage REAL NOT NULL DEFAULT 0",
    "ALTER TABLE paper_trades ADD COLUMN latency REAL NOT NULL DEFAULT 0",
    "ALTER TABLE paper_trades ADD COLUMN depth REAL NOT NULL DEFAULT 0",
    "ALTER TABLE paper_trades ADD COLUMN spread REAL",
    "ALTER TABLE paper_trades ADD COLUMN reason TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE job_runs ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE job_runs ADD COLUMN input_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE job_runs ADD COLUMN output_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE job_runs ADD COLUMN rejection_count INTEGER NOT NULL DEFAULT 0",
  ]) {
    try { db.exec(statement); } catch { /* column already exists */ }
  }
  return db;
}

function nowIso(): string {
  return new Date().toISOString();
}

function parseBody(request: IncomingMessage): Promise<JsonObject> {
  return new Promise((resolveBody, reject) => {
    let raw = "";
    request.setEncoding("utf8");
    request.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 2_000_000) reject(new Error("request body too large"));
    });
    request.on("end", () => {
      try {
        resolveBody(raw ? JSON.parse(raw) : {});
      } catch {
        reject(new Error("request body must be valid JSON"));
      }
    });
    request.on("error", reject);
  });
}

function writeJson(response: ServerResponse, status: number, payload: unknown): void {
  response.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    "access-control-allow-origin": "*",
  });
  response.end(JSON.stringify(payload));
}

function writeError(response: ServerResponse, status: number, message: string): void {
  writeJson(response, status, { error: message });
}

function requiredText(body: JsonObject, key: string): string {
  const value = String(body[key] ?? "").trim();
  if (!value) throw new Error(`${key} is required`);
  return value;
}

function iso(value: unknown, key: string): string {
  const parsed = new Date(String(value ?? ""));
  if (!Number.isFinite(parsed.getTime())) throw new Error(`${key} must be an ISO timestamp`);
  return parsed.toISOString();
}

function assertGameOnly(value: unknown, path = "feature_snapshot"): void {
  if (Array.isArray(value)) {
    value.forEach((item, index) => assertGameOnly(item, `${path}[${index}]`));
    return;
  }
  if (!value || typeof value !== "object") return;
  for (const [key, child] of Object.entries(value as JsonObject)) {
    if (FORBIDDEN_FEATURE_TOKENS.some((token) => key.toLowerCase().includes(token))) {
      throw new Error(`market-derived feature is forbidden: ${path}.${key}`);
    }
    assertGameOnly(child, `${path}.${key}`);
  }
}

function probability(body: JsonObject, key: string): number {
  const value = Number(body[key]);
  if (!Number.isFinite(value) || value < 0 || value > 1) throw new Error(`${key} must be in [0, 1]`);
  return value;
}

function timestampArray(body: JsonObject, key: string, predictionTimestamp: string): string[] {
  const raw = body[key] == null ? [] : body[key];
  if (!Array.isArray(raw)) throw new Error(`${key} must be an array`);
  const predictionMs = new Date(predictionTimestamp).getTime();
  return raw.map((value) => iso(value, `${key} entry`)).map((value) => {
    if (new Date(value).getTime() > predictionMs) throw new Error(`${key} contains a future timestamp`);
    return value;
  });
}

function finiteNumber(value: unknown, key: string): number {
  const number = Number(value);
  if (!Number.isFinite(number)) throw new Error(`${key} must be finite`);
  return number;
}

function validatePostFreezeDecision(prediction: JsonObject, decisionValue: unknown): JsonObject {
  if (!decisionValue || typeof decisionValue !== "object" || Array.isArray(decisionValue)) throw new Error("decision must be an object");
  const decision = decisionValue as JsonObject;
  const action = String(decision.action ?? "").toUpperCase();
  const side = String(decision.side ?? "YES").toUpperCase();
  if (!["BET", "WATCH", "PASS"].includes(action)) throw new Error("decision action must be BET, WATCH, or PASS");
  if (!["YES", "NO"].includes(side)) throw new Error("decision side must be YES or NO");
  for (const key of ["p_game", "p_low", "p_high"] as const) {
    if (decision[key] != null && finiteNumber(decision[key], key) !== Number(prediction[key])) throw new Error(`decision ${key} must match frozen prediction`);
  }
  const executablePrice = finiteNumber(decision.executable_price, "executable_price");
  const breakEven = finiteNumber(decision.break_even_probability, "break_even_probability");
  const maxStake = finiteNumber(decision.max_paper_stake, "max_paper_stake");
  const depth = finiteNumber(decision.depth, "depth");
  const expectedValue = finiteNumber(decision.expected_value, "expected_value");
  if (executablePrice < 0 || executablePrice > 1 || breakEven < 0 || breakEven > 1 || maxStake < 0 || depth < 0) throw new Error("decision price/stake/depth fields are invalid");
  for (const key of ["edge", "fees_per_share", "slippage_per_share", "latency_per_share", "estimated_execution_cost_per_share", "fee_rate", "kelly_fraction"] as const) {
    if (decision[key] != null && !Number.isFinite(Number(decision[key]))) throw new Error(`decision ${key} must be finite`);
  }
  if (decision.spread != null && (finiteNumber(decision.spread, "spread") < 0)) throw new Error("decision spread must be non-negative");
  return {
    ...decision,
    action,
    side,
    executable_price: executablePrice,
    expected_value: expectedValue,
    break_even_probability: breakEven,
    max_paper_stake: maxStake,
    depth,
  };
}

function bootstrapGroupedRatio(groups: Array<{ numerator: number; denominator: number }>, samples = 2000, seed = 7): [number, number] | null {
  if (!groups.length || groups.some((group) => group.denominator <= 0 || !Number.isFinite(group.numerator) || !Number.isFinite(group.denominator))) return null;
  let state = seed >>> 0;
  const random = () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = Math.imul(state ^ state >>> 15, 1 | state);
    value ^= value + Math.imul(value ^ value >>> 7, 61 | value);
    return ((value ^ value >>> 14) >>> 0) / 4294967296;
  };
  const estimates: number[] = [];
  for (let draw = 0; draw < samples; draw += 1) {
    let numerator = 0;
    let denominator = 0;
    for (let index = 0; index < groups.length; index += 1) {
      const selected = groups[Math.floor(random() * groups.length)];
      numerator += selected.numerator;
      denominator += selected.denominator;
    }
    estimates.push(numerator / denominator);
  }
  estimates.sort((a, b) => a - b);
  return [estimates[Math.floor(estimates.length * 0.025)], estimates[Math.floor(estimates.length * 0.975)]];
}

function confidenceBucket(value: number): string {
  if (value < 0.60) return "0.50-0.59";
  if (value < 0.70) return "0.60-0.69";
  if (value < 0.80) return "0.70-0.79";
  if (value < 0.90) return "0.80-0.89";
  return "0.90-1.00";
}

function priceBucket(value: unknown): string {
  const price = Number(value);
  if (!Number.isFinite(price) || price < 0 || price > 1) return "unknown";
  if (price < 0.25) return "0.00-0.24";
  if (price < 0.50) return "0.25-0.49";
  if (price < 0.75) return "0.50-0.74";
  return "0.75-1.00";
}

function marketPayload(row: JsonObject): JsonObject {
  try {
    return JSON.parse(String(row.market_json || "{}")) as JsonObject;
  } catch {
    return {};
  }
}

function executablePrice(row: JsonObject): number | null {
  const payload = marketPayload(row);
  const decision = payload.decision && typeof payload.decision === "object" ? payload.decision as JsonObject : payload;
  const quote = payload.quote && typeof payload.quote === "object" ? payload.quote as JsonObject : payload;
  for (const value of [decision.executable_price, quote.executable_price, quote.yes_ask, quote.no_ask, quote.ask]) {
    const number = Number(value);
    if (Number.isFinite(number) && number >= 0 && number <= 1) return number;
  }
  return null;
}

function marketYesProbability(row: JsonObject): number | null {
  const payload = marketPayload(row);
  const quote = payload.quote && typeof payload.quote === "object" ? payload.quote as JsonObject : payload;
  for (const value of [quote.yes_ask, quote.yes_bid, quote.yes_price]) {
    const number = Number(value);
    if (Number.isFinite(number) && number >= 0 && number <= 1) return number;
  }
  const decision = payload.decision && typeof payload.decision === "object" ? payload.decision as JsonObject : null;
  if (decision) {
    const number = Number(decision.executable_price);
    if (Number.isFinite(number) && number >= 0 && number <= 1) return String(decision.side || "YES").toUpperCase() === "NO" ? 1 - number : number;
  }
  return null;
}

function marketBrierScore(rows: JsonObject[]): number | null {
  const scored = rows.map((row) => ({ row, probability: marketYesProbability(row) })).filter((item) => item.probability !== null);
  if (!scored.length) return null;
  return scored.reduce((sum, item) => {
    const label = Number(JSON.parse(String(item.row.resolution_json)).final_result === "TEAM_A");
    return sum + (Number(item.probability) - label) ** 2;
  }, 0) / scored.length;
}

function calibrationEce(rows: JsonObject[], bins = 10): number | null {
  if (!rows.length) return null;
  let weighted = 0;
  for (let index = 0; index < bins; index += 1) {
    const low = index / bins;
    const high = (index + 1) / bins;
    const bucket = rows.filter((row) => {
      const probability = Number(row.p_game);
      return Number.isFinite(probability) && probability >= low && (index === bins - 1 ? probability <= high : probability < high);
    });
    if (!bucket.length) continue;
    const meanProbability = bucket.reduce((sum, row) => sum + Number(row.p_game), 0) / bucket.length;
    const meanLabel = bucket.reduce((sum, row) => sum + Number(JSON.parse(String(row.resolution_json)).final_result === "TEAM_A"), 0) / bucket.length;
    weighted += bucket.length / rows.length * Math.abs(meanProbability - meanLabel);
  }
  return weighted;
}

function calibrationCurve(rows: JsonObject[], bins = 10): JsonObject[] {
  const curve: JsonObject[] = [];
  for (let index = 0; index < bins; index += 1) {
    const low = index / bins;
    const high = (index + 1) / bins;
    const bucket = rows.filter((row) => {
      const probability = Number(row.p_game);
      return Number.isFinite(probability) && probability >= low && (index === bins - 1 ? probability <= high : probability < high);
    });
    if (!bucket.length) continue;
    curve.push({
      bucket: `${low.toFixed(2)}-${high.toFixed(2)}`,
      count: bucket.length,
      mean_probability: bucket.reduce((sum, row) => sum + Number(row.p_game), 0) / bucket.length,
      empirical_accuracy: bucket.reduce((sum, row) => sum + Number(JSON.parse(String(row.resolution_json)).final_result === "TEAM_A"), 0) / bucket.length,
    });
  }
  return curve;
}

function brierScore(rows: JsonObject[]): number | null {
  if (!rows.length) return null;
  return rows.reduce((sum, row) => {
    const label = Number(JSON.parse(String(row.resolution_json)).final_result === "TEAM_A");
    return sum + (Number(row.p_game) - label) ** 2;
  }, 0) / rows.length;
}

function logLoss(rows: JsonObject[]): number | null {
  if (!rows.length) return null;
  return rows.reduce((sum, row) => {
    const label = Number(JSON.parse(String(row.resolution_json)).final_result === "TEAM_A");
    const probability = Math.min(1 - 1e-15, Math.max(1e-15, Number(row.p_game)));
    return sum - (label * Math.log(probability) + (1 - label) * Math.log(1 - probability));
  }, 0) / rows.length;
}

function positiveProfitConcentration(rows: JsonObject[], dimension: string, profitByPrediction = new Map<string, number>()): number {
  const groups = new Map<string, number>();
  let positiveTotal = 0;
  for (const row of rows) {
    const resolution = JSON.parse(String(row.resolution_json)) as JsonObject;
    if (resolution.final_result === "VOID") continue;
    const value = Number(profitByPrediction.has(String(row.prediction_id)) ? profitByPrediction.get(String(row.prediction_id)) : resolution.paper_pnl ?? 0);
    if (!Number.isFinite(value) || value <= 0) continue;
    const key = String(row[dimension] || "unknown");
    groups.set(key, (groups.get(key) || 0) + value);
    positiveTotal += value;
  }
  if (positiveTotal <= 0) return 0;
  return Math.max(...groups.values(), 0) / positiveTotal;
}

function matchFromBody(body: JsonObject, createdAt = nowIso()): JsonObject {
  return {
    match_id: requiredText(body, "match_id"),
    title: requiredText(body, "title"),
    tournament: requiredText(body, "tournament"),
    team_a_id: requiredText(body, "team_a_id"),
    team_a_name: requiredText(body, "team_a_name"),
    team_b_id: requiredText(body, "team_b_id"),
    team_b_name: requiredText(body, "team_b_name"),
    scheduled_start: iso(body.scheduled_start, "scheduled_start"),
    match_format: String(body.match_format ?? ""),
    map_context: String(body.map_context ?? ""),
    lineup_status: String(body.lineup_status ?? "UNCONFIRMED").toUpperCase(),
    mapping_confirmed: body.mapping_confirmed === true ? 1 : 0,
    captured_at: iso(body.captured_at, "captured_at"),
    status: String(body.status ?? "ELIGIBLE").toUpperCase(),
    rejection_reason: String(body.rejection_reason ?? ""),
    source_id: String(body.source_id ?? "unknown"),
    source_url: String(body.source_url ?? ""),
    created_at: createdAt,
  };
}

function insertMatch(db: DatabaseSync, match: JsonObject): boolean {
  const existing = db.prepare("SELECT * FROM matches WHERE match_id = ?").get(match.match_id) as JsonObject | undefined;
  if (existing) {
    const comparable = Object.keys(match).filter((key) => key !== "created_at").every((key) => String(existing[key] ?? "") === String(match[key] ?? ""));
    if (!comparable) throw new Error(`match_id already exists with different content: ${match.match_id}`);
    return false;
  }
  db.prepare(`INSERT INTO matches (match_id,title,tournament,team_a_id,team_a_name,team_b_id,team_b_name,scheduled_start,match_format,map_context,lineup_status,mapping_confirmed,captured_at,status,rejection_reason,source_id,source_url,created_at)
    VALUES (@match_id,@title,@tournament,@team_a_id,@team_a_name,@team_b_id,@team_b_name,@scheduled_start,@match_format,@map_context,@lineup_status,@mapping_confirmed,@captured_at,@status,@rejection_reason,@source_id,@source_url,@created_at)`).run(match);
  return true;
}

function publicPrediction(row: JsonObject): JsonObject {
  const prediction = { ...row };
  for (const key of ["lineup_snapshot_json", "feature_snapshot_json", "feature_timestamps_json", "source_ids_json", "influential_factors_json", "resolution_json", "latest_market_json"]) {
    const jsonKey = key.replace("_json", "");
    if (prediction[key] !== undefined && prediction[key] !== null) {
      try { prediction[jsonKey] = JSON.parse(String(prediction[key])); } catch { prediction[jsonKey] = prediction[key]; }
      delete prediction[key];
    }
  }
  if (prediction.latest_market && typeof prediction.latest_market === "object") {
    const latest = prediction.latest_market as JsonObject;
    if (latest.decision && typeof latest.decision === "object") prediction.latest_decision = latest.decision;
    if (latest.quote && typeof latest.quote === "object") prediction.latest_quote = latest.quote;
  }
  prediction.mapping_confirmed = Boolean(prediction.mapping_confirmed);
  return prediction;
}

export function createApp(db = createDatabase()) {
  return async function handler(request: IncomingMessage, response: ServerResponse): Promise<void> {
    if (request.method === "OPTIONS") {
      response.writeHead(204, { "access-control-allow-origin": "*", "access-control-allow-methods": "GET,POST,OPTIONS", "access-control-allow-headers": "content-type" });
      response.end();
      return;
    }
    const url = new URL(request.url || "/", "http://localhost");
    try {
      if (url.pathname === "/api/health" && request.method === "GET") {
        const sources = db.prepare("SELECT * FROM source_health ORDER BY source_id").all();
        const jobs = db.prepare("SELECT * FROM job_runs ORDER BY started_at DESC LIMIT 100").all();
        writeJson(response, 200, { status: "ok", paper_only: true, live_order_routes: false, sources, jobs });
        return;
      }
      if (url.pathname === "/api/quality" && request.method === "GET") {
        const matches = db.prepare("SELECT status, mapping_confirmed, lineup_status, captured_at, scheduled_start FROM matches").all() as JsonObject[];
        const predictions = db.prepare("SELECT status, action FROM predictions").all() as JsonObject[];
        const rejected = matches.filter((row) => String(row.status) !== "ELIGIBLE").length;
        const unresolvedMappings = matches.filter((row) => Number(row.mapping_confirmed) !== 1).length;
        const unconfirmedLineups = matches.filter((row) => String(row.lineup_status) !== "CONFIRMED").length;
        const futureCaptures = matches.filter((row) => new Date(String(row.captured_at)).getTime() > new Date(String(row.scheduled_start)).getTime()).length;
        writeJson(response, 200, {
          matches: matches.length,
          eligible_matches: matches.length - rejected,
          rejected_matches: rejected,
          unresolved_mappings: unresolvedMappings,
          unconfirmed_lineups: unconfirmedLineups,
          future_captures: futureCaptures,
          predictions: predictions.length,
          frozen_predictions: predictions.filter((row) => String(row.status) === "FROZEN").length,
          rejected_predictions: predictions.filter((row) => String(row.status) === "REJECTED").length,
          bet_decisions: predictions.filter((row) => String(row.action) === "BET").length,
        });
        return;
      }
      if (url.pathname === "/api/slate" && request.method === "GET") {
        const day = url.searchParams.get("date") || new Date().toISOString().slice(0, 10);
        const rows = db.prepare(`SELECT m.*, p.prediction_id, p.model_version, p.prediction_timestamp, p.p_game, p.p_low, p.p_high, p.confidence, p.action, p.status AS prediction_status
          , (SELECT s.payload_json FROM market_snapshots s WHERE s.prediction_id = p.prediction_id ORDER BY s.observed_at DESC LIMIT 1) AS latest_market_json
          FROM matches m LEFT JOIN predictions p ON p.prediction_id = (SELECT p2.prediction_id FROM predictions p2 WHERE p2.match_id = m.match_id ORDER BY p2.prediction_timestamp DESC LIMIT 1)
          WHERE substr(m.scheduled_start,1,10) = ? ORDER BY m.scheduled_start`).all(day);
        writeJson(response, 200, { date: day, matches: rows.map((row) => publicPrediction(row as JsonObject)) });
        return;
      }
      if (url.pathname === "/api/slate" && request.method === "POST") {
        const body = await parseBody(request);
        const matches = Array.isArray(body.matches) ? body.matches : [];
        let inserted = 0;
        for (const candidate of matches) {
          if (!candidate || typeof candidate !== "object") throw new Error("each match must be an object");
          inserted += Number(insertMatch(db, matchFromBody(candidate as JsonObject)));
        }
        writeJson(response, 200, { inserted, total: matches.length, idempotent: true });
        return;
      }
      if (url.pathname === "/api/predictions" && request.method === "GET") {
        const rows = db.prepare(`SELECT p.*, m.title, m.tournament, m.team_a_id, m.team_a_name, m.team_b_id, m.team_b_name,
          m.mapping_confirmed, m.lineup_status, e.payload_json AS resolution_json,
          (SELECT s.payload_json FROM market_snapshots s WHERE s.prediction_id = p.prediction_id ORDER BY s.observed_at DESC LIMIT 1) AS latest_market_json
          FROM predictions p JOIN matches m ON m.match_id = p.match_id
          LEFT JOIN prediction_events e ON e.event_id = (SELECT MAX(event_id) FROM prediction_events e2 WHERE e2.prediction_id = p.prediction_id AND e2.event_type = 'RESOLUTION')
          ORDER BY p.prediction_timestamp DESC`).all();
        writeJson(response, 200, { predictions: rows.map((row) => publicPrediction(row as JsonObject)) });
        return;
      }
      if (url.pathname === "/api/predictions/freeze" && request.method === "POST") {
        const body = await parseBody(request);
        const predictionId = requiredText(body, "prediction_id");
        const matchId = requiredText(body, "match_id");
        const scheduled = iso(body.scheduled_start, "scheduled_start");
        const predictionTimestamp = iso(body.prediction_timestamp, "prediction_timestamp");
        if (new Date(predictionTimestamp) >= new Date(scheduled)) throw new Error("prediction must be frozen before scheduled_start");
        const features = body.feature_snapshot ?? {};
        assertGameOnly(features);
        const featureTimestamps = timestampArray(body, "feature_timestamps", predictionTimestamp);
        const rawSourceIds = body.source_ids == null ? [] : body.source_ids;
        if (!Array.isArray(rawSourceIds) || rawSourceIds.some((value) => !String(value).trim())) throw new Error("source_ids must be an array of non-empty values");
        const sourceIds = rawSourceIds.map((value) => String(value));
        const pGame = probability(body, "p_game");
        const pLow = probability(body, "p_low");
        const pHigh = probability(body, "p_high");
        if (pLow > pGame || pGame > pHigh) throw new Error("probability interval is invalid");
        const match = db.prepare("SELECT * FROM matches WHERE match_id = ?").get(matchId) as JsonObject | undefined;
        if (!match) throw new Error("match must be in the daily slate before freezing");
        if (String(match.scheduled_start) !== scheduled) throw new Error("prediction scheduled_start does not match the slate");
        if (new Date(predictionTimestamp) < new Date(String(match.captured_at))) throw new Error("prediction cannot precede the slate/source capture");
        if (String(match.status) !== "ELIGIBLE" || Number(match.mapping_confirmed) !== 1 || String(match.lineup_status) !== "CONFIRMED") {
          throw new Error("match is not eligible: mapping and confirmed lineup are required");
        }
        const action = String(body.action ?? "WATCH").toUpperCase();
        if (!["BET", "WATCH", "PASS"].includes(action)) throw new Error("action must be BET, WATCH, or PASS");
        const stake = Number(body.max_paper_stake ?? 0);
        if (!Number.isFinite(stake) || stake < 0) throw new Error("max_paper_stake must be finite and non-negative");
        const payload: JsonObject = {
          prediction_id: predictionId,
          match_id: matchId,
          model_version: requiredText(body, "model_version"),
          prediction_timestamp: predictionTimestamp,
          scheduled_start: scheduled,
          lineup_snapshot_json: JSON.stringify(body.lineup_snapshot ?? {}),
          feature_snapshot_json: JSON.stringify(features),
          feature_timestamps_json: JSON.stringify(featureTimestamps),
          source_ids_json: JSON.stringify(sourceIds),
          p_game: pGame,
          p_low: pLow,
          p_high: pHigh,
          confidence: probability(body, "confidence"),
          influential_factors_json: JSON.stringify(Array.isArray(body.influential_factors) ? body.influential_factors : []),
          action,
          expected_value: body.expected_value == null ? null : Number(body.expected_value),
          max_paper_stake: stake,
          status: String(body.status ?? "FROZEN").toUpperCase(),
          rejection_reason: String(body.rejection_reason ?? ""),
          created_at: nowIso(),
        };
        const existing = db.prepare("SELECT * FROM predictions WHERE prediction_id = ?").get(predictionId) as JsonObject | undefined;
        if (existing) {
          const same = ["match_id", "model_version", "prediction_timestamp", "feature_snapshot_json", "feature_timestamps_json", "source_ids_json", "p_game", "p_low", "p_high", "confidence", "action"].every((key) => String(existing[key]) === String(payload[key]));
          if (!same) { writeError(response, 409, "prediction_id already exists with different content"); return; }
          writeJson(response, 200, { inserted: false, idempotent: true, prediction: publicPrediction(existing) });
          return;
        }
        db.prepare(`INSERT INTO predictions (prediction_id,match_id,model_version,prediction_timestamp,scheduled_start,lineup_snapshot_json,feature_snapshot_json,feature_timestamps_json,source_ids_json,p_game,p_low,p_high,confidence,influential_factors_json,action,expected_value,max_paper_stake,status,rejection_reason,created_at)
          VALUES (@prediction_id,@match_id,@model_version,@prediction_timestamp,@scheduled_start,@lineup_snapshot_json,@feature_snapshot_json,@feature_timestamps_json,@source_ids_json,@p_game,@p_low,@p_high,@confidence,@influential_factors_json,@action,@expected_value,@max_paper_stake,@status,@rejection_reason,@created_at)`).run(payload);
        writeJson(response, 201, { inserted: true, idempotent: true, prediction: publicPrediction(payload) });
        return;
      }
      const quoteMatch = url.pathname.match(/^\/api\/predictions\/([^/]+)\/quote$/);
      if (quoteMatch && request.method === "POST") {
        const predictionId = decodeURIComponent(quoteMatch[1]);
        const prediction = db.prepare("SELECT * FROM predictions WHERE prediction_id = ?").get(predictionId) as JsonObject | undefined;
        if (!prediction) throw new Error("unknown prediction_id");
        const body = await parseBody(request);
        const snapshotId = requiredText(body, "snapshot_id");
        const observedAt = iso(body.observed_at, "observed_at");
        const provider = requiredText(body, "provider");
        if (new Date(observedAt) <= new Date(String(prediction.prediction_timestamp))) throw new Error("market quote must be observed after prediction freeze");
        if (new Date(observedAt) >= new Date(String(prediction.scheduled_start))) throw new Error("market quote must be captured before scheduled_start");
        const quote = body.quote ?? body;
        if (!quote || typeof quote !== "object" || Array.isArray(quote)) throw new Error("quote must be an object");
        const payloadJson = JSON.stringify(quote);
        const existing = db.prepare("SELECT * FROM market_snapshots WHERE snapshot_id = ?").get(snapshotId) as JsonObject | undefined;
        if (existing) {
          if (String(existing.prediction_id) !== predictionId || String(existing.observed_at) !== observedAt || String(existing.provider) !== provider || String(existing.payload_json) !== payloadJson) {
            writeError(response, 409, "snapshot_id already exists with different content");
            return;
          }
          writeJson(response, 200, { inserted: false, idempotent: true });
          return;
        }
        db.prepare("INSERT INTO market_snapshots (snapshot_id,prediction_id,observed_at,provider,payload_json) VALUES (?,?,?,?,?)").run(snapshotId, predictionId, observedAt, provider, payloadJson);
        writeJson(response, 201, { inserted: true, idempotent: true });
        return;
      }
      const decisionMatch = url.pathname.match(/^\/api\/predictions\/([^/]+)\/decision$/);
      if (decisionMatch && request.method === "POST") {
        const predictionId = decodeURIComponent(decisionMatch[1]);
        const prediction = db.prepare("SELECT * FROM predictions WHERE prediction_id = ?").get(predictionId) as JsonObject | undefined;
        if (!prediction) throw new Error("unknown prediction_id");
        const body = await parseBody(request);
        const quoteId = requiredText(body, "quote_id");
        const observedAt = iso(body.observed_at, "observed_at");
        const provider = requiredText(body, "provider");
        if (new Date(observedAt) < new Date(String(prediction.prediction_timestamp))) throw new Error("market quote must be observed after prediction freeze");
        if (new Date(observedAt) >= new Date(String(prediction.scheduled_start))) throw new Error("market quote must be captured before scheduled_start");
        const decision = validatePostFreezeDecision(prediction, body.decision);
        const quote = body.quote ?? {};
        if (!quote || typeof quote !== "object" || Array.isArray(quote)) throw new Error("quote must be an object");
        const paperTrade = body.paper_trade == null ? null : body.paper_trade;
        if (paperTrade !== null && (typeof paperTrade !== "object" || Array.isArray(paperTrade))) throw new Error("paper_trade must be an object");
        const payload = { quote, decision, paper_trade: paperTrade };
        const snapshotId = quoteId;
        const existingSnapshot = db.prepare("SELECT * FROM market_snapshots WHERE snapshot_id = ?").get(snapshotId) as JsonObject | undefined;
        if (existingSnapshot) {
          if (String(existingSnapshot.prediction_id) !== predictionId || String(existingSnapshot.payload_json) !== JSON.stringify(payload)) {
            writeError(response, 409, "quote_id already exists with different content");
            return;
          }
        } else {
          db.prepare("INSERT INTO market_snapshots (snapshot_id,prediction_id,observed_at,provider,payload_json) VALUES (?,?,?,?,?)").run(snapshotId, predictionId, observedAt, provider, JSON.stringify(payload));
        }
        let paperTradeInserted = false;
        if (paperTrade !== null) {
          const trade = paperTrade as JsonObject;
          const paperTradeId = String(trade.paper_trade_id ?? `${predictionId}:${quoteId}`);
          const stake = finiteNumber(trade.stake ?? decision.max_paper_stake, "paper_trade.stake");
          const pnl = trade.pnl == null ? null : finiteNumber(trade.pnl, "paper_trade.pnl");
          const fees = finiteNumber(trade.fees ?? 0, "paper_trade.fees");
          const slippage = finiteNumber(trade.slippage ?? 0, "paper_trade.slippage");
          const latency = finiteNumber(trade.latency ?? 0, "paper_trade.latency");
          if (stake < 0 || fees < 0 || slippage < 0 || latency < 0) throw new Error("paper trade costs/stake must be non-negative");
          if (String(decision.action) !== "BET" && stake > 0) throw new Error("paper trade stake requires a BET decision");
          const existingTrade = db.prepare("SELECT * FROM paper_trades WHERE paper_trade_id = ?").get(paperTradeId) as JsonObject | undefined;
          const tradePayload = {
            paper_trade_id: paperTradeId,
            prediction_id: predictionId,
            action: String(decision.action),
            stake,
            pnl,
            side: String(decision.side),
            quote_id: quoteId,
            executable_price: Number(decision.executable_price),
            expected_value: Number(decision.expected_value),
            edge: decision.edge == null ? null : Number(decision.edge),
            break_even_probability: Number(decision.break_even_probability),
            fees,
            slippage,
            latency,
            depth: Number(decision.depth),
            spread: decision.spread == null ? null : Number(decision.spread),
            reason: String(decision.reason ?? ""),
            created_at: nowIso(),
          };
          if (existingTrade) {
            const comparable = ["prediction_id", "action", "stake", "pnl", "side", "quote_id", "executable_price", "expected_value", "edge", "break_even_probability", "fees", "slippage", "latency", "depth", "spread", "reason"].every((key) => String(existingTrade[key] ?? "") === String(tradePayload[key] ?? ""));
            if (!comparable) { writeError(response, 409, "paper_trade_id already exists with different content"); return; }
          } else {
            db.prepare(`INSERT INTO paper_trades (paper_trade_id,prediction_id,action,stake,pnl,side,quote_id,executable_price,expected_value,edge,break_even_probability,fees,slippage,latency,depth,spread,reason,created_at)
              VALUES (@paper_trade_id,@prediction_id,@action,@stake,@pnl,@side,@quote_id,@executable_price,@expected_value,@edge,@break_even_probability,@fees,@slippage,@latency,@depth,@spread,@reason,@created_at)`).run(tradePayload);
            paperTradeInserted = true;
          }
        }
        writeJson(response, existingSnapshot ? 200 : 201, { inserted: !existingSnapshot, idempotent: true, paper_trade_inserted: paperTradeInserted, quote_id: quoteId, decision });
        return;
      }
      const resolveMatch = url.pathname.match(/^\/api\/predictions\/([^/]+)\/resolve$/);
      if (resolveMatch && request.method === "POST") {
        const predictionId = decodeURIComponent(resolveMatch[1]);
        const prediction = db.prepare("SELECT * FROM predictions WHERE prediction_id = ?").get(predictionId) as JsonObject | undefined;
        if (!prediction) throw new Error("unknown prediction_id");
        const body = await parseBody(request);
        const result = requiredText(body, "final_result").toUpperCase();
        if (!["TEAM_A", "TEAM_B", "VOID"].includes(result)) throw new Error("final_result must be TEAM_A, TEAM_B, or VOID");
        const resolvedAt = iso(body.resolved_at, "resolved_at");
        if (new Date(resolvedAt) < new Date(String(prediction.scheduled_start))) throw new Error("resolution must occur after scheduled_start");
        const existing = db.prepare("SELECT * FROM prediction_events WHERE prediction_id = ? AND event_type = 'RESOLUTION'").get(predictionId) as JsonObject | undefined;
        const paperPnl = body.paper_pnl == null ? null : Number(body.paper_pnl);
        const paperStake = body.paper_stake == null ? null : Number(body.paper_stake);
        if (paperPnl != null && !Number.isFinite(paperPnl)) throw new Error("paper_pnl must be finite");
        if (paperStake != null && (!Number.isFinite(paperStake) || paperStake < 0)) throw new Error("paper_stake must be finite and non-negative");
        const resolution = { final_result: result, resolved_at: resolvedAt, paper_pnl: paperPnl, paper_stake: paperStake };
        if (existing) {
          if (String(existing.payload_json) === JSON.stringify(resolution)) { writeJson(response, 200, { inserted: false, idempotent: true }); return; }
          writeError(response, 409, "prediction is already resolved with different content");
          return;
        }
        db.prepare("INSERT INTO prediction_events (prediction_id,event_type,payload_json,created_at) VALUES (?,?,?,?)").run(predictionId, "RESOLUTION", JSON.stringify(resolution), nowIso());
        writeJson(response, 201, { inserted: true, idempotent: true, resolution });
        return;
      }
      const replayMatch = url.pathname.match(/^\/api\/replay\/([^/]+)$/);
      if (url.pathname === "/api/replay" && request.method === "GET") {
        const date = url.searchParams.get("date");
        const title = url.searchParams.get("title")?.toLowerCase();
        const tournament = url.searchParams.get("tournament")?.toLowerCase();
        const matchId = url.searchParams.get("match_id");
        if (date !== null && !/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error("date must use YYYY-MM-DD");
        const rows = db.prepare(`SELECT p.*, m.title, m.tournament, m.team_a_name, m.team_b_name, m.scheduled_start, m.match_format, m.map_context, m.lineup_status, m.mapping_confirmed, m.captured_at,
          (SELECT s.payload_json FROM market_snapshots s WHERE s.prediction_id = p.prediction_id ORDER BY s.observed_at DESC LIMIT 1) AS latest_market_json
          FROM predictions p JOIN matches m ON m.match_id = p.match_id ORDER BY p.prediction_timestamp DESC`).all() as JsonObject[];
        const filtered = rows.filter((row) => {
          const day = String(row.scheduled_start).slice(0, 10);
          return (!date || day === date) && (!title || String(row.title).toLowerCase() === title)
            && (!tournament || String(row.tournament).toLowerCase() === tournament)
            && (!matchId || String(row.match_id) === matchId);
        });
        writeJson(response, 200, { filters: { date, title, tournament, match_id: matchId }, replays: filtered.map((row) => publicPrediction(row)) });
        return;
      }
      if (replayMatch && request.method === "GET") {
        const predictionId = decodeURIComponent(replayMatch[1]);
        const row = db.prepare(`SELECT p.*, m.title, m.tournament, m.team_a_id, m.team_a_name, m.team_b_id, m.team_b_name, m.match_format, m.map_context, m.lineup_status, m.mapping_confirmed, m.captured_at
          FROM predictions p JOIN matches m ON m.match_id = p.match_id WHERE p.prediction_id = ?`).get(predictionId) as JsonObject | undefined;
        if (!row) { writeError(response, 404, "prediction not found"); return; }
        const quotes = db.prepare("SELECT * FROM market_snapshots WHERE prediction_id = ? ORDER BY observed_at").all(predictionId).map((item) => {
          const entry = item as JsonObject;
          try { entry.payload = JSON.parse(String(entry.payload_json)); } catch { entry.payload = entry.payload_json; }
          delete entry.payload_json;
          return entry;
        });
        const resolution = db.prepare("SELECT * FROM prediction_events WHERE prediction_id = ? AND event_type = 'RESOLUTION'").get(predictionId) as JsonObject | undefined;
        const replay = publicPrediction(row);
        replay.market_snapshots = quotes;
        replay.resolution = resolution ? JSON.parse(String(resolution.payload_json)) : null;
        replay.future_information_guard = { feature_snapshot_frozen_at: row.prediction_timestamp, scheduled_start: row.scheduled_start, post_match_fields_excluded: true };
        writeJson(response, 200, replay);
        return;
      }
      if (url.pathname === "/api/performance" && request.method === "GET") {
        const dateFrom = url.searchParams.get("date_from");
        const dateTo = url.searchParams.get("date_to");
        const titleFilter = url.searchParams.get("title")?.toLowerCase();
        const tournamentFilter = url.searchParams.get("tournament")?.toLowerCase();
        for (const value of [dateFrom, dateTo]) if (value !== null && !/^\d{4}-\d{2}-\d{2}$/.test(value)) throw new Error("date filters must use YYYY-MM-DD");
        const rawRows = db.prepare("SELECT p.*, m.title, m.tournament, m.scheduled_start, e.payload_json AS resolution_json, (SELECT s.payload_json FROM market_snapshots s WHERE s.prediction_id = p.prediction_id ORDER BY s.observed_at DESC LIMIT 1) AS market_json FROM predictions p JOIN matches m ON m.match_id = p.match_id LEFT JOIN prediction_events e ON e.prediction_id = p.prediction_id AND e.event_type = 'RESOLUTION'").all() as JsonObject[];
        const rows = rawRows.filter((row) => {
          const day = String(row.scheduled_start).slice(0, 10);
          return (!dateFrom || day >= dateFrom) && (!dateTo || day <= dateTo)
            && (!titleFilter || String(row.title).toLowerCase() === titleFilter)
            && (!tournamentFilter || String(row.tournament).toLowerCase() === tournamentFilter);
        });
        const settled = rows.filter((row) => row.resolution_json);
        const effectiveAction = (row: JsonObject): string => {
          const market = marketPayload(row);
          const decision = market.decision as JsonObject | undefined;
          return String(decision?.action || row.action);
        };
        const effectiveSide = (row: JsonObject): string => {
          const market = marketPayload(row);
          const decision = market.decision as JsonObject | undefined;
          return String(decision?.side || "YES").toUpperCase();
        };
        const isCorrect = (row: JsonObject, result: string): boolean => {
          const predictedTeamA = Number(row.p_game) >= 0.5;
          const yesWins = predictedTeamA ? result === "TEAM_A" : result === "TEAM_B";
          return effectiveSide(row) === "YES" ? yesWins : !yesWins;
        };
        const accepted = rows.filter((row) => effectiveAction(row) === "BET");
        const acceptedSettled = accepted.filter((row) => row.resolution_json);
        const paperTrades = db.prepare("SELECT * FROM paper_trades WHERE pnl IS NOT NULL").all() as JsonObject[];
        const tradesByPrediction = new Map<string, JsonObject[]>();
        for (const trade of paperTrades) {
          const key = String(trade.prediction_id);
          const bucket = tradesByPrediction.get(key) || [];
          bucket.push(trade);
          tradesByPrediction.set(key, bucket);
        }
        const tradeTotals = (predictionId: string): { pnl: number; stake: number } => {
          const trades = tradesByPrediction.get(predictionId) || [];
          return {
            pnl: trades.reduce((sum, trade) => sum + Number(trade.pnl ?? 0), 0),
            stake: trades.reduce((sum, trade) => sum + Number(trade.stake ?? 0), 0),
          };
        };
        const settledResolved = settled.filter((row) => JSON.parse(String(row.resolution_json)).final_result !== "VOID");
        const acceptedResolved = acceptedSettled.filter((row) => JSON.parse(String(row.resolution_json)).final_result !== "VOID");
        const correct = settledResolved.filter((row) => {
          const result = JSON.parse(String(row.resolution_json)).final_result;
          return isCorrect(row, result);
        }).length;
        const acceptedCorrect = acceptedResolved.filter((row) => {
          const result = JSON.parse(String(row.resolution_json)).final_result;
          return isCorrect(row, result);
        }).length;
        const pnl = acceptedSettled.reduce((sum, row) => {
          const resolution = JSON.parse(String(row.resolution_json));
          const trade = tradeTotals(String(row.prediction_id));
          return sum + Number(resolution.paper_pnl == null ? trade.pnl : resolution.paper_pnl);
        }, 0);
        const acceptedIds = new Set(accepted.map((row) => String(row.prediction_id)));
        const acceptedTradeRows = paperTrades.filter((trade) => acceptedIds.has(String(trade.prediction_id)));
        const turnover = acceptedTradeRows.reduce((sum, trade) => sum + Number(trade.stake ?? 0) + Number(trade.fees ?? 0) + Number(trade.slippage ?? 0) + Number(trade.latency ?? 0), 0);
        const paperStake = acceptedSettled.reduce((sum, row) => {
          const resolution = JSON.parse(String(row.resolution_json));
          return sum + Number(resolution.paper_stake == null ? tradeTotals(String(row.prediction_id)).stake : resolution.paper_stake);
        }, 0);
        const orderedPnl = [...acceptedSettled].sort((left, right) => new Date(String(JSON.parse(String(left.resolution_json)).resolved_at || left.scheduled_start)).getTime() - new Date(String(JSON.parse(String(right.resolution_json)).resolved_at || right.scheduled_start)).getTime());
        let running = 0;
        let peak = 0;
        let maxDrawdown = 0;
        for (const row of orderedPnl) {
          const resolution = JSON.parse(String(row.resolution_json));
          running += Number(resolution.paper_pnl == null ? tradeTotals(String(row.prediction_id)).pnl : resolution.paper_pnl);
          peak = Math.max(peak, running);
          maxDrawdown = Math.max(maxDrawdown, peak - running);
        }
        const accuracyGroups = new Map<string, { numerator: number; denominator: number }>();
        const roiGroups = new Map<string, { numerator: number; denominator: number }>();
        for (const row of acceptedSettled) {
          const resolution = JSON.parse(String(row.resolution_json));
          if (resolution.final_result === "VOID") continue;
          const group = String(row.tournament || "unknown");
          const accuracyGroup = accuracyGroups.get(group) || { numerator: 0, denominator: 0 };
          accuracyGroup.numerator += Number(isCorrect(row, resolution.final_result));
          accuracyGroup.denominator += 1;
          accuracyGroups.set(group, accuracyGroup);
          const trade = tradeTotals(String(row.prediction_id));
          const roiPnl = resolution.paper_pnl == null ? trade.pnl : Number(resolution.paper_pnl);
          const roiStake = resolution.paper_stake == null ? trade.stake : Number(resolution.paper_stake);
          if (roiStake > 0 && Number.isFinite(roiPnl)) {
            const roiGroup = roiGroups.get(group) || { numerator: 0, denominator: 0 };
            roiGroup.numerator += roiPnl;
            roiGroup.denominator += roiStake;
            roiGroups.set(group, roiGroup);
          }
        }
        const breakdowns: Record<string, JsonObject[]> = {};
        for (const dimension of ["title", "tournament", "model_version"] as const) {
          const grouped = new Map<string, JsonObject>();
          for (const row of acceptedResolved) {
            const result = JSON.parse(String(row.resolution_json)).final_result;
            const key = String(row[dimension] || "unknown");
            const item = grouped.get(key) || { dimension, key, decisions: 0, correct: 0, accuracy: null, coverage: 0 };
            item.decisions = Number(item.decisions) + 1;
            item.correct = Number(item.correct) + Number(isCorrect(row, result));
            item.accuracy = Number(item.correct) / Number(item.decisions);
            grouped.set(key, item);
          }
          breakdowns[dimension] = [...grouped.values()];
        }
        const confidenceGroups = new Map<string, JsonObject>();
        const priceGroups = new Map<string, JsonObject>();
        for (const row of acceptedResolved) {
          const result = JSON.parse(String(row.resolution_json)).final_result;
          const correctRow = Number(isCorrect(row, result));
          for (const [dimension, key] of [["confidence_bucket", confidenceBucket(Number(row.confidence))], ["price_bucket", priceBucket(executablePrice(row))], ["date", String(row.scheduled_start).slice(0, 10)], ["team", String(Number(row.p_game) >= 0.5 ? row.team_a_name : row.team_b_name)]] as const) {
            const map = dimension === "confidence_bucket" ? confidenceGroups : priceGroups;
            const target = dimension === "confidence_bucket" || dimension === "price_bucket" ? map : (breakdowns[dimension] || (breakdowns[dimension] = []));
            if (Array.isArray(target)) {
              let item = target.find((entry) => entry.key === key);
              if (!item) { item = { dimension, key, decisions: 0, correct: 0, accuracy: null, coverage: 0 }; target.push(item); }
              item.decisions = Number(item.decisions) + 1;
              item.correct = Number(item.correct) + correctRow;
              item.accuracy = Number(item.correct) / Number(item.decisions);
              continue;
            }
            const item = target.get(key) || { dimension, key, decisions: 0, correct: 0, accuracy: null, coverage: 0 };
            item.decisions = Number(item.decisions) + 1;
            item.correct = Number(item.correct) + correctRow;
            item.accuracy = Number(item.correct) / Number(item.decisions);
            map.set(key, item);
          }
        }
        breakdowns.confidence_bucket = [...confidenceGroups.values()];
        breakdowns.price_bucket = [...priceGroups.values()];
        const profitByPrediction = new Map<string, number>();
        for (const row of acceptedSettled) {
          const resolution = JSON.parse(String(row.resolution_json)) as JsonObject;
          const trade = tradeTotals(String(row.prediction_id));
          profitByPrediction.set(String(row.prediction_id), Number(resolution.paper_pnl == null ? trade.pnl : resolution.paper_pnl));
        }
        const concentration = Object.fromEntries(["title", "tournament", "model_version", "team"].map((dimension) => [dimension, positiveProfitConcentration(acceptedSettled, dimension, profitByPrediction)]));
        const maxProfitConcentration = Math.max(...Object.values(concentration).map((value) => Number(value)), 0);
        writeJson(response, 200, {
          decisions: rows.length,
          settled: settledResolved.length,
          accuracy: settledResolved.length ? correct / settledResolved.length : null,
          coverage: rows.length ? settledResolved.length / rows.length : 0,
          accepted_decisions: accepted.length,
          accepted_settled: acceptedResolved.length,
          accepted_accuracy: acceptedResolved.length ? acceptedCorrect / acceptedResolved.length : null,
          accepted_coverage: rows.length ? accepted.length / rows.length : 0,
          accepted_accuracy_ci: bootstrapGroupedRatio([...accuracyGroups.values()]),
          roi_ci: bootstrapGroupedRatio([...roiGroups.values()]),
          ece: calibrationEce(settledResolved),
          accepted_ece: calibrationEce(acceptedResolved),
          calibration_curve: calibrationCurve(settledResolved),
          accepted_calibration_curve: calibrationCurve(acceptedResolved),
          brier: brierScore(settledResolved),
          market_brier: marketBrierScore(settledResolved),
          log_loss: logLoss(settledResolved),
          paper_pnl: pnl,
          paper_stake: paperStake,
          paper_roi: paperStake > 0 ? pnl / paperStake : null,
          turnover,
          fill_rate: accepted.length ? new Set(acceptedTradeRows.map((trade) => String(trade.prediction_id))).size / accepted.length : 0,
          max_drawdown: maxDrawdown,
          profit_concentration: concentration,
          max_profit_concentration: maxProfitConcentration,
          breakdowns,
          release_gate: "UNPROVEN",
        });
        return;
      }
      if (request.method === "GET") {
        const file = url.pathname === "/" ? "index.html" : url.pathname.replace(/^\//, "");
        const safe = resolve(publicRoot, file);
        if (!safe.startsWith(publicRoot) || !existsSync(safe)) { writeError(response, 404, "not found"); return; }
        const content = await readFile(safe);
        const types: Record<string, string> = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json" };
        response.writeHead(200, { "content-type": types[extname(safe)] || "application/octet-stream", "cache-control": "no-cache" });
        response.end(content);
        return;
      }
      writeError(response, 404, "not found");
    } catch (error) {
      writeError(response, 400, error instanceof Error ? error.message : "request failed");
    }
  };
}

if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  const port = Number(process.env.PORT || 8787);
  const db = createDatabase();
  createServer(createApp(db)).listen(port, "127.0.0.1", () => {
    console.log(`Esports monitor listening on http://127.0.0.1:${port}`);
  });
}
