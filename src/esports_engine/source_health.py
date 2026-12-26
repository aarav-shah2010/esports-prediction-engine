"""Small source-health monitor for daily read-only collection jobs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Iterable
import json


@dataclass(frozen=True)
class SourceHealthEvent:
    source_id: str
    captured_at: datetime
    success: bool
    latency_ms: float
    row_count: int = 0
    error_code: str = ""

    def __post_init__(self) -> None:
        if not self.source_id.strip() or self.captured_at.tzinfo is None:
            raise ValueError("source_id and timezone-aware captured_at are required")
        if not isfinite(float(self.latency_ms)) or self.latency_ms < 0:
            raise ValueError("latency_ms must be finite and non-negative")
        if self.row_count < 0:
            raise ValueError("row_count must be non-negative")
        if self.success and self.error_code:
            raise ValueError("successful events cannot have an error_code")


@dataclass(frozen=True)
class SourceHealthSummary:
    source_id: str
    requests: int
    successes: int
    failures: int
    success_rate: float
    average_latency_ms: float
    rows: int
    last_success_at: datetime | None
    last_failure_code: str | None

    @property
    def healthy(self) -> bool:
        return self.requests > 0 and self.failures == 0 and self.successes > 0


class SourceHealthMonitor:
    """In-memory event monitor; callers may persist events as JSONL."""

    def __init__(self) -> None:
        self._events: list[SourceHealthEvent] = []

    def record(self, event: SourceHealthEvent) -> None:
        self._events.append(event)

    def events(self) -> tuple[SourceHealthEvent, ...]:
        return tuple(self._events)

    def summaries(self) -> tuple[SourceHealthSummary, ...]:
        grouped: dict[str, list[SourceHealthEvent]] = {}
        for event in self._events:
            grouped.setdefault(event.source_id, []).append(event)
        output: list[SourceHealthSummary] = []
        for source_id, events in sorted(grouped.items()):
            successes = [event for event in events if event.success]
            failures = [event for event in events if not event.success]
            output.append(SourceHealthSummary(
                source_id=source_id,
                requests=len(events),
                successes=len(successes),
                failures=len(failures),
                success_rate=len(successes) / len(events),
                average_latency_ms=sum(event.latency_ms for event in events) / len(events),
                rows=sum(event.row_count for event in successes),
                last_success_at=max((event.captured_at for event in successes), default=None),
                last_failure_code=failures[-1].error_code if failures else None,
            ))
        return tuple(output)

    def write_jsonl(self, path: str) -> int:
        """Append immutable health events without secrets or request URLs."""
        count = 0
        with open(path, "a", encoding="utf-8") as handle:
            for event in self._events:
                payload = asdict(event)
                payload["captured_at"] = event.captured_at.astimezone(timezone.utc).isoformat()
                handle.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
                count += 1
        return count
