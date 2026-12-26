"""Provider-neutral normalization for permitted structured match feeds.

The normalizers deliberately accept only explicit JSON objects returned by an
approved provider connector.  They do not scrape pages or infer a winner from
the market price.  Invalid identities, timestamps, or outcomes fail closed so
they cannot silently become training labels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from .features import TeamGameObservation
from .schemas import ApiPage


class StructuredDataError(ValueError):
    """Raised when a provider payload cannot be normalized safely."""


@dataclass(frozen=True)
class NormalizationIssue:
    source_id: str
    record_id: str
    detail: str


@dataclass(frozen=True)
class NormalizationBatchResult:
    """Accepted rows plus explicit rejects from a raw page batch."""

    source_id: str
    pages: int
    raw_rows: int
    rows: tuple["NormalizedGameRecord", ...]
    issues: tuple[NormalizationIssue, ...]

    @property
    def normalized_rows(self) -> int:
        return len(self.rows)

    @property
    def acceptance_rate(self) -> float:
        return self.normalized_rows / self.raw_rows if self.raw_rows else 0.0


@dataclass(frozen=True)
class FixtureBatchResult:
    """Normalized upcoming fixtures plus explicit rejected rows."""

    source_id: str
    pages: int
    raw_rows: int
    fixtures: tuple["NormalizedFixture", ...]
    issues: tuple[NormalizationIssue, ...]

    @property
    def normalized_rows(self) -> int:
        return len(self.fixtures)

    @property
    def acceptance_rate(self) -> float:
        return self.normalized_rows / self.raw_rows if self.raw_rows else 0.0


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise StructuredDataError(f"{name} must be an object")
    return value


def _unwrap(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    data = payload.get("data")
    if isinstance(data, Mapping):
        return data
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], Mapping):
        return data[0]
    return payload


def _text(value: Any) -> str:
    if value in (None, ""):
        return ""
    return str(value).strip()


def _id(value: Any) -> str:
    if isinstance(value, Mapping):
        value = value.get("id")
    return _text(value)


def _utc(value: Any, name: str) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        result = datetime.fromtimestamp(value, tz=timezone.utc)
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            result = datetime.fromisoformat(text)
        except ValueError as exc:
            raise StructuredDataError(f"{name} is not ISO-8601") from exc
    else:
        raise StructuredDataError(f"{name} is required")
    if result.tzinfo is None:
        raise StructuredDataError(f"{name} must include a timezone")
    return result.astimezone(timezone.utc)


def _entity(raw: Any, name: str) -> tuple[str, str, Mapping[str, Any]]:
    """Extract a stable provider ID and display name from an entity object."""

    value = _mapping(raw, name)
    nested = value.get("opponent")
    if isinstance(nested, Mapping):
        value = nested
    entity_id = _id(value.get("id"))
    display_name = _text(value.get("name") or value.get("slug"))
    if not entity_id or not display_name:
        raise StructuredDataError(f"{name} requires a stable id and name")
    return entity_id, display_name, value


def _winner_id(value: Any) -> str:
    if isinstance(value, Mapping):
        return _id(value)
    return _text(value)


def _players(raw: Any) -> tuple[str, ...]:
    """Extract IDs only; names are not stable enough for roster joins."""

    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return ()
    ids: list[str] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        nested = item.get("player")
        candidate = nested if isinstance(nested, Mapping) else item
        player_id = _id(candidate.get("id") or candidate.get("account_id"))
        if player_id:
            ids.append(player_id)
    return tuple(dict.fromkeys(ids))


def _entity_players(entity: Mapping[str, Any]) -> tuple[str, ...]:
    for key in ("players", "roster", "expected_roster"):
        players = _players(entity.get(key))
        if players:
            return players
    return ()


def _first_time(*values: Any, name: str) -> datetime:
    for value in values:
        if value not in (None, ""):
            return _utc(value, name)
    raise StructuredDataError(f"{name} is required")


def _optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise StructuredDataError("number_of_games must be an integer") from exc
    if result <= 0:
        raise StructuredDataError("number_of_games must be positive")
    return result


@dataclass(frozen=True)
class NormalizedGameRecord:
    """A provider-neutral, point-in-time game label and its metadata."""

    source_id: str
    title: str
    match_id: str
    game_id: str
    series_id: str | None
    tournament_id: str | None
    team_a_id: str
    team_a_name: str
    team_b_id: str
    team_b_name: str
    winner_id: str
    played_at: datetime
    captured_at: datetime
    map_name: str = ""
    patch: str = ""
    roster_a: tuple[str, ...] = ()
    roster_b: tuple[str, ...] = ()
    match_format: str = ""
    number_of_games: int | None = None
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        required = {
            "source_id": self.source_id,
            "title": self.title,
            "match_id": self.match_id,
            "game_id": self.game_id,
            "team_a_id": self.team_a_id,
            "team_b_id": self.team_b_id,
            "team_a_name": self.team_a_name,
            "team_b_name": self.team_b_name,
            "winner_id": self.winner_id,
        }
        if any(not _text(value) for value in required.values()):
            raise StructuredDataError("normalized game has missing required identity fields")
        if self.team_a_id == self.team_b_id:
            raise StructuredDataError("team identities must be distinct")
        if self.winner_id not in {self.team_a_id, self.team_b_id}:
            raise StructuredDataError("winner_id must match one participant")
        if self.played_at.tzinfo is None or self.captured_at.tzinfo is None:
            raise StructuredDataError("played_at and captured_at must be timezone-aware")
        if self.number_of_games is not None and self.number_of_games <= 0:
            raise StructuredDataError("number_of_games must be positive")
        object.__setattr__(self, "played_at", self.played_at.astimezone(timezone.utc))
        object.__setattr__(self, "captured_at", self.captured_at.astimezone(timezone.utc))
        object.__setattr__(self, "roster_a", tuple(dict.fromkeys(self.roster_a)))
        object.__setattr__(self, "roster_b", tuple(dict.fromkeys(self.roster_b)))
        object.__setattr__(self, "metadata", MappingProxyType({str(k): str(v) for k, v in self.metadata.items()}))

    def as_observation(self, *, use_ids: bool = False) -> TeamGameObservation:
        """Convert to the feature builder's completed-game observation."""

        team_a = self.team_a_id if use_ids else self.team_a_name
        team_b = self.team_b_id if use_ids else self.team_b_name
        winner = self.winner_id if use_ids else (self.team_a_name if self.winner_id == self.team_a_id else self.team_b_name)
        return TeamGameObservation(
            match_id=self.game_id,
            team_a=team_a,
            team_b=team_b,
            winner=winner,
            played_at=self.played_at,
            map_name=self.map_name,
            patch=self.patch,
            roster_a=self.roster_a,
            roster_b=self.roster_b,
        )


