"""Point-in-time paper-trading backtest utilities.

The simulator walks executable ask levels, models voids as a return of stake,
and never uses market prices as model features.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Iterable, Optional

import numpy as np

from .decision import Decision, DecisionEngine, MarketQuote, TransactionCosts


@dataclass(frozen=True)
class BookLevel:
    price: float
    quantity: float

    def __post_init__(self) -> None:
        if not 0 <= float(self.price) <= 1 or float(self.quantity) <= 0:
            raise ValueError("book level requires price in [0, 1] and positive quantity")

    @property
    def size(self) -> float:
        return float(self.quantity)


@dataclass(frozen=True)
class OrderBookSnapshot:
    timestamp: float
    yes_asks: tuple[BookLevel, ...] = ()
    yes_bids: tuple[BookLevel, ...] = ()
    no_asks: tuple[BookLevel, ...] = ()
    no_bids: tuple[BookLevel, ...] = ()

    @property
    def best_ask(self) -> Optional[BookLevel]:
        return min(self.yes_asks, key=lambda level: level.price) if self.yes_asks else None

    @property
    def depth(self) -> float:
        return float(sum(level.quantity for level in self.yes_asks))

    @property
    def no_best_ask(self) -> Optional[BookLevel]:
        return min(self.no_asks, key=lambda level: level.price) if self.no_asks else None

    @property
    def no_depth(self) -> float:
        return float(sum(level.quantity for level in self.no_asks))


@dataclass(frozen=True)
class PaperEvent:
    event_id: str
    p_game: float
    p_low: float
    p_high: float
    quote: MarketQuote
    outcome: Optional[bool]
    book: Optional[OrderBookSnapshot] = None
    tournament: Optional[str] = None
    side: str = "YES"


@dataclass(frozen=True)
class PaperTrade:
    event_id: str
    shares: float
    gross_spend: float
    payout: float
    pnl: float
    outcome: Optional[bool]
    action: str
    reason: str
    fees: float = 0.0
    tournament: Optional[str] = None
    side: str = "YES"


@dataclass(frozen=True)
class PaperBacktestResult:
    trades: tuple[PaperTrade, ...]
    initial_cash: float
    final_cash: float
    accepted_count: int
    total_events: int
    accuracy: float
    coverage: float
    max_drawdown: float = 0.0
    grouped_profit: dict[str, float] = field(default_factory=dict)

    @property
    def pnl(self) -> float:
        return self.final_cash - self.initial_cash

    @property
    def decisions(self) -> tuple[PaperTrade, ...]:
        return self.trades

    @property
    def turnover(self) -> float:
        return sum(t.gross_spend for t in self.trades)

    @property
    def total_pnl(self) -> float:
        return self.pnl

    @property
    def roi(self) -> float:
        return 0.0 if self.turnover + self.fees <= 0 else self.pnl / (self.turnover + self.fees)

    @property
    def fees(self) -> float:
        return float(sum(trade.fees for trade in self.trades))

    def roi_confidence_interval(
        self, *, group: str = "tournament", n_bootstrap: int = 2000, seed: int = 7
    ) -> tuple[float, float]:
        """Bootstrap a 95% after-cost ROI interval by event group.

        The grouping prevents multiple bets in one tournament from being
        treated as independent observations.  Unlabelled trades fall back to
        event IDs, which is conservative for a paper report.
        """

        if n_bootstrap <= 0:
            raise ValueError("n_bootstrap must be positive")
        if not self.trades:
            return (float("nan"), float("nan"))
        grouped: dict[str, list[PaperTrade]] = {}
        for trade in self.trades:
            value = getattr(trade, group, None) if group != "event" else trade.event_id
            grouped.setdefault(str(value) if value is not None else trade.event_id, []).append(trade)
        buckets = list(grouped.values())
        rng = np.random.default_rng(seed)
        estimates = np.empty(n_bootstrap, dtype=float)
        for index in range(n_bootstrap):
            selected = rng.integers(0, len(buckets), size=len(buckets))
            pnl = 0.0
            deployed = 0.0
            for chosen in selected:
                pnl += sum(item.pnl for item in buckets[chosen])
                deployed += sum(item.gross_spend + item.fees for item in buckets[chosen])
            estimates[index] = pnl / deployed if deployed else 0.0
        return float(np.quantile(estimates, 0.025)), float(np.quantile(estimates, 0.975))

    def to_dict(self) -> dict[str, object]:
        return {
            "decisions": [asdict(t) for t in self.trades],
            "pnl": self.pnl,
            "initial_cash": self.initial_cash,
            "final_cash": self.final_cash,
            "turnover": self.turnover,
            "fees": self.fees,
            "accepted": self.accepted_count,
            "accuracy": self.accuracy,
            "coverage": self.coverage,
            "roi": self.roi,
            "max_drawdown": self.max_drawdown,
        }


@dataclass(frozen=True)
class BacktestConfig:
    min_edge: float = 0.05
    uncertainty_radius: float = 0.0
    bankroll: float = 1000.0
    max_stake: float = 25.0
    min_depth: float = 1.0
    costs: TransactionCosts = TransactionCosts()


class PaperBacktester:
    def __init__(
        self,
        engine: Optional[object] = None,
        config: Optional[BacktestConfig] = None,
        *,
        initial_cash: float = 1000.0,
    ) -> None:
        # Accept both the new ``DecisionEngine`` form and the original
        # ``PaperBacktester(model, BacktestConfig)`` demo API.
        self.model = engine if engine is not None and not isinstance(engine, DecisionEngine) else None
        self.config = config or BacktestConfig(bankroll=initial_cash)
        if config is not None:
            initial_cash = config.bankroll
        self.initial_cash = float(initial_cash)
        if self.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        self.engine = engine if isinstance(engine, DecisionEngine) else DecisionEngine(
            edge_threshold=self.config.min_edge,
            min_depth=self.config.min_depth,
            bankroll=self.initial_cash,
            max_stake_per_trade=self.config.max_stake,
        )

    @staticmethod
    def _levels(event: PaperEvent) -> tuple[BookLevel, ...]:
        side = str(event.side).upper()
        if side not in {"YES", "NO"}:
            raise ValueError("PaperEvent.side must be YES or NO")
        book_levels = () if event.book is None else (event.book.yes_asks if side == "YES" else event.book.no_asks)
        if book_levels:
            return tuple(sorted(book_levels, key=lambda level: level.price))
        ask = event.quote.ask_for(side)
        depth = event.quote.depth_for(side)
        if ask is None:
            return ()
        return (BookLevel(ask, max(depth, 1e-12)),)

    def _fill(self, levels: tuple[BookLevel, ...], max_spend: float) -> tuple[float, float]:
        shares = 0.0
        spend = 0.0
        for level in levels:
            # A zero-priced resting level is not an executable finite-share
            # purchase for this simulator. Skip it rather than dividing by
            # zero or inventing infinite shares.
            if level.price <= 0.0:
                continue
            remaining = max_spend - spend
            if remaining <= 1e-12:
                break
            level_spend = min(remaining, level.price * level.quantity)
            shares += level_spend / level.price
            spend += level_spend
        return shares, spend

    def _fees_for_fill(self, levels: tuple[BookLevel, ...], max_spend: float) -> float:
        remaining = float(max_spend)
        fees = 0.0
        for level in levels:
            if level.price <= 0.0:
                continue
            if remaining <= 1e-12:
                break
            level_spend = min(remaining, level.price * level.quantity)
            fees += (level_spend / level.price) * self.config.costs.per_share(float(level.price))
            remaining -= level_spend
        return float(fees)

    def _legacy_events(self, matches: Iterable[object], prices: Iterable[object]) -> list[PaperEvent]:
        """Convert old demo records while preserving point-in-time Elo order."""

        events: list[PaperEvent] = []
        rating_model = self.model
        for match, price in zip(matches, prices):
            if hasattr(rating_model, "predict"):
                p = float(rating_model.predict(match.team_a, match.team_b))
            else:
                p = 0.5
            timestamp = price.timestamp.timestamp() if hasattr(price.timestamp, "timestamp") else float(price.timestamp)
            quote = MarketQuote(
                contract_id=str(match.match_id),
                timestamp=timestamp,
                yes_ask=float(price.yes_ask),
                yes_bid=float(price.yes_bid),
                depth=max(float(self.config.min_depth), 1.0),
                title=getattr(match, "title", None),
            )
            events.append(
                PaperEvent(
                    event_id=str(match.match_id),
                    p_game=p,
                    p_low=max(0.0, p - self.config.uncertainty_radius),
                    p_high=min(1.0, p + self.config.uncertainty_radius),
                    quote=quote,
                    outcome=bool(match.team_a_won),
                )
            )
            if hasattr(rating_model, "update"):
                rating_model.update(match.team_a, match.team_b, float(match.team_a_won))
        return events

    def run(self, events: Iterable[PaperEvent | dict[str, object]], prices: Optional[Iterable[object]] = None) -> PaperBacktestResult:
        if prices is not None:
            events = self._legacy_events(events, prices)
        events = list(events)
        trades: list[PaperTrade] = []
        cash = self.initial_cash
        peak_cash = cash
        max_drawdown = 0.0
        accepted = 0
        correct = 0
        settled_count = 0
        rejected = 0
        for raw_event in events:
            event = raw_event if isinstance(raw_event, PaperEvent) else PaperEvent(**raw_event)
            quote = event.quote
            side = str(event.side).upper()
            if side not in {"YES", "NO"}:
                raise ValueError("PaperEvent.side must be YES or NO")
            best = None if event.book is None else (event.book.best_ask if side == "YES" else event.book.no_best_ask)
            if event.book is not None and best is not None:
                quote = MarketQuote(
                    contract_id=quote.contract_id,
                    timestamp=event.book.timestamp,
                    yes_ask=float(best.price) if side == "YES" else quote.yes_ask,
                    yes_bid=quote.yes_bid if side == "NO" or quote.yes_bid is None or quote.yes_bid <= best.price else None,
                    depth=event.book.depth if side == "YES" else quote.depth,
                    mapping_confirmed=quote.mapping_confirmed,
                    time_to_close_seconds=quote.time_to_close_seconds,
                    title=quote.title,
                    tournament=quote.tournament,
                    team=quote.team,
                    no_ask=float(best.price) if side == "NO" else quote.no_ask,
                    no_bid=quote.no_bid if side == "YES" or quote.no_bid is None or quote.no_bid <= best.price else None,
                    no_depth=event.book.no_depth if side == "NO" else quote.no_depth,
                )
            decision: Decision = self.engine.evaluate_side(
                p_game=event.p_game,
                p_low=event.p_low,
                p_high=event.p_high,
                quote=quote,
                side=side,
                costs=self.config.costs,
            )
            if not decision.accepted:
                rejected += 1
                continue
            accepted += 1
            levels = self._levels(event)
            stake_limit = min(decision.max_stake, cash)
            shares, spend = self._fill(levels, stake_limit)
            if spend <= 0:
                continue
            if event.outcome is None:
                payout = spend
            else:
                contract_won = bool(event.outcome) if side == "YES" else not bool(event.outcome)
                payout = shares if contract_won else 0.0
                correct += int(contract_won)
                settled_count += 1
            # Apply costs to the walked spend.  The fee model is per-share; use
            # the executable quote for the no-book fallback.
            fees = self._fees_for_fill(levels, spend)
            pnl = payout - spend - fees
            cash += pnl
            peak_cash = max(peak_cash, cash)
            max_drawdown = max(max_drawdown, peak_cash - cash)
            trades.append(PaperTrade(event.event_id, shares, spend, payout, pnl, event.outcome, decision.action, decision.reason, fees, event.tournament, side))
        total_events = len(events)
        coverage = accepted / total_events if total_events else 0.0
        accuracy = correct / settled_count if settled_count else float("nan")
        grouped_profit: dict[str, float] = {}
        for trade in trades:
            label = trade.tournament or trade.event_id
            grouped_profit[label] = grouped_profit.get(label, 0.0) + trade.pnl
        return PaperBacktestResult(
            tuple(trades), self.initial_cash, cash, accepted, total_events,
            accuracy, coverage, max_drawdown, grouped_profit,
        )
