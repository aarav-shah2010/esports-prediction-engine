"""Fail-closed joins between prediction-market contracts and match feeds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from .contracts import ContractResolutionError
from .entities import EntityResolutionError, EntityResolver, normalize_alias
from .schemas import MarketContract
from .structured_data import NormalizedFixture, NormalizedGameRecord


class MatchAlignmentError(ValueError):
    pass


@dataclass(frozen=True)
class MarketMatchLink:
    market_id: str
    match_id: str
    game_id: str
    participant_a: str
    participant_b: str
    time_delta_hours: float


@dataclass(frozen=True)
class MarketFixtureLink:
    """Unique contract-to-upcoming-fixture link before a winner exists."""

    market_id: str
    fixture_id: str
    participant_a: str
    participant_b: str
    time_delta_hours: float


def _game_key(value: str) -> str:
    lowered = value.casefold().replace("csgo", "cs2").replace("leagueoflegends", "lol")
    return normalize_alias(lowered)


def link_contract_to_match(
    contract: MarketContract,
    matches: Iterable[NormalizedGameRecord],
    *,
    max_time_delta_hours: float = 48.0,
    entity_resolver: EntityResolver | None = None,
) -> MarketMatchLink:
    """Link exactly one contract to a structured game record.

    Participant order is treated as irrelevant for identity, while the
    contract's participant order remains available in the returned link. A
    scheduled-time join is required; if two candidates remain equally valid,
    the function rejects the mapping instead of guessing.
    """

    if max_time_delta_hours <= 0:
        raise ValueError("max_time_delta_hours must be positive")
    if not contract.participant_a or not contract.participant_b:
        raise MatchAlignmentError("contract lacks resolved participants")
    if not contract.game_title:
        raise MatchAlignmentError("contract lacks a game title")
    reference = contract.scheduled_time or contract.close_time or contract.open_time
    if reference is None or reference.tzinfo is None:
        raise MatchAlignmentError("contract lacks a timezone-aware scheduled/close time")
    wanted_participants = _participants(contract.participant_a, contract.participant_b, entity_resolver)
    wanted_game = _game_key(contract.game_title)
    candidates: list[tuple[float, NormalizedGameRecord]] = []
    for match in matches:
        if _game_key(match.title) != wanted_game:
            continue
        if _participants(match.team_a_name, match.team_b_name, entity_resolver) != wanted_participants:
            continue
        delta = abs((match.played_at - reference).total_seconds()) / 3600.0
        if delta <= max_time_delta_hours:
            candidates.append((delta, match))
    if not candidates:
        raise MatchAlignmentError("no structured match satisfies participant/title/time constraints")
    candidates.sort(key=lambda item: (item[0], item[1].game_id))
    if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) < 1e-9:
        raise MatchAlignmentError("multiple equally close structured matches remain")
    match = candidates[0][1]
    return MarketMatchLink(contract.market_id, match.match_id, match.game_id, contract.participant_a, contract.participant_b, candidates[0][0])


def link_contract_to_fixture(
    contract: MarketContract,
    fixtures: Iterable[NormalizedFixture],
    *,
    max_time_delta_hours: float = 48.0,
    entity_resolver: EntityResolver | None = None,
) -> MarketFixtureLink:
    """Link a market to exactly one independent upcoming fixture."""

    if max_time_delta_hours <= 0:
        raise ValueError("max_time_delta_hours must be positive")
    if not contract.participant_a or not contract.participant_b or not contract.game_title:
        raise MatchAlignmentError("contract lacks resolved participants/title")
    reference = contract.scheduled_time or contract.close_time or contract.open_time
    if reference is None or reference.tzinfo is None:
        raise MatchAlignmentError("contract lacks a timezone-aware scheduled/close time")
    wanted_participants = _participants(contract.participant_a, contract.participant_b, entity_resolver)
    wanted_game = _game_key(contract.game_title)
    candidates: list[tuple[float, NormalizedFixture]] = []
    for fixture in fixtures:
        if _game_key(fixture.title) != wanted_game:
            continue
        if _participants(fixture.team_a_name, fixture.team_b_name, entity_resolver) != wanted_participants:
            continue
        delta = abs((fixture.scheduled_start - reference).total_seconds()) / 3600.0
        if delta <= max_time_delta_hours:
            candidates.append((delta, fixture))
    if not candidates:
        raise MatchAlignmentError("no independent fixture satisfies participant/title/time constraints")
    candidates.sort(key=lambda item: (item[0], item[1].match_id))
    if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) < 1e-9:
        raise MatchAlignmentError("multiple equally close fixtures remain")
    fixture = candidates[0][1]
    return MarketFixtureLink(contract.market_id, fixture.match_id, contract.participant_a, contract.participant_b, candidates[0][0])


def _participants(team_a: str, team_b: str, resolver: EntityResolver | None) -> set[str]:
    if resolver is None:
        return {normalize_alias(team_a), normalize_alias(team_b)}
    try:
        return {resolver.resolve_kind(team_a, "team").entity_id, resolver.resolve_kind(team_b, "team").entity_id}
    except EntityResolutionError as exc:
        raise MatchAlignmentError(f"participant identity is unresolved: {exc}") from exc


__all__ = ["MarketFixtureLink", "MarketMatchLink", "MatchAlignmentError", "link_contract_to_fixture", "link_contract_to_match"]
