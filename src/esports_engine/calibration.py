"""Calibration, uncertainty, and selective-prediction utilities."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, log
from typing import Iterable, Optional

import numpy as np


def _probabilities(values: Iterable[float] | np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=float).reshape(-1)
    if values.size == 0 or not np.all(np.isfinite(values)):
        raise ValueError("probabilities must be a non-empty finite vector")
    if np.any((values < 0) | (values > 1)):
        raise ValueError("probabilities must lie in [0, 1]")
    return values


def _labels(values: Iterable[float] | np.ndarray, n: int) -> np.ndarray:
    values = np.asarray(values, dtype=float).reshape(-1)
    if values.size != n or not np.all(np.isfinite(values)):
        raise ValueError("labels must match probabilities and be finite")
    if np.any((values < 0) | (values > 1)):
        raise ValueError("labels must lie in [0, 1]")
    return values


@dataclass(frozen=True)
class CalibrationMetrics:
    """Scalar metrics for a prediction set."""

    n: int
    accuracy: float
    coverage: float
    brier: float
    log_loss: float
    ece: float


def calibration_metrics(
    probabilities: Iterable[float] | np.ndarray,
    labels: Iterable[float] | np.ndarray,
    *,
    bins: int = 10,
    threshold: float = 0.5,
    accepted: Optional[Iterable[bool] | np.ndarray] = None,
) -> CalibrationMetrics:
    """Compute accuracy, coverage, Brier, log loss, and equal-width ECE.

    ``accepted`` enables an explicit selective-prediction report.  Accuracy is
    calculated on accepted rows while coverage is accepted rows divided by all
    supplied rows.  This prevents a high-confidence subset from being reported
    as if it described every match.
    """

    p = _probabilities(probabilities)
    y = _labels(labels, p.size)
    if bins <= 0:
        raise ValueError("bins must be positive")
    if not 0 < threshold < 1:
        raise ValueError("threshold must lie in (0, 1)")
    if accepted is None:
        mask = np.ones(p.size, dtype=bool)
    else:
        mask = np.asarray(accepted, dtype=bool).reshape(-1)
        if mask.size != p.size:
            raise ValueError("accepted must match probabilities")
    if not np.any(mask):
        return CalibrationMetrics(p.size, float("nan"), 0.0, float("nan"), float("nan"), float("nan"))
    ps, ys = p[mask], y[mask]
    predictions = (ps >= threshold).astype(float)
    accuracy = float(np.mean(predictions == ys))
    brier = float(np.mean((ps - ys) ** 2))
    clipped = np.clip(ps, 1e-15, 1.0 - 1e-15)
    log_loss = float(-np.mean(ys * np.log(clipped) + (1.0 - ys) * np.log(1.0 - clipped)))
    ece = 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    for index in range(bins):
        # Include p=1.0 in the final bin.
        in_bin = (ps >= edges[index]) & (
            (ps < edges[index + 1]) if index < bins - 1 else (ps <= edges[index + 1])
        )
        if np.any(in_bin):
            ece += float(np.mean(in_bin)) * abs(float(np.mean(ps[in_bin]) - np.mean(ys[in_bin])))
    return CalibrationMetrics(
        n=int(p.size),
        accuracy=accuracy,
        coverage=float(np.mean(mask)),
        brier=brier,
        log_loss=log_loss,
        ece=float(ece),
    )


class IsotonicCalibrator:
    """Monotone PAVA calibrator fitted on a held-out calibration window."""

    def __init__(self) -> None:
        self._x: Optional[np.ndarray] = None
        self._y: Optional[np.ndarray] = None
        self.n_samples_: int = 0

    def fit(self, probabilities: Iterable[float] | np.ndarray, labels: Iterable[float] | np.ndarray) -> "IsotonicCalibrator":
        p = _probabilities(probabilities)
        y = _labels(labels, p.size)
        order = np.argsort(p, kind="mergesort")
        x = p[order]
        values = y[order]
        # Pool-adjacent-violators, retaining explicit row boundaries so the
        # fitted value for every calibration row is reconstructable.
        means: list[float] = []
        weights: list[int] = []
        starts: list[int] = []
        ends: list[int] = []
        for index, yi in enumerate(values):
            means.append(float(yi))
            weights.append(1)
            starts.append(index)
            ends.append(index)
            while len(means) >= 2 and means[-2] > means[-1]:
                total_weight = weights[-2] + weights[-1]
                merged = (means[-2] * weights[-2] + means[-1] * weights[-1]) / total_weight
                means[-2:] = [merged]
                weights[-2:] = [total_weight]
                starts[-2:] = [starts[-2]]
                ends[-2:] = [ends[-1]]
        fitted = np.empty_like(values, dtype=float)
        for mean, start, end in zip(means, starts, ends):
            fitted[start : end + 1] = mean
        # Collapse tied input probabilities into unique monotone interpolation
        # knots.  Averaging within ties preserves the PAVA order.
        unique_x, inverse = np.unique(x, return_inverse=True)
        unique_y = np.zeros(unique_x.size, dtype=float)
        for index in range(unique_x.size):
            unique_y[index] = float(np.mean(fitted[inverse == index]))
        self._x = np.asarray(unique_x, dtype=float)
        self._y = np.clip(np.asarray(unique_y, dtype=float), 0.0, 1.0)
        self.n_samples_ = int(p.size)
        return self

    def predict(self, probabilities: Iterable[float] | np.ndarray) -> np.ndarray:
        if self._x is None or self._y is None:
            raise RuntimeError("calibrator is not fitted")
        p = _probabilities(probabilities)
        return np.clip(np.interp(p, self._x, self._y), 0.0, 1.0)


class ConformalProbabilityInterval:
    """Distribution-free absolute-residual uncertainty interval.

    Fit on a separate calibration window.  The returned interval is a
    conservative interval around a calibrated point estimate and is used by
    the decision engine before it reads a market quote.
    """

    def __init__(self, alpha: float = 0.1) -> None:
        if not 0 < alpha < 1:
            raise ValueError("alpha must lie in (0, 1)")
        self.alpha = float(alpha)
        self.radius_: Optional[float] = None
        self.n_samples_: int = 0

    def fit(self, probabilities: Iterable[float] | np.ndarray, labels: Iterable[float] | np.ndarray) -> "ConformalProbabilityInterval":
        p = _probabilities(probabilities)
        y = _labels(labels, p.size)
        residuals = np.sort(np.abs(y - p))
        # Finite-sample conformal quantile: ceil((n+1)*(1-alpha))-1 in zero-based
        # indexing, clipped to the available residuals.
        rank = int(ceil((p.size + 1) * (1.0 - self.alpha))) - 1
        rank = min(max(rank, 0), p.size - 1)
        self.radius_ = float(residuals[rank])
        self.n_samples_ = int(p.size)
        return self

    def interval(self, probabilities: Iterable[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if self.radius_ is None:
            raise RuntimeError("interval estimator is not fitted")
        p = _probabilities(probabilities)
        return np.clip(p - self.radius_, 0.0, 1.0), np.clip(p + self.radius_, 0.0, 1.0)

    def lower(self, probabilities: Iterable[float] | np.ndarray) -> np.ndarray:
        return self.interval(probabilities)[0]


@dataclass(frozen=True)
class GateResult:
    """Result of the pre-match selective-prediction gate."""

    accepted: bool
    reasons: tuple[str, ...]


class SelectivePredictionGate:
    """Abstain when uncertainty or data quality is not decision-grade.

    The gate is evaluated before market comparison.  ``accepted`` is retained
    explicitly in backtest output so headline accuracy can never hide coverage.
    """

    def __init__(
        self,
        *,
        min_confidence: float = 0.55,
        max_interval_width: float = 0.30,
        max_disagreement: float = 0.15,
        max_data_age_hours: Optional[float] = 24.0,
        require_lineup_confirmation: bool = True,
        reject_new_patch: bool = False,
    ) -> None:
        if not 0.5 <= min_confidence <= 1 or max_interval_width <= 0 or max_disagreement < 0:
            raise ValueError("invalid selective-gate thresholds")
        if max_data_age_hours is not None and max_data_age_hours < 0:
            raise ValueError("max_data_age_hours must be non-negative")
        self.min_confidence = float(min_confidence)
        self.max_interval_width = float(max_interval_width)
        self.max_disagreement = float(max_disagreement)
        self.max_data_age_hours = max_data_age_hours
        self.require_lineup_confirmation = bool(require_lineup_confirmation)
        self.reject_new_patch = bool(reject_new_patch)

    def evaluate(
        self,
        *,
        p_game: float,
        p_low: float,
        p_high: float,
        disagreement: float = 0.0,
        mapping_confirmed: bool = True,
        lineup_confirmed: bool = True,
        data_age_hours: Optional[float] = None,
        new_patch: bool = False,
    ) -> GateResult:
        p_game = float(p_game)
        p_low = float(p_low)
        p_high = float(p_high)
        reasons: list[str] = []
        if not (0 <= p_low <= p_game <= p_high <= 1):
            reasons.append("invalid probability interval")
        if max(p_game, 1.0 - p_game) < self.min_confidence:
            reasons.append("confidence below threshold")
        if p_high - p_low > self.max_interval_width:
            reasons.append("uncertainty interval too wide")
        if disagreement > self.max_disagreement:
            reasons.append("model disagreement too high")
        if not mapping_confirmed:
            reasons.append("entity/contract mapping is unconfirmed")
        if self.require_lineup_confirmation and not lineup_confirmed:
            reasons.append("lineup is unconfirmed")
        if data_age_hours is not None and data_age_hours < 0:
            reasons.append("data age is invalid")
        if (
            self.max_data_age_hours is not None
            and data_age_hours is not None
            and data_age_hours > self.max_data_age_hours
        ):
            reasons.append("features are stale")
        if self.reject_new_patch and new_patch:
            reasons.append("new patch is outside training support")
        return GateResult(not reasons, tuple(reasons))


class CalibratedProbabilityModel:
    """Wrap a game-only model with held-out calibration and intervals.

    ``fit`` accepts a training window and an optional separate calibration
    window.  If no calibration window is supplied, callers are explicitly
    choosing an in-sample calibration (useful only for a quick smoke test); a
    production walk-forward run should always pass held-out arrays.
    """

    def __init__(self, base_model: object, *, alpha: float = 0.10) -> None:
        self.base_model = base_model
        self.calibrator = IsotonicCalibrator()
        self.interval_estimator = ConformalProbabilityInterval(alpha=alpha)
        self._fitted = False

    def fit(
        self,
        X: object,
        y: Iterable[float] | np.ndarray,
        *,
        calibration_X: Optional[object] = None,
        calibration_y: Optional[Iterable[float] | np.ndarray] = None,
    ) -> "CalibratedProbabilityModel":
        fit = getattr(self.base_model, "fit", None)
        predict = getattr(self.base_model, "predict_proba", None)
        if fit is None or predict is None:
            raise TypeError("base_model must expose fit(X, y) and predict_proba(X)")
        fit(X, y)
        calibration_X = X if calibration_X is None else calibration_X
        calibration_y = y if calibration_y is None else calibration_y
        raw = np.asarray(predict(calibration_X), dtype=float).reshape(-1)
        self.calibrator.fit(raw, calibration_y)
        calibrated = self.calibrator.predict(raw)
        self.interval_estimator.fit(calibrated, calibration_y)
        self._fitted = True
        return self

    def predict_proba(self, X: object) -> np.ndarray:
        if not self._fitted:
            raise RuntimeError("calibrated model is not fitted")
        raw = np.asarray(self.base_model.predict_proba(X), dtype=float).reshape(-1)
        return self.calibrator.predict(raw)

    def predict_interval(self, X: object) -> tuple[np.ndarray, np.ndarray]:
        p = self.predict_proba(X)
        return self.interval_estimator.interval(p)
