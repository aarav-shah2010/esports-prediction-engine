"""Immutable, provider-neutral schemas for market snapshots and provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Mapping

__all__ = [
    "ApiPage",
    "MarketContract",
    "OrderBookLevel",
    "OrderBookSnapshot",
    "SourceRecord",
    "TradeTick",
]


def _decimal(value: Any, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def _utc(value: datetime | str | int | float, name: str = "timestamp") -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, (int, float)):
        result = datetime.fromtimestamp(value, tz=timezone.utc)
    elif isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        try:
            result = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    else:
        raise ValueError(f"{name} must be a datetime or timestamp")
    if result.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    return result.astimezone(timezone.utc)


@dataclass(frozen=True)
class SourceRecord:
    """Registry entry documenting lawful use and provenance of a source."""

    source_id: str
    owner: str
    url: str
    fields: tuple[str, ...] = ()
    license_name: str = ""
    permitted_purpose: str = "research"
    rate_limit_description: str = ""
    retention_description: str = ""
    attribution: str = ""
    deletion_obligations: str = ""

    def __post_init__(self) -> None:
        for name in ("source_id", "owner", "url"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} cannot be empty")
        if self.permitted_purpose.lower() not in {"research", "paper-trading", "internal"}:
            raise ValueError("source purpose must be explicitly non-production")
        object.__setattr__(self, "fields", tuple(self.fields))


@dataclass(frozen=True)
class MarketContract:
    venue: str
    market_id: str
    question: str
    event_id: str | None = None
    title: str | None = None
    yes_token_id: str | None = None
    no_token_id: str | None = None
    status: str = "unknown"
    open_time: datetime | None = None
    close_time: datetime | None = None
    scheduled_time: datetime | None = None
    resolution_rules: str = ""
    captured_at: datetime | None = None
    source_url: str | None = None
    participant_a: str | None = None
    participant_b: str | None = None
    game_title: str | None = None
    map_number: int | None = None
    series_format: str | None = None

    def __post_init__(self) -> None:
        if self.venue.lower() not in {"kalshi", "polymarket"}:
            raise ValueError("venue must be kalshi or polymarket")
        if not self.market_id.strip() or not self.question.strip():
            raise ValueError("market_id and question cannot be empty")
        if self.open_time and self.close_time and self.close_time < self.open_time:
            raise ValueError("close_time cannot precede open_time")
        for attr in ("open_time", "close_time", "scheduled_time", "captured_at"):
            value = getattr(self, attr)
            if value is not None and value.tzinfo is None:
                raise ValueError(f"{attr} must include a timezone")
        if self.participant_a is not None and self.participant_b is not None:
            if not self.participant_a.strip() or not self.participant_b.strip() or self.participant_a == self.participant_b:
                raise ValueError("participants must be distinct non-empty values")
        if self.map_number is not None and self.map_number <= 0:
            raise ValueError("map_number must be positive")
        object.__setattr__(self, "venue", self.venue.lower())


@dataclass(frozen=True)
class OrderBookLevel:
    price: Decimal
    quantity: Decimal

    def __post_init__(self) -> None:
        p, q = _decimal(self.price, "price"), _decimal(self.quantity, "quantity")
        if p < 0 or p > 1:
            raise ValueError("price must be between 0 and 1")
        if q <= 0:
            raise ValueError("quantity must be positive")
        object.__setattr__(self, "price", p)
        object.__setattr__(self, "quantity", q)


@dataclass(frozen=True)
class OrderBookSnapshot:
    venue: str
    market_id: str
    captured_at: datetime
    bids: tuple[OrderBookLevel, ...] = ()
    asks: tuple[OrderBookLevel, ...] = ()
    sequence: str | int | None = None

    def __post_init__(self) -> None:
        if self.venue.lower() not in {"kalshi", "polymarket"}:
            raise ValueError("venue must be kalshi or polymarket")
        if not self.market_id.strip() or self.captured_at.tzinfo is None:
            raise ValueError("market_id and timezone-aware captured_at are required")
        object.__setattr__(self, "captured_at", _utc(self.captured_at))
        object.__setattr__(self, "venue", self.venue.lower())
        object.__setattr__(self, "bids", tuple(self.bids))
        object.__setattr__(self, "asks", tuple(self.asks))


@dataclass(frozen=True)
class TradeTick:
    venue: str
    market_id: str
    trade_id: str
    price: Decimal
    quantity: Decimal
    timestamp: datetime
    side: str | None = None

    def __post_init__(self) -> None:
        if self.venue.lower() not in {"kalshi", "polymarket"}:
            raise ValueError("venue must be kalshi or polymarket")
        if not self.trade_id.strip() or not self.market_id.strip():
            raise ValueError("trade_id and market_id cannot be empty")
        object.__setattr__(self, "price", _decimal(self.price, "price"))
        object.__setattr__(self, "quantity", _decimal(self.quantity, "quantity"))
        if not (Decimal("0") <= self.price <= Decimal("1")) or self.quantity <= 0:
            raise ValueError("trade price must be in [0, 1] and quantity positive")
        object.__setattr__(self, "timestamp", _utc(self.timestamp))
        object.__setattr__(self, "venue", self.venue.lower())


@dataclass(frozen=True)
class ApiPage:
    """Raw JSON response plus cursor and capture metadata for reproducibility."""

    payload: Mapping[str, Any]
    captured_at: datetime
    next_cursor: str | None = None
    request_url: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "captured_at", _utc(self.captured_at))
        # A page is a historical snapshot: callers must not mutate the raw
        # response after it has been timestamped and persisted.
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))
