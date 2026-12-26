"""Provider-specific normalization for executable market data."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from .schemas import ApiPage, OrderBookLevel, OrderBookSnapshot
from .decision import MarketQuote
from .schemas import MarketContract


class MarketDataNormalizationError(ValueError):
    """Raised when a provider payload cannot be safely normalized."""


def _levels(raw: Any, *, field: str) -> tuple[tuple[Decimal, Decimal], ...]:
    if raw in (None, []):
        return ()
    if not isinstance(raw, (list, tuple)):
        raise MarketDataNormalizationError(f"{field} must be a list of price/quantity levels")
    output: list[tuple[Decimal, Decimal]] = []
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise MarketDataNormalizationError(f"{field} contains a malformed level")
        try:
            price = Decimal(str(row[0]))
            quantity = Decimal(str(row[1]))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise MarketDataNormalizationError(f"{field} contains a non-numeric level") from exc
        if not price.is_finite() or not quantity.is_finite() or not 0 <= price <= 1 or quantity <= 0:
            raise MarketDataNormalizationError(f"{field} contains an invalid price or quantity")
        output.append((price, quantity))
    return tuple(output)


def normalize_kalshi_orderbook(page: ApiPage, *, market_id: str) -> OrderBookSnapshot:
    """Convert Kalshi YES/NO bids into a provider-neutral snapshot.

    Kalshi's binary order book reports bids for both YES and NO. A NO bid at
    ``p`` is an executable YES ask at ``1-p`` for the same quantity. The
    conversion is exact in Decimal arithmetic and preserves the page capture
    timestamp; no midpoint or derived closing price is introduced.
    """

    if not market_id.strip():
        raise MarketDataNormalizationError("market_id is required")
    payload: Mapping[str, Any] = page.payload
    book = payload.get("orderbook_fp", payload.get("orderbook"))
    if not isinstance(book, Mapping):
        raise MarketDataNormalizationError("Kalshi payload lacks an orderbook object")
    yes = _levels(book.get("yes_dollars"), field="yes_dollars")
    no = _levels(book.get("no_dollars"), field="no_dollars")
    bids = tuple(OrderBookLevel(price, quantity) for price, quantity in sorted(yes, key=lambda item: item[0], reverse=True))
    asks = tuple(
        OrderBookLevel(Decimal("1") - price, quantity)
        for price, quantity in sorted(no, key=lambda item: Decimal("1") - item[0])
    )
    return OrderBookSnapshot("kalshi", market_id, page.captured_at, bids=bids, asks=asks)


def normalize_polymarket_orderbook(page: ApiPage, *, asset_id: str) -> OrderBookSnapshot:
    """Normalize a Polymarket CLOB token book without changing its side prices."""

    if not asset_id.strip():
        raise MarketDataNormalizationError("asset_id is required")
    payload: Mapping[str, Any] = page.payload
    book = payload.get("data", payload)
    if not isinstance(book, Mapping):
        raise MarketDataNormalizationError("Polymarket payload lacks a book object")

    def clob_levels(raw: Any, *, field: str) -> tuple[OrderBookLevel, ...]:
        if raw in (None, []):
            return ()
        if not isinstance(raw, (list, tuple)):
            raise MarketDataNormalizationError(f"{field} must be a list of levels")
        values: list[OrderBookLevel] = []
        for row in raw:
            if isinstance(row, Mapping):
                price, quantity = row.get("price"), row.get("size", row.get("quantity"))
            elif isinstance(row, (list, tuple)) and len(row) == 2:
                price, quantity = row
            else:
                raise MarketDataNormalizationError(f"{field} contains a malformed level")
            try:
                values.append(OrderBookLevel(Decimal(str(price)), Decimal(str(quantity))))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise MarketDataNormalizationError(f"{field} contains an invalid level") from exc
        return tuple(values)

    bids = tuple(sorted(clob_levels(book.get("bids"), field="bids"), key=lambda item: item.price, reverse=True))
    asks = tuple(sorted(clob_levels(book.get("asks"), field="asks"), key=lambda item: item.price))
    return OrderBookSnapshot("polymarket", asset_id, page.captured_at, bids=bids, asks=asks)


def snapshot_to_market_quote(
    snapshot: OrderBookSnapshot,
    contract: MarketContract,
    *,
    mapping_confirmed: bool = False,
    time_to_close_seconds: float | None = None,
) -> MarketQuote:
    """Create an executable quote from a normalized YES book.

    The snapshot must identify the same venue/market as the contract and must
    contain an ask. Depth is summed across executable YES ask levels; midpoint
    or last-trade values are never substituted.
    """

    expected_snapshot_id = contract.yes_token_id if contract.venue == "polymarket" else contract.market_id
    if snapshot.venue != contract.venue or not expected_snapshot_id or snapshot.market_id != expected_snapshot_id:
        raise MarketDataNormalizationError("book and contract identifiers do not match")
    if not snapshot.asks:
        raise MarketDataNormalizationError("book has no executable YES ask")
    best_ask = min(snapshot.asks, key=lambda level: level.price)
    best_bid = max(snapshot.bids, key=lambda level: level.price) if snapshot.bids else None
    return MarketQuote(
        contract_id=contract.market_id,
        timestamp=snapshot.captured_at.timestamp(),
        yes_ask=float(best_ask.price),
        yes_bid=float(best_bid.price) if best_bid is not None else None,
        depth=float(sum(level.quantity for level in snapshot.asks)),
        mapping_confirmed=bool(mapping_confirmed),
        time_to_close_seconds=time_to_close_seconds,
        title=contract.title,
        team=contract.participant_a,
    )


def snapshot_to_binary_market_quote(
    yes_snapshot: OrderBookSnapshot,
    contract: MarketContract,
    *,
    no_snapshot: OrderBookSnapshot | None = None,
    mapping_confirmed: bool = False,
    time_to_close_seconds: float | None = None,
) -> MarketQuote:
    """Combine executable YES and NO books into one binary quote.

    Polymarket exposes separate token books, so callers pass an explicit NO
    snapshot. Kalshi's binary YES/NO bid representation is already normalized
    into one snapshot; in that case the complementary prices and depths are
    derived exactly from the same book. No midpoint, last trade, or model
    probability is substituted.
    """

    yes_quote = snapshot_to_market_quote(
        yes_snapshot,
        contract,
        mapping_confirmed=mapping_confirmed,
        time_to_close_seconds=time_to_close_seconds,
    )
    no_ask: float | None = None
    no_bid: float | None = None
    no_depth: float | None = None
    if contract.venue == "kalshi":
        if yes_snapshot.bids:
            best_yes_bid = max(yes_snapshot.bids, key=lambda level: level.price)
            no_ask = float(Decimal("1") - best_yes_bid.price)
            no_depth = float(sum(level.quantity for level in yes_snapshot.bids))
        if yes_snapshot.asks:
            best_yes_ask = min(yes_snapshot.asks, key=lambda level: level.price)
            no_bid = float(Decimal("1") - best_yes_ask.price)
    elif no_snapshot is not None:
        if no_snapshot.venue != "polymarket" or no_snapshot.market_id != contract.no_token_id:
            raise MarketDataNormalizationError("NO book and contract identifiers do not match")
        if no_snapshot.asks:
            best_no_ask = min(no_snapshot.asks, key=lambda level: level.price)
            no_ask = float(best_no_ask.price)
            no_depth = float(sum(level.quantity for level in no_snapshot.asks))
        if no_snapshot.bids:
            best_no_bid = max(no_snapshot.bids, key=lambda level: level.price)
            no_bid = float(best_no_bid.price)
    return MarketQuote(
        contract_id=yes_quote.contract_id,
        timestamp=yes_quote.timestamp,
        yes_ask=yes_quote.yes_ask,
        yes_bid=yes_quote.yes_bid,
        depth=yes_quote.depth,
        mapping_confirmed=yes_quote.mapping_confirmed,
        time_to_close_seconds=yes_quote.time_to_close_seconds,
        title=yes_quote.title,
        team=yes_quote.team,
        no_ask=no_ask,
        no_bid=no_bid,
        no_depth=no_depth,
    )
