"""Provider-neutral daily pre-match slate construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from .schemas import MarketContract
from .alignment import MatchAlignmentError, link_contract_to_fixture
from .structured_data import NormalizedFixture


class SlateValidationError(ValueError):
    """Raised when a slate candidate cannot be represented safely."""


def _utc(value: Any, name: str) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise SlateValidationError(f"{name} must be timezone-aware")
    if result.tzinfo is None:
        raise SlateValidationError(f"{name} must be timezone-aware")
    return result.astimezone(timezone.utc)


@dataclass(frozen=True)
class SlateMatch:
    match_id: str
    title: str
    tournament: str
    team_a_id: str
    team_a_name: str
    team_b_id: str
    team_b_name: str
    scheduled_start: datetime
    match_format: str
    map_context: str
    lineup_status: str
    mapping_confirmed: bool
    captured_at: datetime
    status: str = "ELIGIBLE"
    rejection_reason: str = ""
    contract_ids: tuple[str, ...] = ()
    source_id: str = ""
    source_url: str = ""
    roster_a: tuple[str, ...] = ()
    roster_b: tuple[str, ...] = ()
    patch: str = ""
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.match_id or not self.title or not self.team_a_id or not self.team_b_id:
            raise SlateValidationError("match identity is required")
        if self.team_a_id == self.team_b_id:
            raise SlateValidationError("team identities must be distinct")
        scheduled = _utc(self.scheduled_start, "scheduled_start")
        captured = _utc(self.captured_at, "captured_at")
        if self.lineup_status not in {"CONFIRMED", "UNCERTAIN", "UNCONFIRMED"}:
            raise SlateValidationError("invalid lineup_status")
        if self.status not in {"ELIGIBLE", "REJECTED"}:
            raise SlateValidationError("invalid slate status")
        object.__setattr__(self, "scheduled_start", scheduled)
        object.__setattr__(self, "captured_at", captured)
        object.__setattr__(self, "contract_ids", tuple(str(item) for item in self.contract_ids))
        object.__setattr__(self, "roster_a", tuple(str(item) for item in self.roster_a))
        object.__setattr__(self, "roster_b", tuple(str(item) for item in self.roster_b))
        object.__setattr__(self, "metadata", {str(key): str(value) for key, value in self.metadata.items()})

    @property
    def freshness_hours(self) -> float:
        """Lead time between source capture and scheduled start."""
        return max(0.0, (self.scheduled_start - self.captured_at).total_seconds() / 3600.0)

    def age_hours(self, as_of: datetime) -> float:
        """How old the source capture is at a particular prediction time."""
        return max(0.0, (_utc(as_of, "as_of") - self.captured_at).total_seconds() / 3600.0)


@dataclass(frozen=True)
class DailySlate:
    target_day: date
    generated_at: datetime
    matches: tuple[SlateMatch, ...]

    @property
    def eligible(self) -> tuple[SlateMatch, ...]:
        return tuple(match for match in self.matches if match.status == "ELIGIBLE")

    @property
    def rejected(self) -> tuple[SlateMatch, ...]:
        return tuple(match for match in self.matches if match.status == "REJECTED")


def build_daily_slate(
    candidates: Iterable[Mapping[str, Any] | SlateMatch],
    *,
    target_day: date,
    generated_at: datetime,
    max_freshness_hours: float = 48.0,
) -> DailySlate:
    """Normalize all source candidates for one UTC calendar day.

    Every candidate on the requested day is retained for the dashboard.  A
    candidate is eligible only when its IDs/timestamps/mapping/lineup are
    explicit, it is not canceled, and its source capture is fresh enough.
    """

    generated = _utc(generated_at, "generated_at")
    if max_freshness_hours <= 0:
        raise ValueError("max_freshness_hours must be positive")
    output: list[SlateMatch] = []
    seen: set[str] = set()
    for raw in candidates:
        try:
            if isinstance(raw, SlateMatch):
                candidate = raw
            else:
                scheduled = _utc(raw.get("scheduled_start") or raw.get("start_time"), "scheduled_start")
                captured = _utc(raw.get("captured_at"), "captured_at")
                candidate = SlateMatch(
                    match_id=str(raw.get("match_id") or raw.get("id") or ""),
                    title=str(raw.get("title") or raw.get("game_title") or "").strip(),
                    tournament=str(raw.get("tournament") or "").strip(),
                    team_a_id=str(raw.get("team_a_id") or "").strip(),
                    team_a_name=str(raw.get("team_a_name") or "").strip(),
                    team_b_id=str(raw.get("team_b_id") or "").strip(),
                    team_b_name=str(raw.get("team_b_name") or "").strip(),
                    scheduled_start=scheduled,
                    match_format=str(raw.get("match_format") or raw.get("format") or "").strip(),
                    map_context=str(raw.get("map_context") or raw.get("map_name") or "").strip(),
                    lineup_status=str(raw.get("lineup_status") or "UNCONFIRMED").upper(),
                    mapping_confirmed=bool(raw.get("mapping_confirmed", False)),
                    captured_at=captured,
                    status="ELIGIBLE",
                    contract_ids=tuple(raw.get("contract_ids") or ()),
                    source_id=str(raw.get("source_id") or ""),
                    source_url=str(raw.get("source_url") or ""),
                    roster_a=tuple(raw.get("roster_a") or ()),
                    roster_b=tuple(raw.get("roster_b") or ()),
                    patch=str(raw.get("patch") or ""),
                    metadata=dict(raw.get("metadata") or {}),
                )
            if candidate.match_id in seen:
                continue
            seen.add(candidate.match_id)
            if candidate.scheduled_start.date() != target_day:
                continue
            reason = ""
            status = "ELIGIBLE"
            raw_status = str(raw.get("status", "") if isinstance(raw, Mapping) else "").casefold()
            if raw_status in {"canceled", "cancelled", "postponed"}:
                reason = "canceled or postponed"
            elif candidate.scheduled_start <= generated:
                reason = "match has already started"
            elif not candidate.mapping_confirmed:
                reason = "match-to-contract mapping is unconfirmed"
            elif candidate.lineup_status != "CONFIRMED":
                reason = "lineup is not confirmed"
            elif candidate.captured_at > generated:
                reason = "source capture is from the future"
            elif candidate.age_hours(generated) > max_freshness_hours:
                reason = "features are stale"
            if reason:
                status = "REJECTED"
            output.append(SlateMatch(**{**candidate.__dict__, "status": status, "rejection_reason": reason}))
        except (SlateValidationError, TypeError, ValueError) as exc:
            if isinstance(raw, Mapping):
                try:
                    scheduled = _utc(raw.get("scheduled_start") or raw.get("start_time"), "scheduled_start")
                    if scheduled.date() != target_day:
                        continue
                except Exception:
                    continue
                output.append(SlateMatch(
                    match_id=str(raw.get("match_id") or raw.get("id") or f"invalid-{len(output)}"),
                    title=str(raw.get("title") or raw.get("game_title") or "unknown"),
                    tournament=str(raw.get("tournament") or "unknown"),
                    team_a_id=str(raw.get("team_a_id") or "unknown-a"),
                    team_a_name=str(raw.get("team_a_name") or "unknown"),
                    team_b_id=str(raw.get("team_b_id") or "unknown-b"),
                    team_b_name=str(raw.get("team_b_name") or "unknown"),
                    scheduled_start=scheduled,
                    match_format=str(raw.get("match_format") or ""),
                    map_context=str(raw.get("map_context") or ""),
                    lineup_status="UNCONFIRMED",
                    mapping_confirmed=False,
                    captured_at=generated,
                    status="REJECTED",
                    rejection_reason=str(exc),
                ))
    return DailySlate(target_day=target_day, generated_at=generated, matches=tuple(sorted(output, key=lambda match: match.scheduled_start)))


def contracts_to_daily_candidates(
    contracts: Iterable[MarketContract],
    *,
    target_day: date,
    generated_at: datetime,
) -> tuple[Mapping[str, Any], ...]:
    """Project strict winner contracts into a deduplicated slate candidate set.

    A market contract is not treated as a game-data match. Without a separate
    permitted fixture/roster feed, the candidate is intentionally marked with
    ``mapping_confirmed=False`` and ``UNCONFIRMED`` lineup status so the daily
    slate displays it as rejected instead of fabricating a prediction.
    """

    generated = _utc(generated_at, "generated_at")
    selected: dict[tuple[str, str, str, str, str], MarketContract] = {}
    grouped: dict[tuple[str, str, str, str, str], list[MarketContract]] = {}
    for contract in contracts:
        scheduled = contract.scheduled_time
        if scheduled is None or scheduled.date() != target_day:
            continue
        if not contract.participant_a or not contract.participant_b or not contract.game_title:
            continue
        # Prefer a series-level winner contract over its map legs for the
        # match slate. Map-level markets remain available for quote capture.
        key = (
            contract.venue,
            str(contract.event_id or contract.market_id),
            scheduled.isoformat(),
            contract.participant_a.casefold(),
            contract.participant_b.casefold(),
        )
        grouped.setdefault(key, []).append(contract)
        current = selected.get(key)
        if current is None or (current.map_number is not None and contract.map_number is None):
            selected[key] = contract
    candidates: list[Mapping[str, Any]] = []
    for key, contract in selected.items():
        scheduled = contract.scheduled_time
        captured = contract.captured_at or generated
        candidates.append(
            {
                "match_id": f"{contract.venue}:{contract.event_id or contract.market_id}",
                "title": contract.game_title,
                "tournament": contract.title or "unknown tournament",
                "team_a_id": f"name:{contract.participant_a}",
                "team_a_name": contract.participant_a,
                "team_b_id": f"name:{contract.participant_b}",
                "team_b_name": contract.participant_b,
                "scheduled_start": scheduled,
                "match_format": contract.series_format or "",
                "map_context": "series winner" if contract.map_number is None else f"map {contract.map_number}",
                "lineup_status": "UNCONFIRMED",
                "mapping_confirmed": False,
                "captured_at": captured,
                "status": "open" if contract.status == "open" else contract.status,
                "source_id": contract.venue,
                "source_url": contract.source_url or "",
                "contract_ids": tuple(item.market_id for item in grouped.get(key, (contract,))),
            }
        )
    return tuple(candidates)


def contracts_and_fixtures_to_daily_candidates(
    contracts: Iterable[MarketContract],
    fixtures: Iterable[NormalizedFixture],
    *,
    target_day: date,
    generated_at: datetime,
    max_time_delta_hours: float = 48.0,
) -> tuple[Mapping[str, Any], ...]:
    """Join market contracts to an independent upcoming-fixture feed.

    A failed join remains visible as an explicitly rejected candidate. A
    successful join uses provider-stable team IDs and lineup metadata from the
    fixture; the market question never supplies those game-model features.
    Series/map legs sharing one fixture are deduplicated while retaining every
    linked contract ID for later quote capture.
    """

    generated = _utc(generated_at, "generated_at")
    contract_rows = tuple(contracts)
    fixture_rows = tuple(fixtures)
    selected = contracts_to_daily_candidates(contract_rows, target_day=target_day, generated_at=generated)
    by_id: dict[str, Mapping[str, Any]] = {}
    for candidate in selected:
        market_id = str(candidate.get("match_id", ""))
        matching_contracts = [contract for contract in contract_rows if contract.scheduled_time is not None and contract.scheduled_time.date() == target_day and f"{contract.venue}:{contract.event_id or contract.market_id}" == market_id]
        # The candidate projection is already deduplicated. Resolve against
        # all fixtures, using the first selected contract as the identity key.
        contract = next((item for item in matching_contracts if item.map_number is None), matching_contracts[0] if matching_contracts else None)
        if contract is None:
            by_id[market_id] = candidate
            continue
        try:
            link = link_contract_to_fixture(contract, fixture_rows, max_time_delta_hours=max_time_delta_hours)
            fixture = next(item for item in fixture_rows if item.match_id == link.fixture_id)
        except (MatchAlignmentError, StopIteration):
            by_id[market_id] = candidate
            continue
        fixture_candidate = fixture.as_slate_candidate(contract_ids=tuple(item.market_id for item in matching_contracts))
        fixture_candidate["match_id"] = fixture.match_id
        existing = by_id.get(fixture.match_id)
        if existing is None:
            by_id[fixture.match_id] = fixture_candidate
        else:
            merged = dict(existing)
            merged["contract_ids"] = tuple(dict.fromkeys(tuple(existing.get("contract_ids", ())) + tuple(fixture_candidate.get("contract_ids", ()))))
            by_id[fixture.match_id] = merged
    return tuple(by_id.values())


__all__ = ["DailySlate", "SlateMatch", "SlateValidationError", "build_daily_slate", "contracts_and_fixtures_to_daily_candidates", "contracts_to_daily_candidates"]
