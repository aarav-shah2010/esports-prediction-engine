import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createDatabase } from "../src/server.ts";
import { IdempotentJobRunner } from "../src/jobs.ts";

test("idempotent job runner executes a dedupe key once", async () => {
  const directory = await mkdtemp(join(tmpdir(), "esports-jobs-"));
  const db = createDatabase(join(directory, "jobs.sqlite"));
  try {
    const runner = new IdempotentJobRunner(db);
    let calls = 0;
    const first = await runner.run("refresh-slate", "2026-08-03", () => { calls += 1; });
    const second = await runner.run("refresh-slate", "2026-08-03", () => { calls += 1; });
    assert.equal(first.status, "SUCCEEDED"); assert.equal(second.skipped, true); assert.equal(calls, 1);
  } finally { db.close(); await rm(directory, { recursive: true, force: true }); }
});

test("concurrent duplicate skips while the first run is active", async () => {
  const directory = await mkdtemp(join(tmpdir(), "esports-jobs-"));
  const db = createDatabase(join(directory, "jobs.sqlite"));
  try {
    const runner = new IdempotentJobRunner(db);
    let release!: () => void;
    const blocked = new Promise<void>((resolve) => { release = resolve; });
    let calls = 0;
    const first = runner.run("capture-books", "bucket-1", async () => { calls += 1; await blocked; });
    await new Promise((resolve) => setImmediate(resolve));
    const duplicate = await runner.run("capture-books", "bucket-1", () => { calls += 1; });
    assert.deepEqual(duplicate, { skipped: true, status: "RUNNING" });
    release();
    await first;
    assert.equal(calls, 1);
  } finally { db.close(); await rm(directory, { recursive: true, force: true }); }
});

test("failed jobs retry once and persist observable counts", async () => {
  const directory = await mkdtemp(join(tmpdir(), "esports-jobs-"));
  const db = createDatabase(join(directory, "jobs.sqlite"));
  try {
    const runner = new IdempotentJobRunner(db);
    await assert.rejects(runner.run("refresh-source", "day-1", () => { throw new TypeError("secret token must not be stored"); }));
    const retried = await runner.run("refresh-source", "day-1", () => ({ inputCount: 12, outputCount: 9, rejectionCount: 3, detail: "bounded refresh" }));
    assert.equal(retried.status, "SUCCEEDED");
    const row = db.prepare("SELECT * FROM job_runs WHERE job_name = ? AND dedupe_key = ?").get("refresh-source", "day-1") as Record<string, unknown>;
    assert.equal(row.retry_count, 1);
    assert.equal(row.input_count, 12);
    assert.equal(row.output_count, 9);
    assert.equal(row.rejection_count, 3);
    assert.equal(row.detail, "bounded refresh");
  } finally { db.close(); await rm(directory, { recursive: true, force: true }); }
});
