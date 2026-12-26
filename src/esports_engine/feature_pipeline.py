"""Point-in-time silver-to-gold feature orchestration.

This module is deliberately independent of market data.  It joins an
independently normalized upcoming fixture to completed game records, filters
both by event time and source-capture time, and produces the immutable feature
snapshot consumed by :class:`PreMatchForecaster`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional

from .features import HistoricalFeatureBuilder
from .models import validate_game_features
from .structured_data import NormalizedFixture, NormalizedGameRecord


class FeaturePipelineError(ValueError):
    """Raised when a point-in-time feature bundle cannot be built safely."""


@dataclass(frozen=True)
class FeatureBundle:
    """Immutable gold features and provenance for one frozen prediction."""

    match_id: str
    as_of: datetime
    feature_snapshot: Mapping[str, float]
    feature_timestamps: tuple[datetime, ...]
    source_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not str(self.match_id).strip():
            raise FeaturePipelineError("match_id is required")
        if self.as_of.tzinfo is None:
            raise FeaturePipelineError("as_of must be timezone-aware")
        as_of = self.as_of.astimezone(timezone.utc)
        timestamps: list[datetime] = []
        for value in self.feature_timestamps:
            if value.tzinfo is None:
                raise FeaturePipelineError("feature timestamps must be timezone-aware")
            normalized = value.astimezone(timezone.utc)
            if normalized > as_of:
                raise FeaturePipelineError("future feature timestamp detected")
            timestamps.append(normalized)
        snapshot = {str(name): float(value) for name, value in self.feature_snapshot.items()}
        validate_game_features(tuple(snapshot), allow_names_without_schema=False)
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "feature_snapshot", MappingProxyType(snapshot))
        object.__setattr__(self, "feature_timestamps", tuple(sorted(set(timestamps))))
        object.__setattr__(self, "source_ids", tuple(dict.fromkeys(str(item) for item in self.source_ids if str(item).strip())))

    def as_dict(self) -> dict[str, Any]:
        return {
            "match_id": self.match_id,
            "as_of": self.as_of.isoformat(),
            "feature_snapshot": dict(self.feature_snapshot),
            "feature_timestamps": [value.isoformat() for value in self.feature_timestamps],
            "source_ids": list(self.source_ids),
        }


@dataclass(frozen=True)
class GoldFeatureRecord:
    """A persisted, reproducible gold snapshot with match context."""

    feature_id: str
    title: str
    tournament: str
    scheduled_start: datetime
    bundle: FeatureBundle

    def __post_init__(self) -> None:
        if not self.feature_id.strip() or not self.title.strip() or not self.tournament.strip():
            raise FeaturePipelineError("feature_id, title, and tournament are required")
        if self.scheduled_start.tzinfo is None:
            raise FeaturePipelineError("scheduled_start must be timezone-aware")
        if self.bundle.as_of >= self.scheduled_start.astimezone(timezone.utc):
            raise FeaturePipelineError("gold feature snapshot must precede scheduled_start")
        object.__setattr__(self, "scheduled_start", self.scheduled_start.astimezone(timezone.utc))

    def as_dict(self) -> dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "title": self.title,
            "tournament": self.tournament,
            "scheduled_start": self.scheduled_start.isoformat(),
            "bundle": self.bundle.as_dict(),
        }


class GoldFeatureStore:
    """Append-only JSONL gold layer for point-in-time feature snapshots."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def append(
        self,
        bundle: FeatureBundle,
        *,
        title: str,
        tournament: str,
        scheduled_start: datetime,
        feature_id: str | None = None,
    ) -> bool:
        record = GoldFeatureRecord(
            feature_id=feature_id or f"{bundle.match_id}:{bundle.as_of.isoformat()}",
            title=title,
            tournament=tournament,
            scheduled_start=scheduled_start,
            bundle=bundle,
        )
        payload = {"event_type": "FEATURE_SNAPSHOT", "record": record.as_dict()}
        existing = [event for event in self._events() if event.get("event_type") == "FEATURE_SNAPSHOT" and event.get("record", {}).get("feature_id") == record.feature_id]
        if existing:
            if existing[-1] == payload:
                return False
            raise ValueError(f"feature_id already exists with different content: {record.feature_id}")
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
        return True

    def records(self) -> tuple[GoldFeatureRecord, ...]:
        output: list[GoldFeatureRecord] = []
        for event in self._events():
            if event.get("event_type") != "FEATURE_SNAPSHOT":
                continue
            raw = event["record"]
            bundle = raw["bundle"]
            output.append(
                GoldFeatureRecord(
                    feature_id=str(raw["feature_id"]),
                    title=str(raw["title"]),
                    tournament=str(raw["tournament"]),
                    scheduled_start=datetime.fromisoformat(str(raw["scheduled_start"]).replace("Z", "+00:00")),
                    bundle=FeatureBundle(
                        match_id=str(bundle["match_id"]),
                        as_of=datetime.fromisoformat(str(bundle["as_of"]).replace("Z", "+00:00")),
                        feature_snapshot=bundle["feature_snapshot"],
                        feature_timestamps=tuple(datetime.fromisoformat(str(value).replace("Z", "+00:00")) for value in bundle.get("feature_timestamps", ())),
                        source_ids=tuple(bundle.get("source_ids", ())),
                    ),
                )
            )
        return tuple(output)


