"""Paper-only orchestration from frozen predictions to an append-only ledger."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

from .decision import Decision, DecisionEngine, MarketQuote, TransactionCosts
from .ledger import PaperLedger
from .prospective import ProspectiveRunStore


@dataclass(frozen=True)
class PaperCandidate:
    record_id: str
    event_id: str
    captured_at: str
    model_version: str
    p_game: float
    p_low: float
    p_high: float
    quote: MarketQuote
    source_url: str = ""
    prediction_timestamp: Optional[str] = None
    scheduled_start: Optional[str] = None
    side: str = "YES"
    title: str = "unknown"
    tournament: str = "unknown"


@dataclass(frozen=True)
class PaperScanResult:
    decisions: tuple[Decision, ...]
    persisted: int


class PaperScanner:
    """Evaluate and persist paper decisions; never submits orders."""

    def __init__(self, engine: DecisionEngine, ledger: PaperLedger, *, costs: TransactionCosts = TransactionCosts(), prospective_store: ProspectiveRunStore | None = None, prospective_run_id: str | None = None) -> None:
        self.engine = engine
        self.ledger = ledger
        self.costs = costs
        if (prospective_store is None) != (prospective_run_id is None):
            raise ValueError("prospective_store and prospective_run_id must be supplied together")
        self.prospective_store = prospective_store
        self.prospective_run_id = prospective_run_id

    def scan(self, candidates: Iterable[PaperCandidate]) -> PaperScanResult:
        decisions: list[Decision] = []
        persisted = 0
        for candidate in candidates:
            self._validate_quote_window(candidate)
            prospective_prediction = prospective_scheduled = None
            if self.prospective_store is not None:
                if candidate.prediction_timestamp is None or candidate.scheduled_start is None:
                    raise ValueError("prospective paper scans require prediction_timestamp and scheduled_start")
                prospective_prediction = self._parse_timestamp(candidate.prediction_timestamp, "prediction_timestamp")
                prospective_scheduled = self._parse_timestamp(candidate.scheduled_start, "scheduled_start")
            decision = self.engine.evaluate_side(
                p_game=candidate.p_game,
                p_low=candidate.p_low,
                p_high=candidate.p_high,
                quote=candidate.quote,
                side=candidate.side,
                costs=self.costs,
            )
            decisions.append(decision)
            if self.prospective_store is not None:
                self.prospective_store.append_decision(
                    self.prospective_run_id or "",
                    decision_id=candidate.record_id,
                    prediction_timestamp=prospective_prediction,
                    scheduled_start=prospective_scheduled,
                    action=decision.action,
                    title=candidate.title,
                    tournament=candidate.tournament,
                )
            persisted += int(self.ledger.append_decision(
                record_id=candidate.record_id,
                event_id=candidate.event_id,
                captured_at=candidate.captured_at,
                model_version=candidate.model_version,
                decision=decision,
                source_url=candidate.source_url,
            ))
        return PaperScanResult(tuple(decisions), persisted)

    @staticmethod
    def _parse_timestamp(value: str, name: str) -> datetime:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise ValueError(f"{name} must be timezone-aware")
        return parsed.astimezone(timezone.utc)

    @classmethod
    def _validate_quote_window(cls, candidate: PaperCandidate) -> None:
        if candidate.prediction_timestamp is None and candidate.scheduled_start is None:
            return
        try:
            quote_time = datetime.fromtimestamp(float(candidate.quote.timestamp), tz=timezone.utc)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("quote timestamp must be a finite Unix timestamp") from exc
        if candidate.prediction_timestamp is not None and quote_time <= cls._parse_timestamp(candidate.prediction_timestamp, "prediction_timestamp"):
            raise ValueError("market quote must be observed after prediction freeze")
        if candidate.scheduled_start is not None and quote_time >= cls._parse_timestamp(candidate.scheduled_start, "scheduled_start"):
            raise ValueError("market quote must be captured before scheduled_start")
