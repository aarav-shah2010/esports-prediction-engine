"""Append-only paper-trading ledger; no order-placement or wallet methods."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Iterable, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class PaperLedgerRecord:
    record_id: str
    event_id: str
    captured_at: str
    model_version: str
    p_game: float
    p_low: float
    p_high: float
    action: str
    executable_price: float
    stake: float
    fees: float = 0.0
    shares: float = 0.0
    outcome: Optional[bool] = None
    payout: Optional[float] = None
    source_url: str = ""
    side: str = "YES"
    reason: str = ""
    edge: float = 0.0
    expected_value: float = 0.0
    break_even_probability: float = 0.0
    depth: float = 0.0
    spread: Optional[float] = None
    slippage: float = 0.0
    latency: float = 0.0
    all_in_cost_per_share: float = 0.0

    def __post_init__(self) -> None:
        if not self.record_id or not self.event_id or not self.model_version:
            raise ValueError("record_id, event_id, and model_version are required")
        if self.action not in {"BET", "PASS"}:
            raise ValueError("action must be BET or PASS")
        values = (self.p_game, self.p_low, self.p_high)
        if any(not 0 <= float(v) <= 1 for v in values) or self.p_low > self.p_game or self.p_game > self.p_high:
            raise ValueError("probability interval is invalid")
        if not 0 <= self.executable_price <= 1 or self.stake < 0 or self.fees < 0 or self.shares < 0:
            raise ValueError("price/stake/fees are invalid")
        if self.side not in {"YES", "NO"}:
            raise ValueError("side must be YES or NO")
        cost_values = (self.depth, self.slippage, self.latency, self.all_in_cost_per_share)
        if any(not isfinite(float(value)) or value < 0 for value in cost_values) or (self.spread is not None and (not isfinite(float(self.spread)) or self.spread < 0)):
            raise ValueError("depth/spread/cost fields are invalid")
        if not isfinite(float(self.edge)) or not isfinite(float(self.expected_value)) or not 0 <= float(self.break_even_probability) <= 1:
            raise ValueError("edge/break-even fields are invalid")

    @property
    def settled(self) -> bool:
        return self.outcome is not None or self.action == "PASS"

    @property
    def pnl(self) -> Optional[float]:
        if self.outcome is None or self.action != "BET":
            return None
        payout = self.payout if self.payout is not None else (self.shares if self.shares > 0 else self.stake / self.executable_price if self.executable_price else 0.0) if self.outcome else 0.0
        return float(payout - self.stake - self.fees - self.slippage - self.latency)


class PaperLedger:
    """Append-only JSONL store with duplicate-record protection."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ids = self._read_ids()

    def _read_ids(self) -> set[str]:
        if not self.path.exists():
            return set()
        ids: set[str] = set()
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            payload = json.loads(line)
            if payload.get("record_id"):
                ids.add(str(payload["record_id"]))
        return ids

    def append(self, record: PaperLedgerRecord) -> bool:
        if record.record_id in self._ids:
            return False
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(record), sort_keys=True, separators=(",", ":")) + "\n")
        self._ids.add(record.record_id)
        return True

    def append_decision(
        self,
        *,
        record_id: str,
        event_id: str,
        captured_at: str,
        model_version: str,
        decision: object,
        source_url: str = "",
    ) -> bool:
        """Persist one evaluated paper decision without placing an order.

        ``decision`` is intentionally duck-typed so the ledger remains a
        storage boundary: it needs the immutable fields emitted by
        :class:`DecisionEngine` but does not import or own the model.  Costs
        are already folded into ``all_in_cost_per_share`` by the decision
        layer, and a zero-priced quote is recorded as a PASS-sized zero fill.
        """

        action = str(getattr(decision, "action"))
        price = float(getattr(decision, "executable_price"))
        stake = float(getattr(decision, "max_stake")) if action == "BET" else 0.0
        shares = stake / price if action == "BET" and price > 0.0 else 0.0
        fee_rate = max(0.0, float(getattr(decision, "fee_rate", 0.0)))
        fee_per_share = max(0.0, float(getattr(decision, "fee_per_share", 0.0)))
        slippage_per_share = max(0.0, float(getattr(decision, "slippage_per_share", 0.0)))
        latency_per_share = max(0.0, float(getattr(decision, "latency_per_share", 0.0)))
        all_in_cost = max(0.0, float(getattr(decision, "all_in_cost_per_share")))
        record = PaperLedgerRecord(
            record_id=record_id,
            event_id=event_id,
            captured_at=captured_at,
            model_version=model_version,
            p_game=float(getattr(decision, "p_game")),
            p_low=float(getattr(decision, "p_low")),
            p_high=float(getattr(decision, "p_high")),
            action=action,
            executable_price=price,
            stake=stake,
            fees=shares * (fee_per_share + price * fee_rate),
            shares=shares,
            source_url=source_url,
            side=str(getattr(decision, "side", "YES")),
            reason=str(getattr(decision, "reason", "")),
            edge=float(getattr(decision, "edge", 0.0)),
            expected_value=float(getattr(decision, "expected_value", 0.0)),
            break_even_probability=float(getattr(decision, "break_even_probability", price + fee_per_share)),
            depth=float(getattr(decision, "depth", 0.0)),
            spread=getattr(decision, "spread", None),
            slippage=shares * slippage_per_share,
            latency=shares * latency_per_share,
            all_in_cost_per_share=all_in_cost,
        )
        return self.append(record)

    def records(self) -> tuple[PaperLedgerRecord, ...]:
        if not self.path.exists():
            return ()
        return tuple(PaperLedgerRecord(**json.loads(line)) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip())

    def summary(self) -> dict[str, float | int]:
        records = self.records()
        bets = [record for record in records if record.action == "BET"]
        settled = [record for record in bets if record.pnl is not None]
        pnl = sum(float(record.pnl or 0.0) for record in settled)
        turnover = sum(record.stake + record.fees + record.slippage + record.latency for record in bets)
        wins = sum(bool(record.outcome) for record in settled)
        return {
            "records": len(records),
            "bets": len(bets),
            "settled_bets": len(settled),
            "wins": wins,
            "accuracy": wins / len(settled) if settled else 0.0,
            "coverage": len(bets) / len(records) if records else 0.0,
            "pnl": pnl,
            "turnover": turnover,
            "roi": pnl / turnover if turnover else 0.0,
        }
