import type { DatabaseSync } from "node:sqlite";

export interface JobMetrics {
  inputCount?: number;
  outputCount?: number;
  rejectionCount?: number;
  detail?: string;
}

export type JobTask = () => Promise<JobMetrics | void> | JobMetrics | void;

export interface ScheduledJob {
  name: string;
  intervalMs: number;
  run: JobTask;
}

function isoNow(): string {
  return new Date().toISOString();
}

export class IdempotentJobRunner {
  private readonly db: DatabaseSync;
  private readonly staleAfterMs: number;

  constructor(db: DatabaseSync, staleAfterMs = 15 * 60_000) {
    if (!Number.isFinite(staleAfterMs) || staleAfterMs <= 0) throw new Error("staleAfterMs must be positive");
    this.db = db;
    this.staleAfterMs = staleAfterMs;
  }

  async run(name: string, dedupeKey: string, task: JobTask): Promise<{ skipped: boolean; status: string }> {
    if (!name || !dedupeKey) throw new Error("job name and dedupe key are required");
    const startedAt = isoNow();
    const inserted = this.db.prepare("INSERT OR IGNORE INTO job_runs (job_name,dedupe_key,status,started_at) VALUES (?,?,?,?)").run(name, dedupeKey, "RUNNING", startedAt);
    if (Number(inserted.changes) === 0) {
      const existing = this.db.prepare("SELECT status, started_at FROM job_runs WHERE job_name = ? AND dedupe_key = ?").get(name, dedupeKey) as { status: string; started_at: string } | undefined;
      if (!existing) throw new Error("job claim disappeared");
      if (existing.status === "SUCCEEDED") return { skipped: true, status: "SUCCEEDED" };
      const startedMs = new Date(existing.started_at).getTime();
      const stale = existing.status === "RUNNING" && (!Number.isFinite(startedMs) || Date.now() - startedMs >= this.staleAfterMs);
      if (existing.status === "RUNNING" && !stale) return { skipped: true, status: "RUNNING" };
      const claimed = this.db.prepare(`UPDATE job_runs SET status = 'RUNNING', started_at = ?, completed_at = NULL, detail = '',
        retry_count = retry_count + 1, input_count = 0, output_count = 0, rejection_count = 0
        WHERE job_name = ? AND dedupe_key = ? AND status = ? AND started_at = ?`).run(startedAt, name, dedupeKey, existing.status, existing.started_at);
      if (Number(claimed.changes) === 0) return { skipped: true, status: "RUNNING" };
    }
    try {
      const metrics = (await task()) || {};
      const inputCount = nonNegativeCount(metrics.inputCount, "inputCount");
      const outputCount = nonNegativeCount(metrics.outputCount, "outputCount");
      const rejectionCount = nonNegativeCount(metrics.rejectionCount, "rejectionCount");
      this.db.prepare(`UPDATE job_runs SET status = 'SUCCEEDED', completed_at = ?, detail = ?, input_count = ?, output_count = ?, rejection_count = ?
        WHERE job_name = ? AND dedupe_key = ?`).run(isoNow(), String(metrics.detail ?? "").slice(0, 1000), inputCount, outputCount, rejectionCount, name, dedupeKey);
      return { skipped: false, status: "SUCCEEDED" };
    } catch (error) {
      const detail = error instanceof Error ? error.name : "JobError";
      this.db.prepare("UPDATE job_runs SET status = 'FAILED', completed_at = ?, detail = ? WHERE job_name = ? AND dedupe_key = ?").run(isoNow(), detail, name, dedupeKey);
      throw error;
    }
  }
}

function nonNegativeCount(value: number | undefined, name: string): number {
  if (value == null) return 0;
  if (!Number.isInteger(value) || value < 0) throw new Error(`${name} must be a non-negative integer`);
  return value;
}

export function startScheduledJobs(db: DatabaseSync, jobs: readonly ScheduledJob[]): () => void {
  const runner = new IdempotentJobRunner(db);
  const timers = jobs.map((job) => {
    if (!job.name || job.intervalMs <= 0) throw new Error("scheduled jobs need a name and positive interval");
    const tick = () => {
      const bucket = Math.floor(Date.now() / job.intervalMs);
      void runner.run(job.name, String(bucket), job.run).catch(() => undefined);
    };
    tick();
    return setInterval(tick, job.intervalMs);
  });
  return () => timers.forEach((timer) => clearInterval(timer));
}
