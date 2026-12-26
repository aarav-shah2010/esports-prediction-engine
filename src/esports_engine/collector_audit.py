"""Append-only audit boundary for read-only collection jobs.

The wrapper records raw pages on success and a sanitized rejection on failure.
It deliberately stores neither authorization headers nor exception messages,
which may contain provider URLs, tokens, or response fragments.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from time import monotonic
from typing import Callable, Iterable

from .schemas import ApiPage
from .source_health import SourceHealthEvent, SourceHealthMonitor


class CollectorRunRejected(RuntimeError):
    """Raised when an idempotent retry references a previously failed run."""


@dataclass(frozen=True)
class CollectorRejection:
    run_id: str
    source_id: str
    operation: str
    captured_at: datetime
    error_code: str

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.run_id, self.source_id, self.operation, self.error_code)):
            raise ValueError("collector rejection fields cannot be empty")
        if self.captured_at.tzinfo is None:
            raise ValueError("captured_at must be timezone-aware")


@dataclass(frozen=True)
class CollectorRunResult:
    run_id: str
    source_id: str
    operation: str
    pages: tuple[ApiPage, ...]
    raw_records: int


class CollectorAuditStore:
    """Persist audited collector outcomes without swallowing failures."""

    def __init__(self, root: str | Path, health_monitor: SourceHealthMonitor | None = None) -> None:
        self.root = Path(root)
        self.health_monitor = health_monitor or SourceHealthMonitor()

    @staticmethod
    def _safe_segment(value: str, name: str) -> str:
        text = str(value).strip()
        if not text or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in text):
            raise ValueError(f"{name} must be a path-safe identifier")
        return text

    def _append(self, path: Path, payload: dict[str, object]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")

    @staticmethod
    def _records(path: Path) -> tuple[dict[str, object], ...]:
        if not path.exists():
            return ()
        return tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())

    def capture(
        self,
        *,
        run_id: str,
        source_id: str,
        operation: str,
        collect: Callable[[], Iterable[ApiPage]],
    ) -> CollectorRunResult:
        run_id = self._safe_segment(run_id, "run_id")
        source_id = self._safe_segment(source_id, "source_id")
        operation = self._safe_segment(operation, "operation")
        raw_path = self.root / "raw" / source_id / f"{operation}.jsonl"
        existing = tuple(row for row in self._records(raw_path) if row.get("run_id") == run_id)
        if existing:
            pages = tuple(ApiPage(
                row["payload"],
                str(row["captured_at"]),
                None if row.get("next_cursor") is None else str(row["next_cursor"]),
                str(row.get("request_url") or ""),
            ) for row in existing)
            return CollectorRunResult(run_id, source_id, operation, pages, len(pages))
        rejected_path = self.root / "rejections" / f"{source_id}.jsonl"
        if any(row.get("run_id") == run_id and row.get("operation") == operation for row in self._records(rejected_path)):
            raise CollectorRunRejected(f"collector run {run_id} previously failed")
        started = monotonic()
        try:
            pages = tuple(collect())
            if any(not isinstance(page, ApiPage) for page in pages):
                raise TypeError("collector returned a non-ApiPage value")
            raw_records = 0
            for page in pages:
                self._append(raw_path, {
                    "run_id": run_id,
                    "source_id": source_id,
                    "operation": operation,
                    "captured_at": page.captured_at.astimezone(timezone.utc).isoformat(),
                    "request_url": page.request_url,
                    "next_cursor": page.next_cursor,
                    "payload": dict(page.payload),
                })
                raw_records += 1
            event = SourceHealthEvent(source_id, datetime.now(timezone.utc), True, (monotonic() - started) * 1000, row_count=raw_records)
            self.health_monitor.record(event)
            return CollectorRunResult(run_id, source_id, operation, pages, raw_records)
        except Exception as exc:
            captured_at = datetime.now(timezone.utc)
            error_code = type(exc).__name__
            rejection = CollectorRejection(run_id, source_id, operation, captured_at, error_code)
            payload = asdict(rejection)
            payload["captured_at"] = captured_at.isoformat()
            self._append(self.root / "rejections" / f"{source_id}.jsonl", payload)
            self.health_monitor.record(SourceHealthEvent(source_id, captured_at, False, (monotonic() - started) * 1000, error_code=error_code))
            raise


__all__ = ["CollectorAuditStore", "CollectorRejection", "CollectorRunRejected", "CollectorRunResult"]
