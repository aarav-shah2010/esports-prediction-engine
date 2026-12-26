"""Append-only pre-match prediction log and replay helpers.

The log is deliberately separate from the paper ledger.  A prediction is
frozen once, before scheduled start, and later outcome/market events are
appended as new JSONL records.  Nothing in the log can change a historical
feature snapshot in place.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional


_FORBIDDEN_FEATURE_TOKENS = (
    "price",
    "odds",
    "quote",
    "bid",
    "ask",
    "spread",
    "market",
    "book",
    "closing",
    "implied",
    "volume",
    "liquidity",
    "trade_count",
    "trade-count",
    "settlement",
    "closing_line",
    "market_probability",
    "market_id",
)


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return None if value is None else _utc(value, "datetime").isoformat()


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def _assert_game_only_snapshot(value: Any, path: str = "features") -> None:
    """Reject market-derived keys recursively, failing closed before freeze."""

    if isinstance(value, Mapping):
        for key, item in value.items():
            lowered = str(key).strip().lower()
            if any(token in lowered for token in _FORBIDDEN_FEATURE_TOKENS):
                raise ValueError(f"market-derived feature is forbidden: {path}.{key}")
            _assert_game_only_snapshot(item, f"{path}.{key}")
    elif isinstance(value, (tuple, list)):
        for index, item in enumerate(value):
            _assert_game_only_snapshot(item, f"{path}[{index}]")


@dataclass(frozen=True)
class PredictionRecord:
    """One immutable pre-match game probability and its audit metadata."""

    prediction_id: str
    match_id: str
    title: str
    tournament: str
    team_a_id: str
    team_a_name: str
    team_b_id: str
    team_b_name: str
    scheduled_start: datetime
    prediction_timestamp: datetime
    lineup_status: str
    feature_snapshot: Mapping[str, Any]
    p_game: float
    p_low: float
    p_high: float
    confidence: float
    model_version: str
    influential_factors: tuple[str, ...] = ()
    status: str = "FROZEN"
    contract_ids: tuple[str, ...] = ()
    feature_timestamps: tuple[datetime, ...] = ()
    source_ids: tuple[str, ...] = ()
    market_quote: Optional[Mapping[str, Any]] = None
    action: str = "WATCH"
    expected_value: Optional[float] = None
    max_paper_stake: float = 0.0
    rejection_reason: str = ""
    final_result: Optional[str] = None
    resolved_at: Optional[datetime] = None
    correct: Optional[bool] = None
    paper_pnl: Optional[float] = None

    def __post_init__(self) -> None:
        required = (
            "prediction_id",
            "match_id",
            "title",
            "team_a_id",
            "team_a_name",
            "team_b_id",
            "team_b_name",
            "model_version",
        )
        if any(not str(getattr(self, name)).strip() for name in required):
            raise ValueError("prediction identity and model_version are required")
        scheduled = _utc(self.scheduled_start, "scheduled_start")
        created = _utc(self.prediction_timestamp, "prediction_timestamp")
        if created >= scheduled:
            raise ValueError("prediction must be frozen strictly before scheduled_start")
        if self.team_a_id == self.team_b_id:
            raise ValueError("team identities must be distinct")
        if self.lineup_status not in {"CONFIRMED", "UNCERTAIN", "UNCONFIRMED"}:
            raise ValueError("invalid lineup_status")
        if self.status not in {"PROVISIONAL", "FROZEN", "REJECTED", "RESOLVED"}:
            raise ValueError("invalid prediction status")
        if self.action not in {"BET", "WATCH", "PASS"}:
            raise ValueError("action must be BET, WATCH, or PASS")
        probabilities = (self.p_game, self.p_low, self.p_high, self.confidence)
        if any(not math.isfinite(float(value)) or not 0 <= float(value) <= 1 for value in probabilities):
            raise ValueError("probabilities and confidence must lie in [0, 1]")
        if self.p_low > self.p_game or self.p_game > self.p_high:
            raise ValueError("probability interval is invalid")
        if not math.isfinite(float(self.max_paper_stake)) or self.max_paper_stake < 0:
            raise ValueError("max_paper_stake must be finite and non-negative")
        if self.expected_value is not None and not math.isfinite(float(self.expected_value)):
            raise ValueError("expected_value must be finite")
        if self.paper_pnl is not None and not math.isfinite(float(self.paper_pnl)):
            raise ValueError("paper_pnl must be finite")
        if self.final_result is not None and self.final_result not in {"TEAM_A", "TEAM_B", "VOID"}:
            raise ValueError("final_result must be TEAM_A, TEAM_B, or VOID")
        if self.resolved_at is not None and _utc(self.resolved_at, "resolved_at") < scheduled:
            raise ValueError("resolved_at cannot precede scheduled_start")
        feature_times: list[datetime] = []
        for value in self.feature_timestamps:
            normalized = _utc(value, "feature_timestamp")
            if normalized > created:
                raise ValueError("feature timestamp cannot follow prediction_timestamp")
            feature_times.append(normalized)
        _assert_game_only_snapshot(self.feature_snapshot)
        object.__setattr__(self, "scheduled_start", scheduled)
        object.__setattr__(self, "prediction_timestamp", created)
        object.__setattr__(self, "resolved_at", None if self.resolved_at is None else _utc(self.resolved_at, "resolved_at"))
        object.__setattr__(self, "feature_snapshot", MappingProxyType(dict(self.feature_snapshot)))
        object.__setattr__(self, "influential_factors", tuple(str(item) for item in self.influential_factors))
        object.__setattr__(self, "contract_ids", tuple(str(item) for item in self.contract_ids))
        object.__setattr__(self, "feature_timestamps", tuple(sorted(set(feature_times))))
        object.__setattr__(self, "source_ids", tuple(dict.fromkeys(str(item) for item in self.source_ids if str(item).strip())))

    @property
    def predicted_side(self) -> Optional[str]:
        if self.action == "PASS":
            return None
        return "TEAM_A" if self.p_game >= 0.5 else "TEAM_B"

    def as_dict(self) -> dict[str, Any]:
        # Avoid dataclasses.asdict's deepcopy: feature_snapshot is intentionally
        # a mapping proxy so callers cannot mutate a frozen record.
        payload = {name: getattr(self, name) for name in self.__dataclass_fields__}
        payload["scheduled_start"] = _iso(self.scheduled_start)
        payload["prediction_timestamp"] = _iso(self.prediction_timestamp)
        payload["resolved_at"] = _iso(self.resolved_at)
        return _json_value(payload)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PredictionRecord":
        values = dict(payload)
        for name in ("scheduled_start", "prediction_timestamp", "resolved_at"):
            if values.get(name) is not None and not isinstance(values[name], datetime):
                values[name] = datetime.fromisoformat(str(values[name]).replace("Z", "+00:00"))
        values["influential_factors"] = tuple(values.get("influential_factors") or ())
        values["contract_ids"] = tuple(values.get("contract_ids") or ())
        values["feature_timestamps"] = tuple(
            value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            for value in (values.get("feature_timestamps") or ())
        )
        values["source_ids"] = tuple(values.get("source_ids") or ())
        return cls(**values)


class PredictionLogStore:
    """Append-only JSONL persistence for frozen predictions and replay."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
        return events

    def events(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self._events())

    def _append_event(self, payload: Mapping[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_json_value(payload), sort_keys=True, separators=(",", ":")) + "\n")

    def append_prediction(self, record: PredictionRecord) -> bool:
        existing = self.get(record.prediction_id)
        if existing is not None:
            if existing.as_dict() == record.as_dict():
                return False
            raise ValueError(f"prediction_id already exists with different content: {record.prediction_id}")
        self._append_event({"event_type": "PREDICTION_FROZEN", "record": record.as_dict()})
        return True

    def append_market_quote(self, prediction_id: str, quote: Mapping[str, Any]) -> bool:
        frozen = self.get(prediction_id)
        if frozen is None:
            raise KeyError(f"unknown prediction_id: {prediction_id}")
        # Market data belongs in the post-freeze quote event, never in the
        # feature snapshot.  The quote schema is intentionally provider-neutral.
        observed_value = quote.get("observed_at")
        if observed_value is None:
            raise ValueError("quote.observed_at is required")
        try:
            observed_at = observed_value if isinstance(observed_value, datetime) else datetime.fromisoformat(str(observed_value).replace("Z", "+00:00"))
            observed_at = _utc(observed_at, "quote.observed_at")
        except (TypeError, ValueError) as exc:
            raise ValueError("quote.observed_at must be timezone-aware") from exc
        if observed_at <= frozen.prediction_timestamp or observed_at >= frozen.scheduled_start:
            raise ValueError("quote must be observed after freeze and before scheduled_start")
        quote_id = str(quote.get("quote_id") or f"{prediction_id}:{observed_at.isoformat()}")
        event = {"event_type": "MARKET_QUOTE", "prediction_id": prediction_id, "quote_id": quote_id, "quote": _json_value(quote)}
        existing = [item for item in self._events() if item.get("event_type") == "MARKET_QUOTE" and item.get("prediction_id") == prediction_id and item.get("quote_id") == quote_id]
        if existing:
            if existing[-1] == event:
                return False
            raise ValueError(f"quote_id already exists with different content: {quote_id}")
        self._append_event(event)
        return True

    def append_market_decision(
        self,
        prediction_id: str,
        *,
        quote_id: str,
        quote: Mapping[str, Any],
        decision: Mapping[str, Any],
        paper_trade: Optional[Mapping[str, Any]] = None,
    ) -> bool:
        """Append the post-freeze executable quote and its paper decision.

        ``p_game`` is never recomputed here. The caller must supply the
        already-frozen prediction ID; this boundary only records the market
        comparison result and optional simulated fill.
        """

        if self.get(prediction_id) is None:
            raise KeyError(f"unknown prediction_id: {prediction_id}")
        frozen = self.get(prediction_id)
        observed_value = quote.get("observed_at")
        if observed_value is None:
            raise ValueError("quote.observed_at is required")
        try:
            observed_at = observed_value if isinstance(observed_value, datetime) else datetime.fromisoformat(str(observed_value).replace("Z", "+00:00"))
            observed_at = _utc(observed_at, "quote.observed_at")
        except (TypeError, ValueError) as exc:
            raise ValueError("quote.observed_at must be timezone-aware") from exc
        if observed_at <= frozen.prediction_timestamp or observed_at >= frozen.scheduled_start:
            raise ValueError("quote must be observed after freeze and before scheduled_start")
        if not str(quote_id).strip():
            raise ValueError("quote_id is required")
        action = str(decision.get("action", "")).upper()
        if action not in {"BET", "WATCH", "PASS"}:
            raise ValueError("decision action must be BET, WATCH, or PASS")
        side = str(decision.get("side", "YES")).upper()
        if side not in {"YES", "NO"}:
            raise ValueError("decision side must be YES or NO")
        for key in ("executable_price", "expected_value", "break_even_probability", "max_paper_stake", "depth"):
            if key not in decision:
                raise ValueError(f"decision field is required: {key}")
        numeric = {
            key: float(decision[key])
            for key in ("executable_price", "expected_value", "break_even_probability", "max_paper_stake", "depth")
        }
        if any(not math.isfinite(value) for value in numeric.values()):
            raise ValueError("decision numeric fields must be finite")
        if not 0 <= numeric["executable_price"] <= 1 or not 0 <= numeric["break_even_probability"] <= 1:
            raise ValueError("decision price/break-even fields are invalid")
        if numeric["max_paper_stake"] < 0 or numeric["depth"] < 0:
            raise ValueError("decision stake/depth fields are invalid")
        payload = {
            "event_type": "MARKET_DECISION",
            "prediction_id": prediction_id,
            "quote_id": str(quote_id),
            "quote": _json_value(quote),
            "decision": _json_value(dict(decision)),
            "paper_trade": None if paper_trade is None else _json_value(dict(paper_trade)),
        }
        existing = [
            event for event in self._events()
            if event.get("event_type") == "MARKET_DECISION"
            and event.get("prediction_id") == prediction_id
            and event.get("quote_id") == str(quote_id)
        ]
        if existing:
            if existing[-1] == payload:
                return False
            raise ValueError(f"quote_id already exists with different content: {quote_id}")
        self._append_event(payload)
        return True

    def resolve(
        self,
        prediction_id: str,
        final_result: str,
        *,
        resolved_at: datetime,
        paper_pnl: Optional[float] = None,
    ) -> bool:
        record = self.get(prediction_id)
        if record is None:
            raise KeyError(f"unknown prediction_id: {prediction_id}")
        resolved = _utc(resolved_at, "resolved_at")
        if resolved < record.scheduled_start:
            raise ValueError("resolution must occur at or after scheduled_start")
        if final_result not in {"TEAM_A", "TEAM_B", "VOID"}:
            raise ValueError("final_result must be TEAM_A, TEAM_B, or VOID")
        existing = [event for event in self._events() if event.get("event_type") == "RESOLUTION" and event.get("prediction_id") == prediction_id]
        event = {"event_type": "RESOLUTION", "prediction_id": prediction_id, "final_result": final_result, "resolved_at": resolved.isoformat(), "paper_pnl": paper_pnl}
        if existing:
            if existing[-1] == event:
                return False
            raise ValueError(f"prediction_id already resolved: {prediction_id}")
        self._append_event(event)
        return True

    def _current(self) -> dict[str, PredictionRecord]:
        records: dict[str, PredictionRecord] = {}
        quotes: dict[str, Mapping[str, Any]] = {}
        decisions: dict[str, Mapping[str, Any]] = {}
        resolutions: dict[str, Mapping[str, Any]] = {}
        for event in self._events():
            event_type = event.get("event_type")
            if event_type == "PREDICTION_FROZEN":
                record = PredictionRecord.from_dict(event["record"])
                records[record.prediction_id] = record
            elif event_type == "MARKET_QUOTE":
                quotes[str(event["prediction_id"])] = event.get("quote", {})
            elif event_type == "MARKET_DECISION":
                prediction_id = str(event["prediction_id"])
                quotes[prediction_id] = event.get("quote", {})
                decisions[prediction_id] = event.get("decision", {})
            elif event_type == "RESOLUTION":
                resolutions[str(event["prediction_id"])] = event
        output: dict[str, PredictionRecord] = {}
        for prediction_id, record in records.items():
            quote = quotes.get(prediction_id, record.market_quote)
            decision = decisions.get(prediction_id)
            if decision:
                record = replace(
                    record,
                    market_quote=quote,
                    action=str(decision.get("action", record.action)),
                    expected_value=None if decision.get("expected_value") is None else float(decision["expected_value"]),
                    max_paper_stake=float(decision.get("max_paper_stake", record.max_paper_stake)),
                )
            resolution = resolutions.get(prediction_id)
            if resolution:
                result = str(resolution["final_result"])
                predicted = record.predicted_side
                record = replace(
                    record,
                    status="RESOLVED",
                    market_quote=quote,
                    final_result=result,
                    resolved_at=datetime.fromisoformat(str(resolution["resolved_at"]).replace("Z", "+00:00")),
                    correct=None if result == "VOID" or predicted is None else predicted == result,
                    paper_pnl=resolution.get("paper_pnl"),
                )
            elif quote is not None:
                record = replace(record, market_quote=quote)
            output[prediction_id] = record
        return output

    def get(self, prediction_id: str) -> Optional[PredictionRecord]:
        return self._current().get(prediction_id)

    def records(self) -> tuple[PredictionRecord, ...]:
        return tuple(sorted(self._current().values(), key=lambda record: record.prediction_timestamp))

    def replay(
        self,
        *,
        day: Optional[str] = None,
        title: Optional[str] = None,
        tournament: Optional[str] = None,
        match_id: Optional[str] = None,
    ) -> tuple[PredictionRecord, ...]:
        records: Iterable[PredictionRecord] = self.records()
        if day:
            records = (record for record in records if record.scheduled_start.date().isoformat() == day)
        if title:
            records = (record for record in records if record.title.casefold() == title.casefold())
        if tournament:
            records = (record for record in records if record.tournament.casefold() == tournament.casefold())
        if match_id:
            records = (record for record in records if record.match_id == match_id)
        return tuple(records)


__all__ = ["PredictionLogStore", "PredictionRecord"]
