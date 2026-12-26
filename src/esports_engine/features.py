"""Point-in-time feature records for bronze/silver/gold transforms."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import exp
from typing import Iterable, Sequence

from .evaluation import assert_point_in_time


@dataclass(frozen=True)
class FeatureObservation:
    name: str
    value: float
    observed_at: datetime
    source_id: str

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.source_id.strip():
            raise ValueError("feature name and source_id are required")
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at must be timezone-aware")


@dataclass(frozen=True)
class PointInTimeFeatureVector:
    match_id: str
    as_of: datetime
    observations: tuple[FeatureObservation, ...]

    def __post_init__(self) -> None:
        if not self.match_id.strip() or self.as_of.tzinfo is None:
            raise ValueError("match_id and timezone-aware as_of are required")
        times = [observation.observed_at.timestamp() for observation in self.observations]
        assert_point_in_time(times, self.as_of.timestamp())

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.observations)

    @property
    def values(self) -> tuple[float, ...]:
        return tuple(float(item.value) for item in self.observations)


def make_matchup_vector(
    match_id: str,
    as_of: datetime,
    *,
    team_rating_diff: float,
    roster_continuity_a: float,
    roster_continuity_b: float,
    patch_age_days: float,
    source_id: str = "derived_game_data",
) -> PointInTimeFeatureVector:
    """Construct a small game-only vector; market fields are not accepted."""
    names = ("team_rating_diff", "roster_continuity_a", "roster_continuity_b", "patch_age_days")
    values = (team_rating_diff, roster_continuity_a, roster_continuity_b, patch_age_days)
    observations = tuple(FeatureObservation(name, value, as_of, source_id) for name, value in zip(names, values))
    return PointInTimeFeatureVector(match_id, as_of, observations)


@dataclass(frozen=True)
class TeamGameObservation:
    """A completed game observation available to a pre-match feature builder."""

    match_id: str
    team_a: str
    team_b: str
    winner: str
    played_at: datetime
    map_name: str = ""
    patch: str = ""
    side_a: str = ""
    roster_a: tuple[str, ...] = ()
    roster_b: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.match_id or not self.team_a or not self.team_b or self.winner not in {self.team_a, self.team_b}:
            raise ValueError("observation has invalid match/team/winner fields")
        if self.played_at.tzinfo is None:
            raise ValueError("played_at must be timezone-aware")


class HistoricalFeatureBuilder:
    """Build recency-, map-, patch-, side-, and roster-aware game features.

    Observations are accepted only in chronological order. ``vector`` uses a
    strict ``played_at < as_of`` filter, so a result at the prediction time or
    after it cannot leak into the feature vector.
    """

    def __init__(self, *, half_life_days: float = 30.0) -> None:
        if half_life_days <= 0:
            raise ValueError("half_life_days must be positive")
        self.half_life_days = float(half_life_days)
        self._history: list[TeamGameObservation] = []

    def add(self, observation: TeamGameObservation) -> None:
        if self._history and observation.played_at < self._history[-1].played_at:
            raise ValueError("observations must be supplied in chronological order")
        self._history.append(observation)

    def _weighted_rate(self, rows: list[TeamGameObservation], team: str, as_of: datetime, *, map_name: str = "", patch: str = "", side: str = "") -> tuple[float, float]:
        weighted_wins = weighted_games = 0.0
        for row in rows:
            if map_name and row.map_name != map_name:
                continue
            if patch and row.patch != patch:
                continue
            is_a = row.team_a == team
            is_b = row.team_b == team
            if not (is_a or is_b):
                continue
            if side:
                # ``side_a`` is stored from the match's first participant.
                # When the requested team was participant B, its historical
                # side is the opposite side of participant A.  Applying the
                # filter in participant-relative terms avoids silently giving
                # every team-B side feature the 0.5 prior.
                observed_side = row.side_a if is_a else (
                    "defense" if row.side_a == "attack" else "attack"
                    if row.side_a == "defense" else row.side_a
                )
                if observed_side != side:
                    continue
            age_days = max(0.0, (as_of - row.played_at).total_seconds() / 86400.0)
            weight = 0.5 ** (age_days / self.half_life_days)
            weighted_games += weight
            weighted_wins += weight * float(row.winner == team)
        # Beta(1,1) smoothing avoids a false certainty for a new team.
        return (weighted_wins + 1.0) / (weighted_games + 2.0), weighted_games

    def vector(
        self,
        match_id: str,
        team_a: str,
        team_b: str,
        as_of: datetime,
        *,
        map_name: str = "",
        patch: str = "",
        side_a: str = "",
        roster_a: tuple[str, ...] = (),
        roster_b: tuple[str, ...] = (),
    ) -> PointInTimeFeatureVector:
        if as_of.tzinfo is None:
            raise ValueError("as_of must be timezone-aware")
        rows = [row for row in self._history if row.played_at < as_of]
        a_form, a_games = self._weighted_rate(rows, team_a, as_of)
        b_form, b_games = self._weighted_rate(rows, team_b, as_of)
        a_map, _ = self._weighted_rate(rows, team_a, as_of, map_name=map_name) if map_name else (0.5, 0.0)
        b_map, _ = self._weighted_rate(rows, team_b, as_of, map_name=map_name) if map_name else (0.5, 0.0)
        a_patch, _ = self._weighted_rate(rows, team_a, as_of, patch=patch) if patch else (0.5, 0.0)
        b_patch, _ = self._weighted_rate(rows, team_b, as_of, patch=patch) if patch else (0.5, 0.0)
        a_side, _ = self._weighted_rate(rows, team_a, as_of, side=side_a) if side_a else (0.5, 0.0)
        b_side, _ = self._weighted_rate(rows, team_b, as_of, side="defense" if side_a == "attack" else "attack") if side_a in {"attack", "defense"} else (0.5, 0.0)
        h2h = [row for row in rows if {row.team_a, row.team_b} == {team_a, team_b}]
        a_h2h, _ = self._weighted_rate(h2h, team_a, as_of)
        last_roster: dict[str, tuple[str, ...]] = {}
        for row in rows:
            last_roster[row.team_a] = row.roster_a
            last_roster[row.team_b] = row.roster_b
        continuity_a = (len(set(roster_a) & set(last_roster.get(team_a, ()))) / len(set(roster_a))) if roster_a else 0.5
        continuity_b = (len(set(roster_b) & set(last_roster.get(team_b, ()))) / len(set(roster_b))) if roster_b else 0.5
        names = ("form_a", "form_b", "form_diff", "map_form_diff", "patch_form_diff", "side_form_diff", "h2h_a", "games_a", "games_b", "roster_continuity_a", "roster_continuity_b")
        values = (a_form, b_form, a_form - b_form, a_map - b_map, a_patch - b_patch, a_side - b_side, a_h2h, a_games, b_games, continuity_a, continuity_b)
        observations = tuple(FeatureObservation(name, float(value), as_of, "derived_game_data") for name, value in zip(names, values))
        return PointInTimeFeatureVector(match_id, as_of, observations)
