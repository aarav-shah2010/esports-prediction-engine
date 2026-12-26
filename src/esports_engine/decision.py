"""Market-independent decision rules and conservative stake sizing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class TransactionCosts:
    """All-in per-share costs beyond the executable ask.

    Costs are explicit because a 30-cent quote is not a 30-cent break-even
    price after fees, spread, slippage, and latency.  ``fee_rate`` is applied
    to the quote; the other terms are absolute dollars per share.
    """

    fee_rate: float = 0.0
    fee_per_share: float = 0.0
    slippage_per_share: float = 0.0
    latency_per_share: float = 0.0

    def per_share(self, executable_price: float) -> float:
        if executable_price < 0 or executable_price > 1:
            raise ValueError("executable price must lie in [0, 1]")
        values = (
            self.fee_rate,
            self.fee_per_share,
            self.slippage_per_share,
            self.latency_per_share,
        )
        if any(value < 0 for value in values):
            raise ValueError("transaction costs must be non-negative")
        return float(executable_price * self.fee_rate + self.fee_per_share + self.slippage_per_share + self.latency_per_share)


@dataclass(frozen=True)
class MarketQuote:
    """A point-in-time executable quote, never a closing/midpoint price."""

    contract_id: str
    timestamp: float
    yes_ask: float
    yes_bid: Optional[float] = None
    # Executable YES depth in shares/contracts, not dollars. A caller that
    # wants a dollar threshold should convert it at the quote price before
    # evaluating the decision.
    depth: float = 0.0
    mapping_confirmed: bool = True
    time_to_close_seconds: Optional[float] = None
    title: Optional[str] = None
    tournament: Optional[str] = None
    team: Optional[str] = None
    # Optional separate NO-side book fields. Kept after the original fields so
    # existing positional YES quote construction remains backward compatible.
    no_ask: Optional[float] = None
    no_bid: Optional[float] = None
    no_depth: Optional[float] = None

    @property
    def spread(self) -> Optional[float]:
        if self.yes_bid is None:
            return None
        return float(self.yes_ask - self.yes_bid)

    def spread_for(self, side: str) -> Optional[float]:
        side = str(side).upper()
        if side == "YES":
            return self.spread
        if side == "NO":
            if self.no_ask is None or self.no_bid is None:
                return None
            return float(self.no_ask - self.no_bid)
        raise ValueError("side must be YES or NO")

    def ask_for(self, side: str) -> Optional[float]:
        side = str(side).upper()
        if side == "YES":
            return float(self.yes_ask)
        if side == "NO":
            return None if self.no_ask is None else float(self.no_ask)
        raise ValueError("side must be YES or NO")

    def depth_for(self, side: str) -> float:
        side = str(side).upper()
        if side == "YES":
            return float(self.depth)
        if side == "NO":
            return 0.0 if self.no_depth is None else float(self.no_depth)
        raise ValueError("side must be YES or NO")

    def validate(self) -> None:
        if not self.contract_id:
            raise ValueError("contract_id is required")
        if not 0 <= self.yes_ask <= 1:
            raise ValueError("yes_ask must lie in [0, 1]")
        if self.yes_bid is not None and not 0 <= self.yes_bid <= self.yes_ask:
            raise ValueError("yes_bid must lie in [0, yes_ask]")
        if self.no_ask is not None and not 0 <= self.no_ask <= 1:
            raise ValueError("no_ask must lie in [0, 1]")
        if self.no_bid is not None:
            if self.no_ask is None or not 0 <= self.no_bid <= self.no_ask:
                raise ValueError("no_bid must lie in [0, no_ask]")
        if self.no_depth is not None and self.no_depth < 0:
            raise ValueError("no_depth must be non-negative")
        if self.depth < 0:
            raise ValueError("depth must be non-negative")


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    contract_id: str
    p_game: float
    p_low: float
    p_high: float
    executable_price: float
    all_in_cost_per_share: float
    edge: float
    kelly_fraction: float
    max_stake: float
    side: str = "YES"
    depth: float = 0.0
    spread: Optional[float] = None
    fee_per_share: float = 0.0
    slippage_per_share: float = 0.0
    latency_per_share: float = 0.0
    fee_rate: float = 0.0

    @property
    def break_even_probability(self) -> float:
        return float(self.executable_price + self.all_in_cost_per_share)

    @property
    def expected_value(self) -> float:
        return float(self.edge)

    @property
    def estimated_execution_cost(self) -> float:
        """Total per-share cost beyond the executable ask."""

        return float(self.all_in_cost_per_share)

    def as_dict(self) -> dict[str, object]:
        """Provider-neutral decision payload for replay and audit logs."""

        return {
            "action": self.action,
            "reason": self.reason,
            "contract_id": self.contract_id,
            "side": self.side,
            "p_game": self.p_game,
            "p_low": self.p_low,
            "p_high": self.p_high,
            "executable_price": self.executable_price,
            "fees_per_share": self.fee_per_share + self.executable_price * self.fee_rate,
            "fee_rate": self.fee_rate,
            "slippage_per_share": self.slippage_per_share,
            "latency_per_share": self.latency_per_share,
            "estimated_execution_cost_per_share": self.estimated_execution_cost,
            "break_even_probability": self.break_even_probability,
            "expected_value": self.expected_value,
            "edge": self.edge,
            "kelly_fraction": self.kelly_fraction,
            "max_paper_stake": self.max_stake,
            "depth": self.depth,
            "spread": self.spread,
        }

    @property
    def accepted(self) -> bool:
        return self.action == "BET"


class DecisionEngine:
    """Convert a frozen game probability and an executable quote to BET/PASS.

    ``p_game`` is supplied by the caller before quote inspection.  This class
    cannot train on, or alter, market prices.  It is therefore safe to use as
    the market-comparison layer around an independent sports model.
    """

    def __init__(
        self,
        *,
        edge_threshold: float = 0.05,
        min_depth: float = 1.0,
        max_spread: Optional[float] = 0.10,
        min_time_to_close_seconds: float = 0.0,
        fractional_kelly: float = 0.10,
        bankroll: float = 1000.0,
        max_stake_per_trade: float = 25.0,
    ) -> None:
        if edge_threshold < 0 or min_depth < 0 or fractional_kelly < 0 or bankroll <= 0 or max_stake_per_trade < 0:
            raise ValueError("invalid decision-engine risk parameters")
        if max_spread is not None and max_spread < 0:
            raise ValueError("max_spread must be non-negative")
        self.edge_threshold = float(edge_threshold)
        self.min_depth = float(min_depth)
        self.max_spread = None if max_spread is None else float(max_spread)
        self.min_time_to_close_seconds = float(min_time_to_close_seconds)
        self.fractional_kelly = float(fractional_kelly)
        self.bankroll = float(bankroll)
        self.max_stake_per_trade = float(max_stake_per_trade)

    @staticmethod
    def _validate_probability(value: float, name: str) -> float:
        value = float(value)
        if not 0 <= value <= 1:
            raise ValueError(f"{name} must lie in [0, 1]")
        return value

    @staticmethod
    def _kelly_fraction(p_low: float, all_in_price: float) -> float:
        # Binary contract: pay c, receive $1 if YES resolves.  The fraction of
        # bankroll to risk at full Kelly is (p-c)/(1-c).
        if all_in_price <= 0 or all_in_price >= 1:
            return 0.0
        return max(0.0, min(1.0, (p_low - all_in_price) / (1.0 - all_in_price)))

    def evaluate(
        self,
        *,
        p_game: float,
        p_low: float,
        p_high: float,
        quote: MarketQuote,
        costs: TransactionCosts = TransactionCosts(),
        uncertainty_reason: Optional[str] = None,
    ) -> Decision:
        """Return a YES-side paper-trading decision using conservative ``p_low``."""

        return self.evaluate_side(
            p_game=p_game,
            p_low=p_low,
            p_high=p_high,
            quote=quote,
            side="YES",
            costs=costs,
            uncertainty_reason=uncertainty_reason,
        )

    def evaluate_side(
        self,
        *,
        p_game: float,
        p_low: float,
        p_high: float,
        quote: MarketQuote,
        side: str,
        costs: TransactionCosts = TransactionCosts(),
        uncertainty_reason: Optional[str] = None,
    ) -> Decision:
        """Evaluate either binary side after the game probability is frozen.

        For a NO contract, the game-only probability is transformed to
        ``1-p_game`` and the interval endpoints are reversed.  The quote is
        still read only here, after the caller has produced ``p_game``.
        """

        quote.validate()
        side = str(side).upper()
        if side not in {"YES", "NO"}:
            raise ValueError("side must be YES or NO")
        p_game = self._validate_probability(p_game, "p_game")
        p_low = self._validate_probability(p_low, "p_low")
        p_high = self._validate_probability(p_high, "p_high")
        if p_low > p_high:
            raise ValueError("p_low must not exceed p_high")
        if not p_low <= p_game <= p_high:
            raise ValueError("p_game must lie within [p_low, p_high]")
        side_low = p_low if side == "YES" else 1.0 - p_high
        executable_price = quote.ask_for(side)
        depth = quote.depth_for(side)
        spread = quote.spread_for(side)
        reasons: list[str] = []
        if uncertainty_reason:
            reasons.append(uncertainty_reason)
        if executable_price is None:
            reasons.append(f"no executable {side} ask")
            executable_price = 0.0
        all_in = executable_price + costs.per_share(executable_price)
        edge = side_low - all_in
        if not quote.mapping_confirmed:
            reasons.append("contract mapping is not confirmed")
        if depth < self.min_depth:
            reasons.append("insufficient executable depth")
        if self.max_spread is not None and spread is not None and spread > self.max_spread:
            reasons.append("spread exceeds limit")
        if quote.time_to_close_seconds is not None and quote.time_to_close_seconds < self.min_time_to_close_seconds:
            reasons.append("too close to market close")
        if edge < self.edge_threshold:
            reasons.append("conservative edge below threshold")
        action = "BET" if not reasons else "PASS"
        full_kelly = self._kelly_fraction(side_low, all_in)
        used_kelly = min(1.0, self.fractional_kelly * full_kelly)
        # A safe stake cannot exceed the dollars currently executable at the
        # quoted ask.  The simulator will still walk levels and may fill less
        # when latency/partial-fill rules apply.
        liquidity_cap = max(0.0, depth * executable_price)
        max_stake = (
            min(self.max_stake_per_trade, self.bankroll * used_kelly, liquidity_cap)
            if action == "BET"
            else 0.0
        )
        reason = "accepted" if action == "BET" else "; ".join(reasons)
        return Decision(
            action=action,
            reason=reason,
            contract_id=quote.contract_id,
            p_game=p_game,
            p_low=p_low,
            p_high=p_high,
            executable_price=float(executable_price),
            all_in_cost_per_share=all_in - executable_price,
            edge=float(edge),
            kelly_fraction=float(used_kelly),
            max_stake=float(max_stake),
            side=side,
            depth=float(depth),
            spread=spread,
            fee_per_share=float(costs.fee_per_share),
            slippage_per_share=float(costs.slippage_per_share),
            latency_per_share=float(costs.latency_per_share),
            fee_rate=float(costs.fee_rate),
        )
