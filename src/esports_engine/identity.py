"""Point-in-time roster identity records with conservative ambiguity handling."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable


class RosterResolutionError(ValueError):
    pass


def _utc(value: datetime, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise RosterResolutionError(f"{field} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class RosterPeriod:
    roster_id: str
    team_id: str
    player_ids: tuple[str, ...]
    valid_from: datetime
    captured_at: datetime
    valid_to: datetime | None = None
    stand_in_ids: tuple[str, ...] = ()
    source_id: str = ""

    def __post_init__(self) -> None:
        if not self.roster_id or not self.team_id or not self.source_id:
            raise RosterResolutionError("roster_id, team_id, and source_id are required")
        players = tuple(str(value).strip() for value in self.player_ids)
        stand_ins = tuple(str(value).strip() for value in self.stand_in_ids)
        if not players or any(not value for value in players):
            raise RosterResolutionError("player_ids must be non-empty")
        if len(set(players)) != len(players):
            raise RosterResolutionError("player_ids contain duplicates")
        if any(value not in players for value in stand_ins):
            raise RosterResolutionError("stand-ins must also appear in player_ids")
        start = _utc(self.valid_from, "valid_from")
        captured = _utc(self.captured_at, "captured_at")
        end = _utc(self.valid_to, "valid_to") if self.valid_to else None
        if end is not None and end <= start:
            raise RosterResolutionError("valid_to must be after valid_from")
        object.__setattr__(self, "player_ids", players)
        object.__setattr__(self, "stand_in_ids", stand_ins)
        object.__setattr__(self, "valid_from", start)
        object.__setattr__(self, "captured_at", captured)
        object.__setattr__(self, "valid_to", end)


class RosterTimeline:
    """Append roster periods and resolve only uniquely known point-in-time state."""

    def __init__(self, periods: Iterable[RosterPeriod] = ()) -> None:
        self._periods: dict[str, RosterPeriod] = {}
        for period in periods:
            self.add(period)

    def add(self, period: RosterPeriod) -> None:
        current = self._periods.get(period.roster_id)
        if current is not None:
            if current == period:
                return
            raise RosterResolutionError(f"conflicting roster_id: {period.roster_id}")
        self._periods[period.roster_id] = period

    def resolve(self, team_id: str, as_of: datetime) -> RosterPeriod:
        point = _utc(as_of, "as_of")
        candidates = [
            period
            for period in self._periods.values()
            if period.team_id == team_id
            and period.captured_at <= point
            and period.valid_from <= point
            and (period.valid_to is None or point < period.valid_to)
        ]
        if not candidates:
            raise RosterResolutionError(f"no known roster for team {team_id} at prediction time")
        if len(candidates) != 1:
            raise RosterResolutionError(f"ambiguous overlapping rosters for team {team_id}")
        return candidates[0]


__all__ = ["RosterPeriod", "RosterResolutionError", "RosterTimeline"]
