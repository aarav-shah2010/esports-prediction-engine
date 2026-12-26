"""Point-in-time strength priors.

This is a small, dependency-free Elo implementation.  It is intentionally
stateful and sequential: callers must feed matches in event-time order.  This
makes it suitable for walk-forward evaluation and prevents a rating from
looking at a future result.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, log, log10, pi, sqrt
from typing import Hashable, Iterable, Mapping, Optional, Sequence


@dataclass(frozen=True)
class RatingMatch:
    """A completed match used to update ratings.

    ``result`` is the probability-scale outcome for ``team_a``: 1.0 for a win,
    0.0 for a loss, and 0.5 for a draw.  A timestamp is optional, but when
    present matches should be supplied in ascending timestamp order.
    """

    team_a: Hashable
    team_b: Hashable
    result: float
    timestamp: Optional[float] = None
    weight: float = 1.0


class EloRatingModel:
    """Time-decayed Elo ratings with conservative handling of new entities.

    The model only accepts game identifiers and outcomes.  It has no market
    price input, so its predictions remain independent of Kalshi/Polymarket.
    """

    def __init__(
        self,
        k_factor: float = 24.0,
        initial_rating: float = 1500.0,
        scale: float = 400.0,
        decay_half_life_days: Optional[float] = None,
        unknown_rating: Optional[float] = None,
    ) -> None:
        if k_factor <= 0 or scale <= 0:
            raise ValueError("k_factor and scale must be positive")
        if decay_half_life_days is not None and decay_half_life_days <= 0:
            raise ValueError("decay_half_life_days must be positive")
        self.k_factor = float(k_factor)
        self.initial_rating = float(initial_rating)
        self.scale = float(scale)
        self.decay_half_life_days = decay_half_life_days
        self.unknown_rating = (
            float(initial_rating) if unknown_rating is None else float(unknown_rating)
        )
        self._ratings: dict[Hashable, float] = {}
        self._last_timestamp: Optional[float] = None

    @property
    def ratings(self) -> Mapping[Hashable, float]:
        """A read-only view (copy) of current ratings."""

        return dict(self._ratings)

    def rating(self, team: Hashable) -> float:
        return self._ratings.get(team, self.unknown_rating)

    def predict(self, team_a: Hashable, team_b: Hashable) -> float:
        """Return the probability that ``team_a`` beats ``team_b``."""

        difference = (self.rating(team_a) - self.rating(team_b)) / self.scale
        # Avoid overflowing 10**x for malformed/extreme state.
        difference = max(-20.0, min(20.0, difference))
        return 1.0 / (1.0 + 10.0 ** (-difference))

    def _time_weight(self, timestamp: Optional[float]) -> float:
        if timestamp is None or self.decay_half_life_days is None:
            return 1.0
        if self._last_timestamp is None:
            return 1.0
        timestamp_value = timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp)
        elapsed_days = max(0.0, (timestamp_value - self._last_timestamp) / 86400.0)
        return 0.5 ** (elapsed_days / self.decay_half_life_days)

    def update(
        self,
        team_a: Hashable,
        team_b: Hashable,
        result: float,
        *,
        timestamp: Optional[float] = None,
        weight: float = 1.0,
    ) -> float:
        """Update ratings and return the pre-update probability.

        The return value is useful for a leakage-safe baseline: record it before
        applying the result.  Inputs are validated to fail closed on bad data.
        """

        if not 0.0 <= float(result) <= 1.0 or not isfinite(float(result)):
            raise ValueError("result must be a finite number in [0, 1]")
        if weight < 0 or not isfinite(float(weight)):
            raise ValueError("weight must be a finite non-negative number")
        probability = self.predict(team_a, team_b)
        effective_k = self.k_factor * float(weight) * self._time_weight(timestamp)
        delta = effective_k * (float(result) - probability)
        self._ratings[team_a] = self.rating(team_a) + delta
        self._ratings[team_b] = self.rating(team_b) - delta
        if timestamp is not None:
            timestamp_value = timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp)
            self._last_timestamp = max(
                timestamp_value,
                self._last_timestamp if self._last_timestamp is not None else timestamp_value,
            )
        return probability

    def fit(self, matches: Iterable[RatingMatch | Mapping[str, object]]) -> "EloRatingModel":
        """Sequentially fit on matches supplied in chronological order.

        Mapping inputs use keys ``team_a``, ``team_b``, ``result`` and optional
        ``timestamp``/``weight``.  Sorting is intentionally not performed: the
        caller owns point-in-time ordering and can detect an ordering bug.
        """

        for match in matches:
            if isinstance(match, RatingMatch):
                self.update(
                    match.team_a,
                    match.team_b,
                    match.result,
                    timestamp=match.timestamp,
                    weight=match.weight,
                )
            else:
                self.update(
                    match["team_a"],
                    match["team_b"],
                    float(match["result"]),
                    timestamp=(
                        None
                        if match.get("timestamp") is None
                        else match["timestamp"].timestamp()
                        if hasattr(match["timestamp"], "timestamp")
                        else float(match["timestamp"])
                    ),
                    weight=float(match.get("weight", 1.0)),
                )
        return self

    def reset(self) -> None:
        """Clear fitted state; useful when starting a new walk-forward fold."""

        self._ratings.clear()
        self._last_timestamp = None


class EloModel(EloRatingModel):
    """Backward-compatible name for the title-neutral Elo baseline."""

    pass


class PlayerRosterRatingModel:
    """Sequential player-strength prior aggregated over confirmed rosters.

    Player ratings are updated only after a completed match is supplied.  A
    lineup is represented by stable player IDs; unknown players remain at the
    pooled initial rating, which prevents an unseen roster from inheriting an
    organization's historical team strength.  The model intentionally accepts
    no market or price input.

    This is an Elo-style roster prior, not a claim that players contribute
    equally in every title.  Title-specific structured models can consume the
    exposed rating difference and unknown-player fractions alongside roles and
    other lawful point-in-time features.
    """

    def __init__(
        self,
        *,
        k_factor: float = 20.0,
        initial_rating: float = 1500.0,
        scale: float = 400.0,
        minimum_roster_size: int = 1,
    ) -> None:
        if k_factor <= 0 or scale <= 0 or minimum_roster_size <= 0:
            raise ValueError("k_factor, scale, and minimum_roster_size must be positive")
        self.k_factor = float(k_factor)
        self.initial_rating = float(initial_rating)
        self.scale = float(scale)
        self.minimum_roster_size = int(minimum_roster_size)
        self._ratings: dict[Hashable, float] = {}
        self._appearances: dict[Hashable, int] = {}
        self._last_timestamp: Optional[float] = None

    @property
    def ratings(self) -> Mapping[Hashable, float]:
        return dict(self._ratings)

    @property
    def appearances(self) -> Mapping[Hashable, int]:
        return dict(self._appearances)

    def _roster(self, players: Sequence[Hashable] | Iterable[Hashable]) -> tuple[Hashable, ...]:
        roster = tuple(players)
        if len(roster) < self.minimum_roster_size:
            raise ValueError("roster is smaller than minimum_roster_size")
        if any(player is None or (isinstance(player, str) and not player.strip()) for player in roster):
            raise ValueError("player IDs must be non-empty")
        if len(set(roster)) != len(roster):
            raise ValueError("roster contains duplicate player IDs")
        return roster

    def player_rating(self, player: Hashable) -> float:
        return self._ratings.get(player, self.initial_rating)

    def roster_rating(self, players: Sequence[Hashable] | Iterable[Hashable]) -> float:
        roster = self._roster(players)
        return sum(self.player_rating(player) for player in roster) / len(roster)

    def unknown_fraction(self, players: Sequence[Hashable] | Iterable[Hashable]) -> float:
        roster = self._roster(players)
        return sum(player not in self._appearances for player in roster) / len(roster)

    def predict(
        self,
        roster_a: Sequence[Hashable] | Iterable[Hashable],
        roster_b: Sequence[Hashable] | Iterable[Hashable],
    ) -> float:
        rating_difference = (self.roster_rating(roster_a) - self.roster_rating(roster_b)) / self.scale
        rating_difference = max(-20.0, min(20.0, rating_difference))
        return 1.0 / (1.0 + 10.0 ** (-rating_difference))

    def features(
        self,
        roster_a: Sequence[Hashable] | Iterable[Hashable],
        roster_b: Sequence[Hashable] | Iterable[Hashable],
    ) -> Mapping[str, float]:
        """Return game-only point-in-time features before an outcome update."""

        players_a = self._roster(roster_a)
        players_b = self._roster(roster_b)
        rating_a = self.roster_rating(players_a)
        rating_b = self.roster_rating(players_b)
        return {
            "player_roster_rating_difference": rating_a - rating_b,
            "team_a_unknown_player_fraction": self.unknown_fraction(players_a),
            "team_b_unknown_player_fraction": self.unknown_fraction(players_b),
        }

    def update(
        self,
        roster_a: Sequence[Hashable] | Iterable[Hashable],
        roster_b: Sequence[Hashable] | Iterable[Hashable],
        result: float,
        *,
        weight: float = 1.0,
        timestamp: Optional[float] = None,
    ) -> float:
        result_value = float(result)
        weight_value = float(weight)
        if not 0.0 <= result_value <= 1.0 or not isfinite(result_value):
            raise ValueError("result must be a finite number in [0, 1]")
        if weight_value < 0 or not isfinite(weight_value):
            raise ValueError("weight must be a finite non-negative number")
        timestamp_value = None
        if timestamp is not None:
            timestamp_value = timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp)
            if not isfinite(timestamp_value):
                raise ValueError("timestamp must be finite")
            if self._last_timestamp is not None and timestamp_value < self._last_timestamp:
                raise ValueError("roster rating updates must be supplied in chronological order")
        players_a = self._roster(roster_a)
        players_b = self._roster(roster_b)
        probability = self.predict(players_a, players_b)
        delta = self.k_factor * weight_value * (result_value - probability)
        for player in players_a:
            self._ratings[player] = self.player_rating(player) + delta
            self._appearances[player] = self._appearances.get(player, 0) + 1
        for player in players_b:
            self._ratings[player] = self.player_rating(player) - delta
            self._appearances[player] = self._appearances.get(player, 0) + 1
        if timestamp_value is not None:
            self._last_timestamp = timestamp_value
        return probability

    def reset(self) -> None:
        self._ratings.clear()
        self._appearances.clear()
        self._last_timestamp = None


class GlickoRatingModel:
    """A dependency-free, sequential Glicko-style rating baseline.

    Glicko keeps a rating deviation (RD) beside each rating.  New or inactive
    teams therefore remain uncertain instead of being forced to the global
    mean.  This implementation uses the original Glicko update equations and
    a conservative inactivity RD inflation; it is intentionally not a market
    model and consumes only teams, outcomes, and event timestamps.
    """

    def __init__(
        self,
        initial_rating: float = 1500.0,
        initial_rd: float = 350.0,
        scale: float = 400.0,
        rd_floor: float = 30.0,
        rd_ceiling: float = 350.0,
        inactivity_days: float = 30.0,
        inactivity_rd_per_period: float = 35.0,
        unknown_rating: Optional[float] = None,
    ) -> None:
        values = (
            initial_rating,
            initial_rd,
            scale,
            rd_floor,
            rd_ceiling,
            inactivity_days,
            inactivity_rd_per_period,
        )
        if not all(isfinite(float(value)) for value in values):
            raise ValueError("Glicko parameters must be finite")
        if scale <= 0 or initial_rd <= 0 or rd_floor <= 0 or rd_ceiling < rd_floor:
            raise ValueError("invalid Glicko rating deviation parameters")
        if inactivity_days <= 0 or inactivity_rd_per_period < 0:
            raise ValueError("invalid inactivity parameters")
        self.initial_rating = float(initial_rating)
        self.initial_rd = min(float(initial_rd), float(rd_ceiling))
        self.scale = float(scale)
        self.rd_floor = float(rd_floor)
        self.rd_ceiling = float(rd_ceiling)
        self.inactivity_days = float(inactivity_days)
        self.inactivity_rd_per_period = float(inactivity_rd_per_period)
        self.unknown_rating = (
            self.initial_rating if unknown_rating is None else float(unknown_rating)
        )
        self._ratings: dict[Hashable, float] = {}
        self._rds: dict[Hashable, float] = {}
        self._last_played: dict[Hashable, float] = {}

    @property
    def ratings(self) -> Mapping[Hashable, float]:
        return dict(self._ratings)

    @property
    def rating_deviations(self) -> Mapping[Hashable, float]:
        return dict(self._rds)

    def rating(self, team: Hashable) -> float:
        return self._ratings.get(team, self.unknown_rating)

    def rd(self, team: Hashable) -> float:
        return self._rds.get(team, self.initial_rd)

    @staticmethod
    def _timestamp_value(timestamp: Optional[float]) -> Optional[float]:
        if timestamp is None:
            return None
        value = timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp)
        if not isfinite(value):
            raise ValueError("timestamp must be finite")
        return value

    def _inflated_rd(self, team: Hashable, timestamp: Optional[float]) -> float:
        current = self.rd(team)
        if timestamp is None or team not in self._last_played:
            return current
        elapsed_days = max(0.0, (timestamp - self._last_played[team]) / 86400.0)
        periods = elapsed_days / self.inactivity_days
        inflated = sqrt(current * current + (self.inactivity_rd_per_period * periods) ** 2)
        return min(self.rd_ceiling, max(self.rd_floor, inflated))

    @staticmethod
    def _g(rd: float, scale: float) -> float:
        q = log(10.0) / scale
        return 1.0 / sqrt(1.0 + 3.0 * q * q * rd * rd / (pi * pi))

    def predict(self, team_a: Hashable, team_b: Hashable, *, timestamp: Optional[float] = None) -> float:
        """Return the pre-match probability that ``team_a`` beats ``team_b``."""

        timestamp_value = self._timestamp_value(timestamp)
        rd_a = self._inflated_rd(team_a, timestamp_value)
        rd_b = self._inflated_rd(team_b, timestamp_value)
        g = self._g(rd_b, self.scale)
        difference = max(-20.0, min(20.0, g * (self.rating(team_a) - self.rating(team_b)) / self.scale))
        return 1.0 / (1.0 + 10.0 ** (-difference))

    def update(
        self,
        team_a: Hashable,
        team_b: Hashable,
        result: float,
        *,
        timestamp: Optional[float] = None,
        weight: float = 1.0,
    ) -> float:
        """Apply one sequential match and return its pre-update probability."""

        result_value = float(result)
        weight_value = float(weight)
        if not 0.0 <= result_value <= 1.0 or not isfinite(result_value):
            raise ValueError("result must be a finite number in [0, 1]")
        if weight_value < 0.0 or not isfinite(weight_value):
            raise ValueError("weight must be a finite non-negative number")
        timestamp_value = self._timestamp_value(timestamp)

        rd_a = self._inflated_rd(team_a, timestamp_value)
        rd_b = self._inflated_rd(team_b, timestamp_value)
        rating_a = self.rating(team_a)
        rating_b = self.rating(team_b)
        g_a = self._g(rd_b, self.scale)
        difference = max(-20.0, min(20.0, g_a * (rating_a - rating_b) / self.scale))
        probability = 1.0 / (1.0 + 10.0 ** (-difference))

        if weight_value > 0.0:
            q = log(10.0) / self.scale
            variance_a = 1.0 / (q * q * g_a * g_a * probability * (1.0 - probability))
            posterior_variance_a = 1.0 / (1.0 / (rd_a * rd_a) + weight_value / variance_a)
            g_b = self._g(rd_a, self.scale)
            probability_b = 1.0 - probability
            variance_b = 1.0 / (q * q * g_b * g_b * probability_b * (1.0 - probability_b))
            posterior_variance_b = 1.0 / (1.0 / (rd_b * rd_b) + weight_value / variance_b)
            delta_a = posterior_variance_a * q * g_a * weight_value * (result_value - probability)
            delta_b = posterior_variance_b * q * g_b * weight_value * ((1.0 - result_value) - probability_b)
            self._ratings[team_a] = rating_a + delta_a
            self._ratings[team_b] = rating_b + delta_b
            self._rds[team_a] = min(self.rd_ceiling, max(self.rd_floor, sqrt(posterior_variance_a)))
            self._rds[team_b] = min(self.rd_ceiling, max(self.rd_floor, sqrt(posterior_variance_b)))
        else:
            self._ratings.setdefault(team_a, rating_a)
            self._ratings.setdefault(team_b, rating_b)
            self._rds.setdefault(team_a, rd_a)
            self._rds.setdefault(team_b, rd_b)

        if timestamp_value is not None:
            self._last_played[team_a] = timestamp_value
            self._last_played[team_b] = timestamp_value
        return probability

    def fit(self, matches: Iterable[RatingMatch | Mapping[str, object]]) -> "GlickoRatingModel":
        for match in matches:
            if isinstance(match, RatingMatch):
                self.update(match.team_a, match.team_b, match.result, timestamp=match.timestamp, weight=match.weight)
            else:
                timestamp = match.get("timestamp")
                self.update(
                    match["team_a"],
                    match["team_b"],
                    float(match["result"]),
                    timestamp=None if timestamp is None else timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp),
                    weight=float(match.get("weight", 1.0)),
                )
        return self

    def reset(self) -> None:
        self._ratings.clear()
        self._rds.clear()
        self._last_played.clear()