@dataclass(frozen=True)
class NormalizedFixture:
    """Independent upcoming fixture used to make a market candidate eligible.

    Unlike :class:`NormalizedGameRecord`, a fixture has no winner and is never
    used as a training label. It is only a point-in-time schedule/entity/
    lineup record from an approved match-data source.
    """

    source_id: str
    title: str
    match_id: str
    series_id: str | None
    tournament_id: str | None
    tournament_name: str
    team_a_id: str
    team_a_name: str
    team_b_id: str
    team_b_name: str
    scheduled_start: datetime
    captured_at: datetime
    lineup_status: str = "UNCONFIRMED"
    roster_a: tuple[str, ...] = ()
    roster_b: tuple[str, ...] = ()
    match_format: str = ""
    map_context: str = ""
    patch: str = ""
    status: str = "scheduled"
    source_url: str = ""
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        required = {
            "source_id": self.source_id,
            "title": self.title,
            "match_id": self.match_id,
            "team_a_id": self.team_a_id,
            "team_b_id": self.team_b_id,
            "team_a_name": self.team_a_name,
            "team_b_name": self.team_b_name,
        }
        if any(not _text(value) for value in required.values()):
            raise StructuredDataError("fixture has missing required identity fields")
        if self.team_a_id == self.team_b_id:
            raise StructuredDataError("fixture team identities must be distinct")
        if self.scheduled_start.tzinfo is None or self.captured_at.tzinfo is None:
            raise StructuredDataError("fixture timestamps must be timezone-aware")
        if self.lineup_status not in {"CONFIRMED", "UNCERTAIN", "UNCONFIRMED"}:
            raise StructuredDataError("fixture lineup_status is invalid")
        if self.status.casefold() in {"canceled", "cancelled", "postponed"}:
            raise StructuredDataError("canceled or postponed fixtures are not eligible")
        object.__setattr__(self, "scheduled_start", self.scheduled_start.astimezone(timezone.utc))
        object.__setattr__(self, "captured_at", self.captured_at.astimezone(timezone.utc))
        object.__setattr__(self, "roster_a", tuple(dict.fromkeys(str(item) for item in self.roster_a if str(item).strip())))
        object.__setattr__(self, "roster_b", tuple(dict.fromkeys(str(item) for item in self.roster_b if str(item).strip())))
        object.__setattr__(self, "metadata", MappingProxyType({str(k): str(v) for k, v in self.metadata.items()}))

    def as_slate_candidate(self, *, contract_ids: Iterable[str] = ()) -> dict[str, Any]:
        """Project the fixture into the daily-slate provider-neutral shape."""

        return {
            "match_id": self.match_id,
            "title": self.title,
            "tournament": self.tournament_name or self.tournament_id or "unknown tournament",
            "team_a_id": self.team_a_id,
            "team_a_name": self.team_a_name,
            "team_b_id": self.team_b_id,
            "team_b_name": self.team_b_name,
            "scheduled_start": self.scheduled_start,
            "match_format": self.match_format,
            "map_context": self.map_context,
            "lineup_status": self.lineup_status,
            "mapping_confirmed": True,
            "captured_at": self.captured_at,
            "status": self.status,
            "source_id": self.source_id,
            "source_url": self.source_url,
            "contract_ids": tuple(str(item) for item in contract_ids),
            "roster_a": self.roster_a,
            "roster_b": self.roster_b,
            "patch": self.patch,
            "metadata": dict(self.metadata),
        }