def _title_key(value: str) -> str:
    normalized = "_".join(str(value).strip().casefold().replace("&", "and").replace("-", " ").split())
    aliases = {
        "cs_go": "cs2",
        "counter_strike_2": "cs2",
        "counterstrike_2": "cs2",
        "dota_2": "dota2",
        "lol": "league_of_legends",
        "league": "league_of_legends",
        "league_of_legends": "league_of_legends",
        "val": "valorant",
    }
    return aliases.get(normalized, normalized)


def _first_map(map_context: str) -> str:
    value = str(map_context or "").strip()
    if not value or value.casefold() in {"series winner", "series", "unknown", "tbd"}:
        return ""
    if "," in value:
        return ""
    return value


def _best_of(match_format: str) -> float:
    value = str(match_format or "").upper().replace(" ", "")
    for marker in ("BO", "BESTOF"):
        if marker in value:
            suffix = value.split(marker, 1)[1]
            digits = "".join(character for character in suffix if character.isdigit())
            if digits:
                return float(int(digits))
    return 1.0


@dataclass
class PointInTimeFeaturePipeline:
    """Build game-only features from captured historical records.

    Records are retained as normalized silver rows.  ``build`` creates a
    fresh historical builder from rows whose result *and source capture* were
    known before ``as_of``.  This two-clock filter prevents a late backfill of
    an old result from leaking into an earlier paper decision.
    """

    half_life_days: float = 30.0

    FEATURE_NAMES = (
        "form_a",
        "form_b",
        "form_diff",
        "map_form_diff",
        "patch_form_diff",
        "side_form_diff",
        "h2h_a",
        "games_a",
        "games_b",
        "roster_continuity_a",
        "roster_continuity_b",
        "rest_days_a",
        "rest_days_b",
        "schedule_density_7d_a",
        "schedule_density_7d_b",
        "format_best_of",
        "patch_known",
        "roster_size_a",
        "roster_size_b",
    )

    def __post_init__(self) -> None:
        if self.half_life_days <= 0:
            raise FeaturePipelineError("half_life_days must be positive")
        validate_game_features(self.FEATURE_NAMES, allow_names_without_schema=False)
        self._records: list[NormalizedGameRecord] = []

    def add_record(self, record: NormalizedGameRecord) -> None:
        if not isinstance(record, NormalizedGameRecord):
            raise TypeError("record must be a NormalizedGameRecord")
        if record.played_at.tzinfo is None or record.captured_at.tzinfo is None:
            raise FeaturePipelineError("record timestamps must be timezone-aware")
        self._records.append(record)

    def add_records(self, records: Iterable[NormalizedGameRecord]) -> None:
        for record in records:
            self.add_record(record)

    def _eligible_records(self, fixture: NormalizedFixture, as_of: datetime) -> tuple[NormalizedGameRecord, ...]:
        title = _title_key(fixture.title)
        rows = [
            record
            for record in self._records
            if _title_key(record.title) == title
            and record.played_at < as_of
            and record.captured_at <= as_of
        ]
        return tuple(sorted(rows, key=lambda row: (row.played_at, row.captured_at, row.game_id)))

    @staticmethod
    def _team_times(rows: Iterable[NormalizedGameRecord], team_id: str) -> tuple[datetime, ...]:
        values: list[datetime] = []
        for row in rows:
            if team_id in {row.team_a_id, row.team_b_id}:
                values.append(row.played_at)
        return tuple(values)

    @staticmethod
    def _rest_days(times: tuple[datetime, ...], as_of: datetime) -> float:
        if not times:
            # A new team has no observed rest history; retain a neutral capped
            # value rather than inventing an extreme advantage.
            return 30.0
        return min(30.0, max(0.0, (as_of - max(times)).total_seconds() / 86400.0))

    @staticmethod
    def _density_7d(times: tuple[datetime, ...], as_of: datetime) -> float:
        cutoff = as_of - timedelta(days=7)
        return float(sum(cutoff <= value < as_of for value in times))

    def build(self, fixture: NormalizedFixture, as_of: datetime) -> FeatureBundle:
        if not isinstance(fixture, NormalizedFixture):
            raise TypeError("fixture must be a NormalizedFixture")
        if as_of.tzinfo is None:
            raise FeaturePipelineError("as_of must be timezone-aware")
        prediction_time = as_of.astimezone(timezone.utc)
        if fixture.scheduled_start <= prediction_time:
            raise FeaturePipelineError("fixture must be scheduled after prediction time")
        if fixture.captured_at > prediction_time:
            raise FeaturePipelineError("fixture/source capture is from the future")
        rows = self._eligible_records(fixture, prediction_time)
        builder = HistoricalFeatureBuilder(half_life_days=self.half_life_days)
        for record in rows:
            # Stable provider IDs are the join key; display names may change.
            builder.add(record.as_observation(use_ids=True))
        map_name = _first_map(fixture.map_context)
        vector = builder.vector(
            fixture.match_id,
            fixture.team_a_id,
            fixture.team_b_id,
            prediction_time,
            map_name=map_name,
            patch=fixture.patch,
            roster_a=fixture.roster_a,
            roster_b=fixture.roster_b,
        )
        base = dict(zip(vector.names, vector.values))
        times_a = self._team_times(rows, fixture.team_a_id)
        times_b = self._team_times(rows, fixture.team_b_id)
        base.update(
            {
                "rest_days_a": self._rest_days(times_a, prediction_time),
                "rest_days_b": self._rest_days(times_b, prediction_time),
                "schedule_density_7d_a": self._density_7d(times_a, prediction_time),
                "schedule_density_7d_b": self._density_7d(times_b, prediction_time),
                "format_best_of": _best_of(fixture.match_format),
                "patch_known": 1.0 if fixture.patch.strip() else 0.0,
                "roster_size_a": float(len(fixture.roster_a)),
                "roster_size_b": float(len(fixture.roster_b)),
            }
        )
        snapshot = {name: float(base[name]) for name in self.FEATURE_NAMES}
        source_ids = [fixture.source_id, *(record.source_id for record in rows)]
        feature_timestamps = [fixture.captured_at, *(record.captured_at for record in rows)]
        return FeatureBundle(fixture.match_id, prediction_time, snapshot, tuple(feature_timestamps), tuple(source_ids))

    def freeze(
        self,
        forecaster: Any,
        slate_match: Any,
        fixture: NormalizedFixture,
        *,
        as_of: datetime,
        influential_factors: Iterable[str] = (),
        contract_ids: Iterable[str] = (),
        prediction_id: Optional[str] = None,
        log_store: Any = None,
        feature_store: Optional[GoldFeatureStore] = None,
    ) -> Any:
        """Build, validate, and freeze a bundle through the existing forecaster."""

        if getattr(slate_match, "match_id", None) != fixture.match_id:
            raise FeaturePipelineError("slate and fixture match IDs do not match")
        if getattr(slate_match, "team_a_id", None) != fixture.team_a_id or getattr(slate_match, "team_b_id", None) != fixture.team_b_id:
            raise FeaturePipelineError("slate and fixture team identities do not match")
        bundle = self.build(fixture, as_of)
        if feature_store is not None:
            feature_store.append(
                bundle,
                title=fixture.title,
                tournament=fixture.tournament_name or fixture.tournament_id or "unknown tournament",
                scheduled_start=fixture.scheduled_start,
            )
        kwargs = {
            "feature_snapshot": bundle.feature_snapshot,
            "prediction_timestamp": bundle.as_of,
            "influential_factors": tuple(influential_factors),
            "feature_timestamps": bundle.feature_timestamps,
            "source_ids": bundle.source_ids,
            "contract_ids": tuple(contract_ids) or tuple(getattr(slate_match, "contract_ids", ()) or ()),
            "prediction_id": prediction_id,
        }
        if log_store is not None:
            return forecaster.freeze_and_persist(slate_match, log_store=log_store, **kwargs)
        return forecaster.freeze(slate_match, **kwargs)


__all__ = ["FeatureBundle", "FeaturePipelineError", "GoldFeatureRecord", "GoldFeatureStore", "PointInTimeFeaturePipeline"]
