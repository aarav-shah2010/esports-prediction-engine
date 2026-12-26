"""Append-only prospective paper-run boundary.

Historical diagnostics must not be mixed with the untouched prospective
window used for release decisions. This store records the run start, every
paper decision, and an optional seal event without accepting live orders or
market-derived model features.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Any, Mapping, Optional


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class ProspectiveRunManifest:
    run_id: str
    started_at: datetime
    target_days: float = 90.0
    target_decisions: int = 500
    minimum_accepted: int = 100
    status: str = "RUNNING"

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id is required")
        if self.target_days <= 0 or self.target_decisions <= 0 or self.minimum_accepted < 0:
            raise ValueError("prospective targets are invalid")
        if self.status not in {"RUNNING", "SEALED"}:
            raise ValueError("status must be RUNNING or SEALED")
        object.__setattr__(self, "started_at", _utc(self.started_at, "started_at"))

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "target_days": self.target_days,
            "target_decisions": self.target_decisions,
            "minimum_accepted": self.minimum_accepted,
            "status": self.status,
        }


class ProspectiveRunStore:
    """JSONL event store that refuses decisions predating a run start."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _append(self, event: Mapping[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(dict(event), sort_keys=True, separators=(",", ":")) + "\n")

    def start(self, manifest: ProspectiveRunManifest) -> bool:
        existing = [event for event in self._events() if event.get("event_type") == "RUN_STARTED" and event.get("manifest", {}).get("run_id") == manifest.run_id]
        event = {"event_type": "RUN_STARTED", "manifest": manifest.as_dict()}
        if existing:
            if existing[-1] == event:
                return False
            raise ValueError(f"run_id already exists with different manifest: {manifest.run_id}")
        self._append(event)
        return True

    def manifest(self, run_id: str) -> ProspectiveRunManifest:
        starts = [event for event in self._events() if event.get("event_type") == "RUN_STARTED" and event.get("manifest", {}).get("run_id") == run_id]
        if not starts:
            raise KeyError(f"unknown prospective run: {run_id}")
        raw = dict(starts[-1]["manifest"])
        raw["started_at"] = datetime.fromisoformat(str(raw["started_at"]).replace("Z", "+00:00"))
        if any(event.get("event_type") == "RUN_SEALED" and event.get("run_id") == run_id for event in self._events()):
            raw["status"] = "SEALED"
        return ProspectiveRunManifest(**raw)

    def append_decision(
        self,
        run_id: str,
        *,
        decision_id: str,
        prediction_timestamp: datetime,
        scheduled_start: datetime,
        action: str,
        title: str,
        tournament: str,
        paper_pnl: Optional[float] = None,
        final_result: Optional[str] = None,
    ) -> bool:
        manifest = self.manifest(run_id)
        if manifest.status != "RUNNING":
            raise ValueError("prospective run is sealed")
        if not decision_id.strip() or not title.strip() or not tournament.strip():
            raise ValueError("decision_id, title, and tournament are required")
        prediction_time = _utc(prediction_timestamp, "prediction_timestamp")
        scheduled = _utc(scheduled_start, "scheduled_start")
        if prediction_time < manifest.started_at:
            raise ValueError("decision predates prospective run start")
        if prediction_time >= scheduled:
            raise ValueError("prediction must precede scheduled_start")
        action = str(action).upper()
        if action not in {"BET", "WATCH", "PASS"}:
            raise ValueError("action must be BET, WATCH, or PASS")
        if paper_pnl is not None and (not isfinite(float(paper_pnl))):
            raise ValueError("paper_pnl must be finite")
        if final_result is not None and final_result not in {"TEAM_A", "TEAM_B", "VOID"}:
            raise ValueError("final_result is invalid")
        event = {
            "event_type": "PAPER_DECISION",
            "run_id": run_id,
            "decision_id": decision_id,
            "prediction_timestamp": prediction_time.isoformat(),
            "scheduled_start": scheduled.isoformat(),
            "action": action,
            "title": title,
            "tournament": tournament,
            "paper_pnl": paper_pnl,
            "final_result": final_result,
        }
        existing = [item for item in self._events() if item.get("event_type") == "PAPER_DECISION" and item.get("run_id") == run_id and item.get("decision_id") == decision_id]
        if existing:
            if existing[-1] == event:
                return False
            raise ValueError(f"decision_id already exists with different content: {decision_id}")
        self._append(event)
        return True

    def summary(self, run_id: str) -> dict[str, Any]:
        manifest = self.manifest(run_id)
        decisions = [event for event in self._events() if event.get("event_type") == "PAPER_DECISION" and event.get("run_id") == run_id]
        times = [datetime.fromisoformat(str(event["prediction_timestamp"]).replace("Z", "+00:00")) for event in decisions]
        accepted = sum(str(event.get("action")) == "BET" for event in decisions)
        latest = max(times, default=manifest.started_at)
        calendar_days = max(0.0, (latest - manifest.started_at).total_seconds() / 86400.0)
        return {
            **manifest.as_dict(),
            "decisions": len(decisions),
            "accepted_decisions": accepted,
            "coverage": accepted / len(decisions) if decisions else 0.0,
            "calendar_days": calendar_days,
            "ready_for_release_evaluation": len(decisions) >= manifest.target_decisions and accepted >= manifest.minimum_accepted and calendar_days >= manifest.target_days,
        }

    def seal(self, run_id: str) -> bool:
        summary = self.summary(run_id)
        if not summary["ready_for_release_evaluation"]:
            raise ValueError("prospective run has not met its minimum count/accepted/day targets")
        existing = [event for event in self._events() if event.get("event_type") == "RUN_SEALED" and event.get("run_id") == run_id]
        if existing:
            return False
        self._append({"event_type": "RUN_SEALED", "run_id": run_id, "sealed_at": datetime.now(timezone.utc).isoformat()})
        return True


__all__ = ["ProspectiveRunManifest", "ProspectiveRunStore"]
