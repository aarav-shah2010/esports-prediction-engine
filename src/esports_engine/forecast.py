"""Frozen pre-match forecasting orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Optional

import numpy as np

from .calibration import ConformalProbabilityInterval, IsotonicCalibrator, SelectivePredictionGate
from .prediction_log import PredictionRecord
from .slate import SlateMatch
from .models import validate_game_features

if TYPE_CHECKING:
    from .prediction_log import PredictionLogStore


class ForecastError(ValueError):
    """Raised when a pre-match forecast cannot be frozen safely."""


@dataclass(frozen=True)
class ForecastResult:
    record: PredictionRecord
    gate_reasons: tuple[str, ...]


@dataclass(frozen=True)
class TitleModelContract:
    """Auditable service contract for one independent title model."""

    title: str
    model_version: str
    feature_names: tuple[str, ...]
    has_calibrator: bool
    has_uncertainty_interval: bool


class PreMatchForecaster:
    """Turn one eligible slate match into one immutable game-only forecast."""

    def __init__(
        self,
        model: object,
        *,
        feature_names: Iterable[str],
        model_version: str,
        calibrator: Optional[IsotonicCalibrator] = None,
        interval: Optional[ConformalProbabilityInterval] = None,
        gate: Optional[SelectivePredictionGate] = None,
    ) -> None:
        names = tuple(str(name) for name in feature_names)
        if not names or not model_version.strip():
            raise ValueError("feature_names and model_version are required")
        validate_game_features(names, allow_names_without_schema=False)
        predict = getattr(model, "predict_proba", None)
        if not callable(predict):
            raise TypeError("model must expose predict_proba")
        model_names = getattr(model, "feature_names", None)
        if model_names is not None and tuple(model_names) != names:
            raise ValueError("forecaster feature schema differs from model feature schema")
        self.model = model
        self.feature_names = names
        self.model_version = model_version
        self.calibrator = calibrator
        self.interval = interval
        self.gate = gate or SelectivePredictionGate()

    def _probability(self, feature_snapshot: Mapping[str, Any]) -> tuple[float, float, float, float]:
        missing = [name for name in self.feature_names if name not in feature_snapshot]
        extra = [name for name in feature_snapshot if name not in self.feature_names]
        if missing or extra:
            raise ForecastError(f"feature schema mismatch; missing={missing}, extra={extra}")
        try:
            vector = np.asarray([[float(feature_snapshot[name]) for name in self.feature_names]], dtype=float)
        except (TypeError, ValueError) as exc:
            raise ForecastError("feature snapshot contains a non-numeric value") from exc
        if not np.all(np.isfinite(vector)):
            raise ForecastError("feature snapshot contains NaN or infinite values")
        disagreement = 0.0
        predict_with_disagreement = getattr(self.model, "predict_with_disagreement", None)
        if callable(predict_with_disagreement):
            raw_values, disagreement_values = predict_with_disagreement(vector)
            raw = float(np.asarray(raw_values, dtype=float).reshape(-1)[0])
            disagreement = float(np.asarray(disagreement_values, dtype=float).reshape(-1)[0])
        else:
            raw = float(np.asarray(self.model.predict_proba(vector), dtype=float).reshape(-1)[0])
        if not np.isfinite(raw) or not 0.0 <= raw <= 1.0:
            raise ForecastError("model returned probability outside [0, 1]")
        if not np.isfinite(disagreement) or disagreement < 0.0:
            raise ForecastError("model returned invalid disagreement")
        p_game = float(self.calibrator.predict([raw])[0]) if self.calibrator is not None else raw
        if self.interval is not None:
            low, high = self.interval.interval([p_game])
            return p_game, float(low[0]), float(high[0]), disagreement
        return p_game, p_game, p_game, disagreement

    def freeze(
        self,
        match: SlateMatch,
        *,
        feature_snapshot: Mapping[str, Any],
        prediction_timestamp: datetime,
        influential_factors: Iterable[str] = (),
        feature_timestamps: Iterable[datetime] = (),
        source_ids: Iterable[str] = (),
        contract_ids: Iterable[str] = (),
        prediction_id: Optional[str] = None,
        new_patch: bool = False,
    ) -> ForecastResult:
        """Freeze a forecast before the scheduled start, then evaluate the gate."""

        if match.status != "ELIGIBLE":
            raise ForecastError(f"match is not eligible: {match.rejection_reason or match.status}")
        prediction_time = prediction_timestamp
        if prediction_time.tzinfo is None:
            raise ForecastError("prediction_timestamp must be timezone-aware")
        if match.captured_at > prediction_time.astimezone(match.captured_at.tzinfo):
            raise ForecastError("match/source capture is from the future")
        captured_features = tuple(feature_timestamps)
        for captured_at in captured_features:
            if captured_at.tzinfo is None or captured_at > prediction_time:
                raise ForecastError("future feature timestamp detected")
        p_game, p_low, p_high, disagreement = self._probability(feature_snapshot)
        lineup_confirmed = match.lineup_status == "CONFIRMED"
        age_hours = max(0.0, (prediction_time - match.captured_at).total_seconds() / 3600.0)
        gate_result = self.gate.evaluate(
            p_game=p_game,
            p_low=p_low,
            p_high=p_high,
            mapping_confirmed=match.mapping_confirmed,
            lineup_confirmed=lineup_confirmed,
            data_age_hours=age_hours,
            disagreement=disagreement,
            new_patch=bool(new_patch),
        )
        prediction_id = prediction_id or f"{match.match_id}:{self.model_version}:{prediction_time.isoformat()}"
        record = PredictionRecord(
            prediction_id=prediction_id,
            match_id=match.match_id,
            title=match.title,
            tournament=match.tournament,
            team_a_id=match.team_a_id,
            team_a_name=match.team_a_name,
            team_b_id=match.team_b_id,
            team_b_name=match.team_b_name,
            scheduled_start=match.scheduled_start,
            prediction_timestamp=prediction_time,
            lineup_status=match.lineup_status,
            feature_snapshot=feature_snapshot,
            p_game=p_game,
            p_low=p_low,
            p_high=p_high,
            confidence=max(p_game, 1.0 - p_game),
            model_version=self.model_version,
            influential_factors=tuple(influential_factors),
            status="FROZEN" if gate_result.accepted else "REJECTED",
            contract_ids=tuple(contract_ids),
            feature_timestamps=captured_features,
            source_ids=tuple(source_ids),
            action="WATCH" if gate_result.accepted else "PASS",
            rejection_reason="; ".join(gate_result.reasons),
        )
        return ForecastResult(record, gate_result.reasons)

    def freeze_and_persist(
        self,
        match: SlateMatch,
        *,
        feature_snapshot: Mapping[str, Any],
        prediction_timestamp: datetime,
        log_store: "PredictionLogStore",
        influential_factors: Iterable[str] = (),
        feature_timestamps: Iterable[datetime] = (),
        source_ids: Iterable[str] = (),
        contract_ids: Iterable[str] = (),
        prediction_id: Optional[str] = None,
        new_patch: bool = False,
    ) -> ForecastResult:
        """Freeze and append the result, including explicit PASS/REJECTED rows.

        The append-only store makes retries safe: an identical prediction is a
        no-op, while a reused ID with different content fails closed.
        """

        result = self.freeze(
            match,
            feature_snapshot=feature_snapshot,
            prediction_timestamp=prediction_timestamp,
            influential_factors=influential_factors,
            feature_timestamps=feature_timestamps,
            source_ids=source_ids,
            contract_ids=contract_ids,
            prediction_id=prediction_id,
            new_patch=new_patch,
        )
        log_store.append_prediction(result.record)
        return result


class TitleModelRegistry:
    """Explicit title-to-forecaster registry for independent title models."""

    SUPPORTED_TITLES = ("cs2", "dota2", "league_of_legends", "valorant")

    @staticmethod
    def normalize_title(title: str) -> str:
        value = "_".join(str(title).strip().casefold().replace("&", "and").replace("-", " ").split())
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
        return aliases.get(value, value)

    def __init__(self, forecasters: Optional[Mapping[str, PreMatchForecaster]] = None) -> None:
        self._forecasters: dict[str, PreMatchForecaster] = {}
        for title, forecaster in (forecasters or {}).items():
            self.register(title, forecaster)

    def register(self, title: str, forecaster: PreMatchForecaster, *, replace: bool = False) -> None:
        key = self.normalize_title(title)
        if key not in self.SUPPORTED_TITLES:
            raise ValueError(f"unsupported title: {title}")
        if not isinstance(forecaster, PreMatchForecaster):
            raise TypeError("forecaster must be a PreMatchForecaster")
        if key in self._forecasters and not replace:
            raise ValueError(f"title already registered: {key}")
        self._forecasters[key] = forecaster

    def get(self, title: str) -> PreMatchForecaster:
        key = self.normalize_title(title)
        try:
            return self._forecasters[key]
        except KeyError as exc:
            raise KeyError(f"no independent model registered for title: {key}") from exc

    def titles(self) -> tuple[str, ...]:
        return tuple(sorted(self._forecasters))

    def contract(self, title: str) -> TitleModelContract:
        key = self.normalize_title(title)
        forecaster = self.get(key)
        return TitleModelContract(
            title=key,
            model_version=forecaster.model_version,
            feature_names=forecaster.feature_names,
            has_calibrator=forecaster.calibrator is not None,
            has_uncertainty_interval=forecaster.interval is not None,
        )

    def contracts(self) -> tuple[TitleModelContract, ...]:
        return tuple(self.contract(title) for title in self.titles())

    def freeze(self, match: SlateMatch, **kwargs: Any) -> ForecastResult:
        """Dispatch by title without allowing a cross-title fallback model."""
        return self.get(match.title).freeze(match, **kwargs)


__all__ = ["ForecastError", "ForecastResult", "PreMatchForecaster", "TitleModelContract", "TitleModelRegistry"]
