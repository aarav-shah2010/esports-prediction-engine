"""Paper-only daily forecast orchestration.

Provider connectors remain injected at the boundary.  This workflow only
coordinates already-normalized slate fixtures, a title-specific model
registry, the point-in-time feature pipeline, and the append-only prediction
log; it never reads a market quote or places an order.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping, Optional

from .feature_pipeline import GoldFeatureStore, PointInTimeFeaturePipeline
from .forecast import PreMatchForecaster
from .prediction_log import PredictionLogStore
from .slate import DailySlate
from .structured_data import NormalizedFixture


@dataclass(frozen=True)
class SlateForecastRun:
    """Auditable counts for one idempotent pre-match freeze run."""

    target_day: str
    attempted: int
    frozen: int
    rejected: int
    skipped: int
    errors: tuple[str, ...]


class DailyPredictionWorkflow:
    """Freeze every eligible slate match that has an approved title model."""

    def __init__(
        self,
        *,
        registry: object,
        feature_pipeline: PointInTimeFeaturePipeline,
        log_store: PredictionLogStore,
        feature_store: GoldFeatureStore | None = None,
    ) -> None:
        self.registry = registry
        self.feature_pipeline = feature_pipeline
        self.log_store = log_store
        self.feature_store = feature_store

    def freeze_slate(
        self,
        slate: DailySlate,
        fixtures: Iterable[NormalizedFixture],
        *,
        prediction_timestamp: datetime,
        influential_factors: Optional[Mapping[str, Iterable[str]]] = None,
    ) -> SlateForecastRun:
        """Run one deterministic freeze pass; retries are append-only/idempotent."""

        if prediction_timestamp.tzinfo is None:
            raise ValueError("prediction_timestamp must be timezone-aware")
        fixture_map: dict[str, NormalizedFixture] = {}
        for fixture in fixtures:
            if not isinstance(fixture, NormalizedFixture):
                raise TypeError("fixtures must contain NormalizedFixture rows")
            if fixture.match_id in fixture_map:
                raise ValueError(f"duplicate fixture match_id: {fixture.match_id}")
            fixture_map[fixture.match_id] = fixture
        factor_map = influential_factors or {}
        attempted = frozen = rejected = skipped = 0
        errors: list[str] = []
        for match in slate.matches:
            if match.status != "ELIGIBLE":
                skipped += 1
                continue
            attempted += 1
            fixture = fixture_map.get(match.match_id)
            if fixture is None:
                rejected += 1
                errors.append(f"{match.match_id}: independent fixture is missing")
                continue
            try:
                forecaster = self.registry.get(match.title)
                if not isinstance(forecaster, PreMatchForecaster):
                    raise TypeError("title registry returned an invalid forecaster")
                result = self.feature_pipeline.freeze(
                    forecaster,
                    match,
                    fixture,
                    as_of=prediction_timestamp,
                    influential_factors=factor_map.get(match.match_id, ()),
                    contract_ids=match.contract_ids,
                    log_store=self.log_store,
                    feature_store=self.feature_store,
                )
                if result.record.status == "FROZEN":
                    frozen += 1
                else:
                    rejected += 1
            except Exception as exc:
                rejected += 1
                errors.append(f"{match.match_id}: {exc}")
        return SlateForecastRun(
            target_day=slate.target_day.isoformat(),
            attempted=attempted,
            frozen=frozen,
            rejected=rejected,
            skipped=skipped,
            errors=tuple(errors),
        )


__all__ = ["DailyPredictionWorkflow", "SlateForecastRun"]