def normalize_pandascore_fixture(
    payload: Mapping[str, Any],
    captured_at: datetime,
    *,
    source_id: str = "pandascore",
) -> NormalizedFixture:
    """Normalize an upcoming PandaScore fixture without creating a label."""

    captured = _utc(captured_at, "captured_at")
    match = _unwrap(_mapping(payload, "PandaScore fixture"))
    match_id = _id(match.get("id"))
    if not match_id:
        raise StructuredDataError("PandaScore fixture id is required")
    status = _text(match.get("status") or "scheduled").casefold()
    if status in {"canceled", "cancelled", "postponed"}:
        raise StructuredDataError("canceled or postponed fixtures are not eligible")
    opponents = match.get("opponents")
    if not isinstance(opponents, Sequence) or isinstance(opponents, (str, bytes)) or len(opponents) != 2:
        raise StructuredDataError("PandaScore fixture must have exactly two opponents")
    extracted = [_entity(item, "opponent") for item in opponents]
    extracted.sort(key=lambda item: (int(item[2]["position"]) if str(item[2].get("position", "")).isdigit() else 999, item[0]))
    (team_a_id, team_a_name, team_a), (team_b_id, team_b_name, team_b) = extracted
    scheduled = _first_time(match.get("begin_at"), match.get("scheduled_at"), match.get("start_at"), name="PandaScore fixture scheduled time")
    title_obj = match.get("videogame")
    title = _text(title_obj.get("slug") if isinstance(title_obj, Mapping) else title_obj) or "unknown"
    serie = match.get("serie")
    tournament = match.get("tournament")
    series_id = _id(serie) or None
    tournament_id = _id(tournament) or None
    tournament_name = _text(tournament.get("name") if isinstance(tournament, Mapping) else "")
    roster_a, roster_b = _entity_players(team_a), _entity_players(team_b)
    explicit_lineup = _text(match.get("lineup_status")).upper()
    lineup_status = explicit_lineup if explicit_lineup in {"CONFIRMED", "UNCERTAIN", "UNCONFIRMED"} else ("CONFIRMED" if roster_a and roster_b else "UNCONFIRMED")
    number_of_games = _optional_int(match.get("number_of_games"))
    raw_match_type = _text(match.get("match_type"))
    match_format = (f"BO{number_of_games}" if number_of_games in {1, 3, 5} and raw_match_type.casefold() in {"", "best_of", "bo"} else raw_match_type)
    games = match.get("games")
    map_context = ""
    if isinstance(games, Sequence) and not isinstance(games, (str, bytes)):
        maps = []
        for item in games:
            if isinstance(item, Mapping):
                map_obj = item.get("map")
                name = _text(map_obj.get("name") or map_obj.get("slug") if isinstance(map_obj, Mapping) else map_obj)
                if name:
                    maps.append(name)
        map_context = ", ".join(dict.fromkeys(maps))
    return NormalizedFixture(
        source_id=source_id,
        title=title,
        match_id=match_id,
        series_id=series_id,
        tournament_id=tournament_id,
        tournament_name=tournament_name,
        team_a_id=team_a_id,
        team_a_name=team_a_name,
        team_b_id=team_b_id,
        team_b_name=team_b_name,
        scheduled_start=scheduled,
        captured_at=captured,
        lineup_status=lineup_status,
        roster_a=roster_a,
        roster_b=roster_b,
        match_format=match_format,
        map_context=map_context,
        patch=_text(match.get("version") or match.get("patch")),
        status=status,
        source_url=f"https://api.pandascore.co/matches/{match_id}",
        metadata={"complete": _text(match.get("complete")), "raw_status": status},
    )


