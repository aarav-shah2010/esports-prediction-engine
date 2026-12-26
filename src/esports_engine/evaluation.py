"""Leakage-resistant walk-forward folds and release-gate evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Iterable, Mapping, Sequence

import numpy as np

from .calibration import CalibrationMetrics, ConformalProbabilityInterval, IsotonicCalibrator, SelectivePredictionGate, calibration_metrics


@dataclass(frozen=True)
class WalkForwardFold:
    train: tuple[int, ...]
    calibration: tuple[int, ...]
    test: tuple[int, ...]


@dataclass(frozen=True)
class WalkForwardEvaluation:
    """Out-of-sample predictions accumulated across sealed chronological folds."""

    probabilities: tuple[float, ...]
    lower: tuple[float, ...]
    upper: tuple[float, ...]
    labels: tuple[float, ...]
    accepted: tuple[bool, ...]
    fold_ids: tuple[int, ...]

    @property
    def all_metrics(self) -> CalibrationMetrics:
        return calibration_metrics(self.probabilities, self.labels)

    @property
    def accepted_metrics(self) -> CalibrationMetrics:
        return calibration_metrics(self.probabilities, self.labels, accepted=self.accepted)

    @property
    def coverage(self) -> float:
        return self.accepted_metrics.coverage


def run_walk_forward(
    X: object,
    y: Iterable[float] | np.ndarray,
    *,
    timestamps: Iterable[float] | np.ndarray | None = None,
    model_factory: object,
    train_size: int,
    calibration_size: int,
    test_size: int,
    step: int | None = None,
    embargo: int = 0,
    gate: SelectivePredictionGate | None = None,
    groups: Iterable[object] | np.ndarray | None = None,
) -> WalkForwardEvaluation:
    """Run a model-only, time-ordered evaluation with held-out calibration.

    ``model_factory`` must be a zero-argument callable returning a fresh model
    that exposes ``fit(X, y)`` and ``predict_proba(X)``. Market quotes are not
    accepted by this function. The calibration and conformal estimators are
    fitted only on each fold's calibration block, never on its test block.
    """

    matrix = np.asarray(X, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] == 0 or not np.all(np.isfinite(matrix)):
        raise ValueError("X must be a non-empty finite 2-D matrix")
    labels = np.asarray(y, dtype=float).reshape(-1)
    if labels.size != matrix.shape[0] or not np.all(np.isfinite(labels)) or np.any((labels < 0) | (labels > 1)):
        raise ValueError("y must be finite labels matching X")
    if timestamps is not None:
        times = np.asarray(timestamps, dtype=float).reshape(-1)
        if times.size != matrix.shape[0] or not np.all(np.isfinite(times)):
            raise ValueError("timestamps must be finite and match X")
        if np.any(np.diff(times) < 0):
            raise ValueError("timestamps must be in non-decreasing event order")
    if not callable(model_factory):
        raise TypeError("model_factory must be callable")
    if groups is None:
        folds = walk_forward_folds(
            matrix.shape[0],
            train_size=train_size,
            calibration_size=calibration_size,
            test_size=test_size,
            step=step,
            embargo=embargo,
        )
    else:
        folds = tournament_aware_walk_forward_folds(
            groups,
            train_size=train_size,
            calibration_size=calibration_size,
            test_size=test_size,
            step=step,
            embargo=embargo,
        )
    if not folds:
        raise ValueError("fold configuration produces no test rows")

    probabilities: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    observed: list[float] = []
    accepted: list[bool] = []
    fold_ids: list[int] = []
    for fold_id, fold in enumerate(folds):
        model = model_factory()
        fit = getattr(model, "fit", None)
        predict = getattr(model, "predict_proba", None)
        if not callable(fit) or not callable(predict):
            raise TypeError("each model must expose fit(X, y) and predict_proba(X)")
        fit(matrix[list(fold.train)], labels[list(fold.train)])
        calibration_raw = np.asarray(predict(matrix[list(fold.calibration)]), dtype=float).reshape(-1)
        test_raw = np.asarray(predict(matrix[list(fold.test)]), dtype=float).reshape(-1)
        if calibration_raw.size != len(fold.calibration) or test_raw.size != len(fold.test):
            raise ValueError("model returned the wrong number of probabilities")
        calibrator = IsotonicCalibrator().fit(calibration_raw, labels[list(fold.calibration)])
        calibrated_calibration = calibrator.predict(calibration_raw)
        interval = ConformalProbabilityInterval().fit(calibrated_calibration, labels[list(fold.calibration)])
        test_probability = calibrator.predict(test_raw)
        test_lower, test_upper = interval.interval(test_probability)
        for p, lo, hi, label in zip(test_probability, test_lower, test_upper, labels[list(fold.test)]):
            gate_result = gate.evaluate(p_game=float(p), p_low=float(lo), p_high=float(hi)) if gate is not None else None
            probabilities.append(float(p))
            lower.append(float(lo))
            upper.append(float(hi))
            observed.append(float(label))
            accepted.append(True if gate_result is None else gate_result.accepted)
            fold_ids.append(fold_id)
    return WalkForwardEvaluation(tuple(probabilities), tuple(lower), tuple(upper), tuple(observed), tuple(accepted), tuple(fold_ids))


def walk_forward_folds(
    n_rows: int,
    *,
    train_size: int,
    calibration_size: int,
    test_size: int,
    step: int | None = None,
    embargo: int = 0,
) -> tuple[WalkForwardFold, ...]:
    """Create chronological train/calibration/test folds.

    Indices are already sorted by event time. The embargo creates a gap between
    calibration and test, reducing same-stage tournament leakage.
    """
    values = (n_rows, train_size, calibration_size, test_size, embargo)
    if any(int(v) < 0 for v in values) or n_rows == 0:
        raise ValueError("fold sizes must be non-negative and n_rows positive")
    if min(train_size, calibration_size, test_size) <= 0:
        raise ValueError("train, calibration, and test sizes must be positive")
    if step is None:
        step = test_size
    if step <= 0:
        raise ValueError("step must be positive")
    if step < test_size:
        raise ValueError("step must be at least test_size to prevent duplicate test rows")
    folds: list[WalkForwardFold] = []
    start = 0
    while True:
        train_end = start + train_size
        calibration_end = train_end + calibration_size
        test_start = calibration_end + embargo
        test_end = test_start + test_size
        if test_end > n_rows:
            break
        folds.append(
            WalkForwardFold(
                tuple(range(start, train_end)),
                tuple(range(train_end, calibration_end)),
                tuple(range(test_start, test_end)),
            )
        )
        start += step
    return tuple(folds)


def tournament_aware_walk_forward_folds(
    groups: Iterable[object] | np.ndarray,
    *,
    train_size: int,
    calibration_size: int,
    test_size: int,
    step: int | None = None,
    embargo: int = 0,
) -> tuple[WalkForwardFold, ...]:
    """Create chronological folds with a same-tournament leakage embargo.

    ``groups`` should identify the smallest correlated event unit available to
    the caller (for example ``tournament_id:stage``). A test row is removed
    when its group appears anywhere in that fold's training or calibration
    window. This is intentionally conservative: a tournament that spans
    multiple matches cannot contribute both historical context and an
    apparently independent test match in the same fold.
    """

    values = np.asarray([str(value).strip() for value in groups], dtype=object).reshape(-1)
    if values.size == 0 or any(not value for value in values):
        raise ValueError("groups must contain one non-empty value per row")
    base = walk_forward_folds(
        values.size,
        train_size=train_size,
        calibration_size=calibration_size,
        test_size=test_size,
        step=step,
        embargo=embargo,
    )
    output: list[WalkForwardFold] = []
    for fold in base:
        prior_groups = {str(values[index]) for index in (*fold.train, *fold.calibration)}
        test = tuple(index for index in fold.test if str(values[index]) not in prior_groups)
        if test:
            output.append(WalkForwardFold(fold.train, fold.calibration, test))
    return tuple(output)


def assert_point_in_time(feature_times: Iterable[float], prediction_time: float) -> None:
    """Fail closed if any feature was captured after the prediction timestamp."""
    values = np.asarray(list(feature_times), dtype=float)
    if values.size and (not np.all(np.isfinite(values)) or np.any(values > float(prediction_time))):
        raise ValueError("future feature timestamp detected")


def bootstrap_mean_ci(values: Sequence[float], *, confidence: float = 0.95, samples: int = 2000, seed: int = 7) -> tuple[float, float]:
    """Return a reproducible percentile bootstrap confidence interval."""
    array = np.asarray(values, dtype=float).reshape(-1)
    if array.size == 0 or not np.all(np.isfinite(array)):
        raise ValueError("values must be a non-empty finite sequence")
    if not 0 < confidence < 1 or samples <= 0:
        raise ValueError("invalid confidence or sample count")
    rng = np.random.default_rng(seed)
    means = np.mean(rng.choice(array, size=(samples, array.size), replace=True), axis=1)
    tail = (1.0 - confidence) / 2.0
    return float(np.quantile(means, tail)), float(np.quantile(means, 1.0 - tail))


def bootstrap_accuracy_ci(
    probabilities: Sequence[float] | np.ndarray,
    labels: Sequence[float] | np.ndarray,
    *,
    accepted: Sequence[bool] | np.ndarray | None = None,
    groups: Sequence[object] | np.ndarray | None = None,
    confidence: float = 0.95,
    samples: int = 2000,
    seed: int = 7,
) -> tuple[float, float]:
    """Return a reproducible accuracy CI, optionally resampling groups.

    ``groups`` should be a tournament/event identifier when observations are
    correlated. Each bootstrap draw samples whole groups, not individual maps,
    so the interval is not spuriously narrow from repeated series data.
    """

    p = np.asarray(probabilities, dtype=float).reshape(-1)
    y = np.asarray(labels, dtype=float).reshape(-1)
    if p.size == 0 or p.size != y.size or not np.all(np.isfinite(p)) or not np.all(np.isfinite(y)):
        raise ValueError("probabilities and labels must be matching finite sequences")
    if np.any((p < 0) | (p > 1)) or np.any((y < 0) | (y > 1)):
        raise ValueError("probabilities and labels must lie in [0, 1]")
    mask = np.ones(p.size, dtype=bool) if accepted is None else np.asarray(accepted, dtype=bool).reshape(-1)
    if mask.size != p.size or not np.any(mask):
        raise ValueError("accepted must match and select at least one row")
    correct = ((p >= 0.5).astype(float) == (y >= 0.5).astype(float))[mask].astype(float)
    if groups is None:
        return bootstrap_mean_ci(correct, confidence=confidence, samples=samples, seed=seed)
    group_values = np.asarray(groups, dtype=object).reshape(-1)
    if group_values.size != p.size:
        raise ValueError("groups must match probabilities")
    grouped: dict[str, list[float]] = {}
    for value, is_correct in zip(group_values[mask], correct):
        grouped.setdefault(str(value), []).append(float(is_correct))
    if not grouped:
        raise ValueError("groups must contain at least one accepted row")
    # Resample whole event clusters, then aggregate all observations in the
    # sampled clusters. Averaging per-cluster accuracies would give a two-map
    # event the same weight as a fifty-map event and can materially inflate a
    # release interval when cluster sizes differ.
    buckets = [np.asarray(values, dtype=float) for values in grouped.values()]
    rng = np.random.default_rng(seed)
    estimates = np.empty(samples, dtype=float)
    for index in range(samples):
        selected = rng.integers(0, len(buckets), size=len(buckets))
        numerator = sum(float(np.sum(buckets[chosen])) for chosen in selected)
        denominator = sum(int(buckets[chosen].size) for chosen in selected)
        estimates[index] = numerator / denominator
    tail = (1.0 - confidence) / 2.0
    return float(np.quantile(estimates, tail)), float(np.quantile(estimates, 1.0 - tail))


@dataclass(frozen=True)
class ReleaseGateReport:
    paper_decisions: int
    calendar_days: float
    selective_accuracy: float
    ece: float
    roi_ci_lower: float
    max_profit_concentration: float
    positive_after_cost_pnl: bool
    brier_model: float
    brier_elo: float
    brier_market: float
    minimum_decisions: int = 500
    minimum_days: float = 90.0
    minimum_accuracy: float = 0.85
    maximum_accuracy_target: float = 0.90
    maximum_ece: float = 0.03
    minimum_roi_ci_lower: float = 0.0
    maximum_concentration: float = 0.35
    accepted_decisions: int = 0
    accuracy_ci_lower: float = float("nan")
    accuracy_ci_upper: float = float("nan")
    minimum_accepted_decisions: int = 100
    minimum_accuracy_ci_lower: float = 0.85
    concentration_dimensions_complete: bool = False

    @property
    def passes(self) -> bool:
        return (
            self.paper_decisions >= self.minimum_decisions
            and self.accepted_decisions >= self.minimum_accepted_decisions
            and self.calendar_days >= self.minimum_days
            and self.selective_accuracy >= self.minimum_accuracy
            and isfinite(self.accuracy_ci_lower)
            and self.accuracy_ci_lower >= self.minimum_accuracy_ci_lower
            and self.ece < self.maximum_ece
            and self.roi_ci_lower > self.minimum_roi_ci_lower
            and self.max_profit_concentration <= self.maximum_concentration
            and self.concentration_dimensions_complete
            and self.positive_after_cost_pnl
            and self.brier_model < self.brier_elo
            and self.brier_model < self.brier_market
        )

    def failed_gates(self) -> tuple[str, ...]:
        checks = {
            "paper_decisions": self.paper_decisions >= self.minimum_decisions,
            "accepted_decisions": self.accepted_decisions >= self.minimum_accepted_decisions,
            "calendar_days": self.calendar_days >= self.minimum_days,
            "selective_accuracy": self.selective_accuracy >= self.minimum_accuracy,
            "accuracy_ci": isfinite(self.accuracy_ci_lower) and self.accuracy_ci_lower >= self.minimum_accuracy_ci_lower,
            "ece": self.ece < self.maximum_ece,
            "roi_ci_lower": self.roi_ci_lower > self.minimum_roi_ci_lower,
            "profit_concentration": self.max_profit_concentration <= self.maximum_concentration,
            "profit_concentration_dimensions": self.concentration_dimensions_complete,
            "positive_after_cost_pnl": self.positive_after_cost_pnl,
            "brier_vs_elo": self.brier_model < self.brier_elo,
            "brier_vs_market": self.brier_model < self.brier_market,
        }
        return tuple(name for name, passed in checks.items() if not passed)


def evaluate_release_gate(
    evaluation: WalkForwardEvaluation,
    *,
    paper_decisions: int,
    calendar_days: float,
    roi_values: Sequence[float],
    brier_elo: float,
    brier_market: float,
    profit_contributions: Mapping[str, Mapping[str, float]] | None = None,
    groups: Sequence[object] | None = None,
    confidence: float = 0.95,
    bootstrap_samples: int = 2000,
    required_concentration_dimensions: Sequence[str] = ("title", "team", "tournament", "price_bucket"),
) -> ReleaseGateReport:
    """Compute a conservative release report from sealed evaluation outputs.

    ``evaluation`` must contain untouched chronological predictions. ``roi_values``
    are after-cost paper returns for accepted decisions. Profit concentration is
    calculated separately for every supplied dimension (title, team,
    tournament, price bucket, ...), using only positive contributions.
    """

    if paper_decisions < 0 or calendar_days < 0:
        raise ValueError("paper_decisions and calendar_days must be non-negative")
    if not np.isfinite(float(brier_elo)) or not np.isfinite(float(brier_market)) or not 0 <= float(brier_elo) <= 1 or not 0 <= float(brier_market) <= 1:
        raise ValueError("baseline Brier scores must be finite and lie in [0, 1]")
    lengths = {
        len(evaluation.probabilities), len(evaluation.lower), len(evaluation.upper),
        len(evaluation.labels), len(evaluation.accepted), len(evaluation.fold_ids),
    }
    if len(lengths) != 1 or not lengths or next(iter(lengths)) == 0:
        raise ValueError("evaluation fields must be matching non-empty sequences")
    evaluation_count = len(evaluation.probabilities)
    if paper_decisions != evaluation_count:
        raise ValueError("paper_decisions must match the sealed prospective evaluation rows")
    returns = np.asarray(roi_values, dtype=float).reshape(-1)
    if returns.size == 0 or not np.all(np.isfinite(returns)):
        raise ValueError("roi_values must be a non-empty finite sequence")
    accepted_count = int(np.sum(np.asarray(evaluation.accepted, dtype=bool)))
    if returns.size != accepted_count:
        raise ValueError("roi_values must contain one after-cost return per accepted decision")
    if groups is not None and len(groups) != evaluation_count:
        raise ValueError("groups must match the sealed prospective evaluation rows")
    if accepted_count:
        accuracy_ci = bootstrap_accuracy_ci(
            evaluation.probabilities,
            evaluation.labels,
            accepted=evaluation.accepted,
            groups=groups,
            confidence=confidence,
            samples=bootstrap_samples,
        )
    else:
        accuracy_ci = (float("nan"), float("nan"))
    dimensions = profit_contributions or {}
    required = {str(value).strip() for value in required_concentration_dimensions}
    if not required or any(not value for value in required):
        raise ValueError("required concentration dimensions must be non-empty")
    dimensions_complete = required.issubset(dimensions) and all(bool(dimensions[name]) for name in required)
    concentrations: list[float] = []
    for values in dimensions.values():
        numeric = [float(value) for value in values.values()]
        if not all(np.isfinite(value) for value in numeric):
            raise ValueError("profit contributions must be finite")
        positive = [max(0.0, value) for value in numeric]
        total = sum(positive)
        concentrations.append(max(positive, default=0.0) / total if total > 0 else 0.0)
    return ReleaseGateReport(
        paper_decisions=int(paper_decisions),
        calendar_days=float(calendar_days),
        selective_accuracy=float(evaluation.accepted_metrics.accuracy),
        ece=float(evaluation.accepted_metrics.ece),
        roi_ci_lower=float(bootstrap_mean_ci(returns, confidence=confidence, samples=bootstrap_samples)[0]),
        max_profit_concentration=max(concentrations, default=0.0),
        positive_after_cost_pnl=bool(np.sum(returns) > 0),
        brier_model=float(evaluation.accepted_metrics.brier),
        brier_elo=float(brier_elo),
        brier_market=float(brier_market),
        accepted_decisions=accepted_count,
        accuracy_ci_lower=float(accuracy_ci[0]),
        accuracy_ci_upper=float(accuracy_ci[1]),
        concentration_dimensions_complete=dimensions_complete,
    )
