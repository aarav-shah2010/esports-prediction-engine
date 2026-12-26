import type { ScheduledJob } from "./jobs.ts";

export interface MonitorJobHandlers {
  refreshUpcomingMatches: () => Promise<void> | void;
  refreshPrematchData: () => Promise<void> | void;
  captureMarketSnapshots: () => Promise<void> | void;
  freezePrematchPredictions: () => Promise<void> | void;
  resolveOfficialResults: () => Promise<void> | void;
  recomputeMetrics: () => Promise<void> | void;
}

/**
 * Build observable, idempotent job definitions. Providers are injected so a
 * deployment cannot silently scrape or trade without an explicit connector.
 */
export function createMonitorJobs(handlers: MonitorJobHandlers): ScheduledJob[] {
  return [
    { name: "refresh-upcoming-matches", intervalMs: 15 * 60_000, run: handlers.refreshUpcomingMatches },
    { name: "refresh-prematch-data", intervalMs: 10 * 60_000, run: handlers.refreshPrematchData },
    { name: "capture-market-snapshots", intervalMs: 5 * 60_000, run: handlers.captureMarketSnapshots },
    { name: "freeze-prematch-predictions", intervalMs: 60_000, run: handlers.freezePrematchPredictions },
    { name: "resolve-official-results", intervalMs: 10 * 60_000, run: handlers.resolveOfficialResults },
    { name: "recompute-metrics", intervalMs: 30 * 60_000, run: handlers.recomputeMetrics },
  ];
}