def normalize_pandascore_match(
    payload: Mapping[str, Any],
    captured_at: datetime,
    *,
    source_id: str = "pandascore",
) -> tuple[NormalizedGameRecord, ...]:
    """Normalize one finished PandaScore match into one row per completed game.

    PandaScore's hierarchy is league → series → tournament → match → game.
    Child-game winners are preferred. A parent winner is used only when there
    is exactly one game, preventing a series winner from leaking into every map.
    """

    captured = _utc(captured_at, "captured_at")
    match = _unwrap(_mapping(payload, "PandaScore match"))
    match_id = _id(match.get("id"))
    if not match_id:
        raise StructuredDataError("PandaScore match id is required")
    status = _text(match.get("status")).casefold()
    if status in {"canceled", "cancelled", "postponed"}:
        raise StructuredDataError("canceled or postponed matches are not labels")
    opponents = match.get("opponents")
    if not isinstance(opponents, Sequence) or isinstance(opponents, (str, bytes)) or len(opponents) != 2:
        raise StructuredDataError("PandaScore match must have exactly two opponents")
    extracted = [_entity(item, "opponent") for item in opponents]
    # The provider's position is authoritative when supplied; otherwise retain
    # the API order and never guess a side from a team name.
    extracted.sort(key=lambda item: (int(item[2]["position"]) if str(item[2].get("position", "")).isdigit() else 999, item[0]))
    (team_a_id, team_a_name, team_a), (team_b_id, team_b_name, team_b) = extracted
    parent_winner = _winner_id(match.get("winner") or match.get("winner_id"))
    games = match.get("games")
    game_rows = list(games) if isinstance(games, Sequence) and not isinstance(games, (str, bytes)) else []
    if not game_rows:
        game_rows = [{}]
    parent_time = _first_time(match.get("begin_at"), match.get("end_at"), match.get("scheduled_at"), name="PandaScore match time")
    title_obj = match.get("videogame")
    title = _text(title_obj.get("slug") if isinstance(title_obj, Mapping) else title_obj) or "unknown"
    series_id = _id(match.get("serie")) or None
    tournament_id = _id(match.get("tournament")) or None
    number_of_games = _optional_int(match.get("number_of_games"))
    match_format = _text(match.get("match_type"))
    rows: list[NormalizedGameRecord] = []
    for index, raw_game in enumerate(game_rows, start=1):
        game = _mapping(raw_game, "PandaScore game")
        game_winner = _winner_id(game.get("winner") or game.get("winner_id"))
        if not game_winner and len(game_rows) == 1:
            game_winner = parent_winner
        if game_winner not in {team_a_id, team_b_id}:
            # Unplayed games and incomplete historical responses are excluded,
            # never imputed from the parent series outcome.
            continue
        game_time = _first_time(game.get("begin_at"), game.get("end_at"), match.get("begin_at"), match.get("end_at"), name="PandaScore game time")
        game_id = _id(game.get("id")) or f"{match_id}:game:{index}"
        map_obj = game.get("map")
        map_name = _text(map_obj.get("name") or map_obj.get("slug") if isinstance(map_obj, Mapping) else map_obj)
        patch = _text(game.get("version") or game.get("patch") or match.get("version") or match.get("patch"))
        rows.append(
            NormalizedGameRecord(
                source_id=source_id,
                title=title,
                match_id=match_id,
                game_id=game_id,
                series_id=series_id,
                tournament_id=tournament_id,
                team_a_id=team_a_id,
                team_a_name=team_a_name,
                team_b_id=team_b_id,
                team_b_name=team_b_name,
                winner_id=game_winner,
                played_at=game_time,
                captured_at=captured,
                map_name=map_name,
                patch=patch,
                roster_a=_entity_players(team_a),
                roster_b=_entity_players(team_b),
                match_format=match_format,
                number_of_games=number_of_games,
                metadata={"status": status, "complete": _text(game.get("complete") or match.get("complete"))},
            )
        )
    if not rows:
        raise StructuredDataError("PandaScore match contains no completed game winner")
    return tuple(rows)


