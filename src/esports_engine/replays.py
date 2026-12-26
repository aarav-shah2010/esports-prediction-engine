"""Provider-neutral boundary for lawfully obtained esports replay exports.

This module does not download replays.  Callers must supply bytes obtained from
an approved source and an explicit provenance record.  Parsed replay results
are completed-game history: their source capture time is retained so the
point-in-time feature pipeline can exclude replays learned after a prediction.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Protocol

from .structured_data import NormalizedGameRecord, StructuredDataError


class ReplayError(ValueError):
    """Raised when replay provenance or parsed content is unsafe/invalid."""


def _utc(value: datetime, name: str) -> datetime:
    if value.tzinfo is None:
        raise ReplayError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _required(value: str, name: str) -> str:
    cleaned = str(value).strip()
    if not cleaned:
        raise ReplayError(f"{name} is required")
    return cleaned


@dataclass(frozen=True)
class ReplayProvenance:
    source_id: str
    source_url: str
    captured_at: datetime
    license_status: str
    permitted_use: str
    retention_rules: str = ""

    def __post_init__(self) -> None:
        for name in ("source_id", "source_url", "license_status", "permitted_use"):
            object.__setattr__(self, name, _required(getattr(self, name), name))
        object.__setattr__(self, "captured_at", _utc(self.captured_at, "captured_at"))
        if self.license_status.casefold() not in {"approved", "licensed", "public-domain", "permitted"}:
            raise ReplayError("replay source is not approved for ingestion")


@dataclass(frozen=True)
class ParsedReplay:
    title: str
    match_id: str
    game_id: str
    series_id: str | None
    tournament_id: str | None
    tournament_stage: str
    team_a_id: str
    team_a_name: str
    team_b_id: str
    team_b_name: str
    winner_id: str
    played_at: datetime
    map_name: str = ""
    side_a: str = ""
    side_b: str = ""
    patch: str = ""
    roster_a: tuple[str, ...] = ()
    roster_b: tuple[str, ...] = ()
    roles: Mapping[str, str] = field(default_factory=dict)
    draft: tuple[str, ...] = ()
    match_format: str = ""

    def __post_init__(self) -> None:
        for name in ("title", "match_id", "game_id", "team_a_id", "team_a_name", "team_b_id", "team_b_name", "winner_id"):
            object.__setattr__(self, name, _required(getattr(self, name), name))
        object.__setattr__(self, "played_at", _utc(self.played_at, "played_at"))
        object.__setattr__(self, "roster_a", tuple(dict.fromkeys(map(str, self.roster_a))))
        object.__setattr__(self, "roster_b", tuple(dict.fromkeys(map(str, self.roster_b))))
        object.__setattr__(self, "draft", tuple(map(str, self.draft)))
        object.__setattr__(self, "roles", MappingProxyType({str(key): str(value) for key, value in self.roles.items()}))
        if self.team_a_id == self.team_b_id or self.winner_id not in {self.team_a_id, self.team_b_id}:
            raise ReplayError("replay participant/winner identities are inconsistent")


class ReplayParser(Protocol):
    """Adapter contract for a title/provider-specific legal replay parser."""

    parser_name: str
    parser_version: str

    def parse(self, payload: bytes) -> ParsedReplay: ...


@dataclass(frozen=True)
class ArchivedReplay:
    replay_sha256: str
    raw_path: str
    parser_name: str
    parser_version: str
    provenance: ReplayProvenance
    parsed: ParsedReplay

    def to_game_record(self) -> NormalizedGameRecord:
        metadata = {
            "replay_sha256": self.replay_sha256,
            "raw_replay_path": self.raw_path,
            "parser_name": self.parser_name,
            "parser_version": self.parser_version,
            "source_url": self.provenance.source_url,
            "license_status": self.provenance.license_status,
            "permitted_use": self.provenance.permitted_use,
            "retention_rules": self.provenance.retention_rules,
            "tournament_stage": self.parsed.tournament_stage,
            "side_a": self.parsed.side_a,
            "side_b": self.parsed.side_b,
            "roles_json": json.dumps(dict(self.parsed.roles), sort_keys=True),
            "draft_json": json.dumps(self.parsed.draft),
        }
        try:
            return NormalizedGameRecord(
                source_id=self.provenance.source_id,
                title=self.parsed.title,
                match_id=self.parsed.match_id,
                game_id=self.parsed.game_id,
                series_id=self.parsed.series_id,
                tournament_id=self.parsed.tournament_id,
                team_a_id=self.parsed.team_a_id,
                team_a_name=self.parsed.team_a_name,
                team_b_id=self.parsed.team_b_id,
                team_b_name=self.parsed.team_b_name,
                winner_id=self.parsed.winner_id,
                played_at=self.parsed.played_at,
                captured_at=self.provenance.captured_at,
                map_name=self.parsed.map_name,
                patch=self.parsed.patch,
                roster_a=self.parsed.roster_a,
                roster_b=self.parsed.roster_b,
                match_format=self.parsed.match_format,
                metadata=metadata,
            )
        except StructuredDataError as exc:
            raise ReplayError(str(exc)) from exc


class ReplayArchive:
    """Content-addressed, append-only raw replay archive plus parser manifest."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.raw_root = self.root / "raw"
        self.manifest_path = self.root / "manifest.jsonl"

    def ingest(self, payload: bytes, parser: ReplayParser, provenance: ReplayProvenance) -> ArchivedReplay:
        if not payload:
            raise ReplayError("replay payload is empty")
        parser_name = _required(parser.parser_name, "parser_name")
        parser_version = _required(parser.parser_version, "parser_version")
        parsed = parser.parse(payload)
        if not isinstance(parsed, ParsedReplay):
            raise ReplayError("parser must return ParsedReplay")
        if provenance.captured_at < parsed.played_at:
            raise ReplayError("completed replay cannot be captured before the game was played")
        digest = hashlib.sha256(payload).hexdigest()
        self.raw_root.mkdir(parents=True, exist_ok=True)
        raw_path = self.raw_root / f"{digest}.replay"
        try:
            with raw_path.open("xb") as handle:
                handle.write(payload)
        except FileExistsError:
            if raw_path.read_bytes() != payload:
                raise ReplayError("content-addressed replay hash collision")
        archived = ArchivedReplay(digest, str(raw_path), parser_name, parser_version, provenance, parsed)
        parsed_row = {
            "title": parsed.title, "match_id": parsed.match_id, "game_id": parsed.game_id,
            "series_id": parsed.series_id, "tournament_id": parsed.tournament_id,
            "tournament_stage": parsed.tournament_stage, "team_a_id": parsed.team_a_id,
            "team_a_name": parsed.team_a_name, "team_b_id": parsed.team_b_id,
            "team_b_name": parsed.team_b_name, "winner_id": parsed.winner_id,
            "played_at": parsed.played_at.isoformat(), "map_name": parsed.map_name,
            "side_a": parsed.side_a, "side_b": parsed.side_b, "patch": parsed.patch,
            "roster_a": list(parsed.roster_a), "roster_b": list(parsed.roster_b),
            "roles": dict(parsed.roles), "draft": list(parsed.draft),
            "match_format": parsed.match_format,
        }
        row = {
            "replay_sha256": digest,
            "raw_path": str(raw_path),
            "parser_name": parser_name,
            "parser_version": parser_version,
            "provenance": {**asdict(provenance), "captured_at": provenance.captured_at.isoformat()},
            "parsed": parsed_row,
        }
        existing = [] if not self.manifest_path.exists() else [json.loads(line) for line in self.manifest_path.read_text().splitlines() if line.strip()]
        same = [item for item in existing if item["replay_sha256"] == digest and item["parser_name"] == parser_name and item["parser_version"] == parser_version]
        if same and json.dumps(same[0], sort_keys=True) != json.dumps(row, sort_keys=True, default=list):
            raise ReplayError("conflicting replay manifest entry")
        if not same:
            with self.manifest_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
        return archived


__all__ = ["ArchivedReplay", "ParsedReplay", "ReplayArchive", "ReplayError", "ReplayParser", "ReplayProvenance"]