def normalize_opendota_match(
    payload: Mapping[str, Any],
    captured_at: datetime,
    *,
    source_id: str = "opendota",
) -> NormalizedGameRecord:
    """Normalize an OpenDota professional/full-match object."""

    captured = _utc(captured_at, "captured_at")
    match = _unwrap(_mapping(payload, "OpenDota match"))
    match_id = _id(match.get("match_id"))
    radiant_id = _id(match.get("radiant_team_id"))
    dire_id = _id(match.get("dire_team_id"))
    if not match_id or not radiant_id or not dire_id:
        raise StructuredDataError("OpenDota match_id and both stable team IDs are required")
    if radiant_id == dire_id:
        raise StructuredDataError("OpenDota teams must be distinct")
    radiant_win = match.get("radiant_win")
    if not isinstance(radiant_win, bool):
        raise StructuredDataError("OpenDota radiant_win must be boolean")
    played_at = _utc(match.get("start_time"), "OpenDota start_time")
    players = match.get("players")
    roster_a: list[str] = []
    roster_b: list[str] = []
    if isinstance(players, Sequence) and not isinstance(players, (str, bytes)):
        for raw_player in players:
            if not isinstance(raw_player, Mapping):
                continue
            player_id = _id(raw_player.get("account_id") or raw_player.get("player_id"))
            slot = raw_player.get("player_slot")
            if not player_id:
                continue
            try:
                (roster_a if int(slot) < 128 else roster_b).append(player_id)
            except (TypeError, ValueError):
                continue
    league_id = _id(match.get("leagueid")) or None
    series_id = _id(match.get("series_id")) or None
    # OpenDota exposes the game version as ``version`` on proMatches rows;
    # detailed match payloads may instead provide ``patch``. Preserve either
    # value, but do not invent a semantic patch number when neither exists.
    patch = _text(match.get("patch") or match.get("version"))
    return NormalizedGameRecord(
        source_id=source_id,
        title="dota2",
        match_id=match_id,
        game_id=match_id,
        series_id=series_id,
        tournament_id=league_id,
        team_a_id=radiant_id,
        team_a_name=_text(match.get("radiant_name")) or f"team:{radiant_id}",
        team_b_id=dire_id,
        team_b_name=_text(match.get("dire_name")) or f"team:{dire_id}",
        winner_id=radiant_id if radiant_win else dire_id,
        played_at=played_at,
        captured_at=captured,
        patch=patch,
        roster_a=tuple(dict.fromkeys(roster_a)),
        roster_b=tuple(dict.fromkeys(roster_b)),
        match_format="",
        metadata={
            "league_name": _text(match.get("league_name")),
            "series_type": _text(match.get("series_type")),
            "duration": _text(match.get("duration")),
        },
    )


def _page_rows(page: ApiPage, keys: tuple[str, ...]) -> list[Mapping[str, Any]]:
    for key in keys:
        value = page.payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, Mapping)]
    return []


def normalize_opendota_pages(
    pages: Iterable[ApiPage],
    *,
    source_id: str = "opendota",
) -> NormalizationBatchResult:
    """Normalize raw OpenDota pages while preserving every rejection reason."""

    normalized: list[NormalizedGameRecord] = []
    issues: list[NormalizationIssue] = []
    page_count = raw_count = 0
    for page in pages:
        page_count += 1
        rows = _page_rows(page, ("data", "matches"))
        raw_count += len(rows)
        for row in rows:
            record_id = _text(row.get("match_id")) or "unknown"
            try:
                normalized.append(normalize_opendota_match(row, page.captured_at, source_id=source_id))
            except StructuredDataError as exc:
                issues.append(NormalizationIssue(source_id, record_id, str(exc)))
    return NormalizationBatchResult(source_id, page_count, raw_count, tuple(normalized), tuple(issues))


def normalize_pandascore_pages(
    pages: Iterable[ApiPage],
    *,
    source_id: str = "pandascore",
) -> NormalizationBatchResult:
    """Normalize raw PandaScore pages and retain one issue per bad match."""

    normalized: list[NormalizedGameRecord] = []
    issues: list[NormalizationIssue] = []
    page_count = raw_count = 0
    for page in pages:
        page_count += 1
        rows = _page_rows(page, ("data", "matches"))
        raw_count += len(rows)
        for row in rows:
            record_id = _text(row.get("id")) or "unknown"
            try:
                normalized.extend(normalize_pandascore_match(row, page.captured_at, source_id=source_id))
            except StructuredDataError as exc:
                issues.append(NormalizationIssue(source_id, record_id, str(exc)))
    return NormalizationBatchResult(source_id, page_count, raw_count, tuple(normalized), tuple(issues))


def normalize_pandascore_fixture_pages(
    pages: Iterable[ApiPage],
    *,
    source_id: str = "pandascore",
) -> FixtureBatchResult:
    """Normalize upcoming PandaScore pages without deriving any winners."""

    fixtures: list[NormalizedFixture] = []
    issues: list[NormalizationIssue] = []
    page_count = raw_count = 0
    for page in pages:
        page_count += 1
        rows = _page_rows(page, ("data", "matches"))
        raw_count += len(rows)
        for row in rows:
            record_id = _text(row.get("id")) or "unknown"
            try:
                fixtures.append(normalize_pandascore_fixture(row, page.captured_at, source_id=source_id))
            except StructuredDataError as exc:
                issues.append(NormalizationIssue(source_id, record_id, str(exc)))
    return FixtureBatchResult(source_id, page_count, raw_count, tuple(fixtures), tuple(issues))


__all__ = [
    "NormalizationBatchResult",
    "NormalizationIssue",
    "FixtureBatchResult",
    "NormalizedGameRecord",
    "NormalizedFixture",
    "StructuredDataError",
    "normalize_opendota_match",
    "normalize_opendota_pages",
    "normalize_pandascore_fixture",
    "normalize_pandascore_fixture_pages",
    "normalize_pandascore_match",
    "normalize_pandascore_pages",
]
