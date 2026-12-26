"""Dependency-light game-only probability models.

The classes in this module accept only pre-match game features and labels.  In
particular, market prices, odds, bids, asks, and spreads are rejected by name
so an accidental leakage path fails during feature preparation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional, Sequence

import numpy as np


# Compatibility records used by the offline demo and data-ingestion layer.
# They intentionally carry only game facts; no market price is accepted by the
# game model below.
@dataclass(frozen=True)
class MatchRecord:
    match_id: str
    team_a: str
    team_b: str
    title: str
    timestamp: datetime
    team_a_won: int
    team_b_won: int


@dataclass(frozen=True)
class MarketSnapshot:
    match_id: str
    team: str
    yes_bid: float
    yes_ask: float
    timestamp: datetime


_MARKET_TOKENS = (
    "price",
    "odds",
    "quote",
    "bid",
    "ask",
    "spread",
    "market",
    "book",
    "implied",
    "closing",
    "volume",
    "liquidity",
    "trade_count",
    "trade-count",
    "settlement",
    "closing_line",
    "market_probability",
    "market_id",
)


def validate_game_features(
    feature_names: Optional[Sequence[str]] = None,
    *,
    allow_names_without_schema: bool = True,
) -> None:
    """Reject feature names that can carry market information.

    Numeric arrays have no names, so callers using arrays should persist a
    separate schema and call this function with it.  The model itself never
    receives market data as a separate parameter.
    """

    if feature_names is None and allow_names_without_schema:
        return
    if feature_names is None:
        raise ValueError("a game-feature schema is required")
    for name in feature_names:
        lowered = str(name).strip().lower()
        if any(token in lowered for token in _MARKET_TOKENS):
            raise ValueError(f"market-derived feature is forbidden: {name}")


def _as_matrix(X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
    array = np.asarray(X, dtype=float)
    if array.ndim == 1:
        array = array.reshape(1, -1)
    if array.ndim != 2 or array.shape[0] == 0:
        raise ValueError("X must be a non-empty 2-D numeric array")
    if not np.all(np.isfinite(array)):
        raise ValueError("X contains NaN or infinite values")
    return array


def _as_labels(y: Iterable[float] | np.ndarray, n: int) -> np.ndarray:
    labels = np.asarray(y, dtype=float).reshape(-1)
    if labels.size != n or not np.all(np.isfinite(labels)):
        raise ValueError("y must have one finite label per row of X")
    if np.any((labels < 0) | (labels > 1)):
        raise ValueError("labels must lie in [0, 1]")
    return labels


@dataclass
class Standardizer:
    mean_: Optional[np.ndarray] = None
    scale_: Optional[np.ndarray] = None

    def fit(self, X: np.ndarray) -> "Standardizer":
        self.mean_ = np.mean(X, axis=0)
        scale = np.std(X, axis=0)
        self.scale_ = np.where(scale < 1e-12, 1.0, scale)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.mean_ is None or self.scale_ is None:
            raise RuntimeError("standardizer is not fitted")
        if X.shape[1] != self.mean_.size:
            raise ValueError("feature count differs from fitted data")
        return (X - self.mean_) / self.scale_


class NumpyLogisticModel:
    """Regularized logistic regression trained with deterministic GD.

    This deliberately small model is a transparent structured-matchup
    baseline.  It is not a replacement for a title-specific boosted/Bayesian
    model, but it is reproducible and suitable for a first paper-trading gate.
    """

    def __init__(
        self,
        learning_rate: float = 0.05,
        epochs: int = 1000,
        l2: float = 1e-2,
        standardize: bool = True,
        feature_names: Optional[Sequence[str]] = None,
    ) -> None:
        if learning_rate <= 0 or epochs <= 0 or l2 < 0:
            raise ValueError("learning_rate/epochs must be positive and l2 non-negative")
        validate_game_features(feature_names)
        self.learning_rate = float(learning_rate)
        self.epochs = int(epochs)
        self.l2 = float(l2)
        self.standardize = bool(standardize)
        self.feature_names = None if feature_names is None else tuple(feature_names)
        self.scaler = Standardizer() if standardize else None
        self.coef_: Optional[np.ndarray] = None
        self.intercept_: float = 0.0

    @staticmethod
    def _sigmoid(z: np.ndarray) -> np.ndarray:
        # Piecewise form avoids overflow in exp for extreme regularized updates.
        output = np.empty_like(z, dtype=float)
        positive = z >= 0
        output[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
        exp_z = np.exp(z[~positive])
        output[~positive] = exp_z / (1.0 + exp_z)
        return output

    def fit(self, X: Iterable[Iterable[float]] | np.ndarray, y: Iterable[float]) -> "NumpyLogisticModel":
        matrix = _as_matrix(X)
        labels = _as_labels(y, matrix.shape[0])
        if self.feature_names is not None and len(self.feature_names) != matrix.shape[1]:
            raise ValueError("feature_names count differs from X")
        if self.scaler is not None:
            matrix = self.scaler.fit(matrix).transform(matrix)
        self.coef_ = np.zeros(matrix.shape[1], dtype=float)
        # Smoothed class prior gives sane probabilities for near-single-class folds.
        prior = (labels.sum() + 0.5) / (labels.size + 1.0)
        self.intercept_ = float(np.log(prior / (1.0 - prior)))
        n = matrix.shape[0]
        for _ in range(self.epochs):
            probabilities = self._sigmoid(matrix @ self.coef_ + self.intercept_)
            residual = probabilities - labels
            grad = (matrix.T @ residual) / n + self.l2 * self.coef_
            intercept_grad = float(np.mean(residual))
            self.coef_ -= self.learning_rate * grad
            self.intercept_ -= self.learning_rate * intercept_grad
        return self

    def decision_function(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        if self.coef_ is None:
            raise RuntimeError("model is not fitted")
        matrix = _as_matrix(X)
        if self.scaler is not None:
            matrix = self.scaler.transform(matrix)
        return matrix @ self.coef_ + self.intercept_

    def predict_proba(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        return self._sigmoid(self.decision_function(X))

    def predict(self, X: Iterable[Iterable[float]] | np.ndarray, threshold: float = 0.5) -> np.ndarray:
        if not 0 < threshold < 1:
            raise ValueError("threshold must be in (0, 1)")
        return (self.predict_proba(X) >= threshold).astype(int)


class GradientBoostedStumpModel:
    """Deterministic shallow boosted model for nonlinear game-only matchups.

    This is a small research implementation of gradient boosting over decision
    stumps. It is intentionally dependency-free and transparent; production
    use still requires title-specific walk-forward validation and held-out
    calibration. Market/price feature names are rejected at construction.
    """

    def __init__(
        self,
        *,
        n_estimators: int = 80,
        learning_rate: float = 0.05,
        min_samples_leaf: int = 5,
        max_bins: int = 32,
        feature_names: Optional[Sequence[str]] = None,
    ) -> None:
        if n_estimators <= 0 or learning_rate <= 0 or min_samples_leaf <= 0 or max_bins <= 1:
            raise ValueError("invalid boosted-stump parameters")
        validate_game_features(feature_names)
        self.n_estimators = int(n_estimators)
        self.learning_rate = float(learning_rate)
        self.min_samples_leaf = int(min_samples_leaf)
        self.max_bins = int(max_bins)
        self.feature_names = None if feature_names is None else tuple(feature_names)
        self.intercept_: float = 0.0
        self.stumps_: tuple[tuple[int, float, float, float], ...] = ()
        self.feature_importances_: Optional[np.ndarray] = None

    @staticmethod
    def _sigmoid(values: np.ndarray) -> np.ndarray:
        return NumpyLogisticModel._sigmoid(values)

    def _thresholds(self, values: np.ndarray) -> np.ndarray:
        unique = np.unique(values)
        if unique.size <= 1:
            return np.empty(0, dtype=float)
        if unique.size > self.max_bins:
            positions = np.linspace(0, unique.size - 1, self.max_bins, dtype=int)
            unique = np.unique(unique[positions])
        return (unique[:-1] + unique[1:]) / 2.0

    def fit(self, X: Iterable[Iterable[float]] | np.ndarray, y: Iterable[float]) -> "GradientBoostedStumpModel":
        matrix = _as_matrix(X)
        labels = _as_labels(y, matrix.shape[0])
        if self.feature_names is not None and len(self.feature_names) != matrix.shape[1]:
            raise ValueError("feature_names count differs from X")
        prior = (labels.sum() + 0.5) / (labels.size + 1.0)
        self.intercept_ = float(np.log(prior / (1.0 - prior)))
        logits = np.full(matrix.shape[0], self.intercept_, dtype=float)
        stumps: list[tuple[int, float, float, float]] = []
        importances = np.zeros(matrix.shape[1], dtype=float)
        for _ in range(self.n_estimators):
            residual = labels - self._sigmoid(logits)
            best: tuple[float, int, float, float, float] | None = None
            for feature in range(matrix.shape[1]):
                values = matrix[:, feature]
                for threshold in self._thresholds(values):
                    left = values <= threshold
                    right = ~left
                    if int(left.sum()) < self.min_samples_leaf or int(right.sum()) < self.min_samples_leaf:
                        continue
                    left_value = float(np.mean(residual[left]))
                    right_value = float(np.mean(residual[right]))
                    prediction = np.where(left, left_value, right_value)
                    loss = float(np.sum((residual - prediction) ** 2))
                    candidate = (loss, feature, float(threshold), left_value, right_value)
                    if best is None or candidate < best:
                        best = candidate
            if best is None:
                break
            _, feature, threshold, left_value, right_value = best
            logits += self.learning_rate * np.where(matrix[:, feature] <= threshold, left_value, right_value)
            stumps.append((feature, threshold, self.learning_rate * left_value, self.learning_rate * right_value))
            importances[feature] += abs(left_value) + abs(right_value)
        self.stumps_ = tuple(stumps)
        total = float(importances.sum())
        self.feature_importances_ = importances / total if total > 0 else importances
        return self

    def decision_function(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        if self.feature_importances_ is None:
            raise RuntimeError("model is not fitted")
        matrix = _as_matrix(X)
        if matrix.shape[1] != self.feature_importances_.size:
            raise ValueError("feature count differs from fitted data")
        logits = np.full(matrix.shape[0], self.intercept_, dtype=float)
        for feature, threshold, left_value, right_value in self.stumps_:
            logits += np.where(matrix[:, feature] <= threshold, left_value, right_value)
        return logits

    def predict_proba(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        return self._sigmoid(self.decision_function(X))


class HierarchicalBayesianLogisticModel:
    """Dependency-free MAP/Laplace hierarchical logistic model.

    A shared coefficient vector is fitted across observations while optional
    group intercept deviations (for example league, region, or roster cohort)
    are shrunk toward zero by a Gaussian prior. Unknown groups use the pooled
    intercept. This is a transparent partial-pooling component for research;
    it is not a substitute for a title's licensed Bayesian production model.
    """

    def __init__(
        self,
        *,
        feature_names: Optional[Sequence[str]] = None,
        coefficient_prior_scale: float = 2.0,
        group_prior_scale: float = 0.75,
        max_iter: int = 100,
        tolerance: float = 1e-7,
    ) -> None:
        if coefficient_prior_scale <= 0 or group_prior_scale <= 0 or max_iter <= 0 or tolerance <= 0:
            raise ValueError("prior scales, max_iter, and tolerance must be positive")
        validate_game_features(feature_names)
        self.feature_names = None if feature_names is None else tuple(feature_names)
        self.coefficient_prior_scale = float(coefficient_prior_scale)
        self.group_prior_scale = float(group_prior_scale)
        self.max_iter = int(max_iter)
        self.tolerance = float(tolerance)
        self.groups_: tuple[str, ...] = ()
        self.theta_: Optional[np.ndarray] = None
        self.posterior_covariance_: Optional[np.ndarray] = None

    @staticmethod
    def _sigmoid(values: np.ndarray) -> np.ndarray:
        output = np.empty_like(values, dtype=float)
        positive = values >= 0
        output[positive] = 1.0 / (1.0 + np.exp(-values[positive]))
        exp_values = np.exp(values[~positive])
        output[~positive] = exp_values / (1.0 + exp_values)
        return output

    @staticmethod
    def _normalize_groups(groups: Optional[Iterable[object]], n: int) -> np.ndarray:
        if groups is None:
            return np.asarray(["__pooled__"] * n, dtype=object)
        values = np.asarray([str(value) for value in groups], dtype=object).reshape(-1)
        if values.size != n or any(not str(value).strip() for value in values):
            raise ValueError("groups must contain one non-empty label per row")
        return values

    def _design(self, matrix: np.ndarray, groups: np.ndarray) -> np.ndarray:
        if self.groups_:
            deviations = np.zeros((matrix.shape[0], max(0, len(self.groups_) - 1)), dtype=float)
            for index, group in enumerate(self.groups_[1:]):
                deviations[:, index] = (groups == group).astype(float)
        else:
            deviations = np.empty((matrix.shape[0], 0), dtype=float)
        return np.column_stack((np.ones(matrix.shape[0], dtype=float), matrix, deviations))

    def fit(
        self,
        X: Iterable[Iterable[float]] | np.ndarray,
        y: Iterable[float],
        groups: Optional[Iterable[object]] = None,
    ) -> "HierarchicalBayesianLogisticModel":
        matrix = _as_matrix(X)
        labels = _as_labels(y, matrix.shape[0])
        if self.feature_names is not None and len(self.feature_names) != matrix.shape[1]:
            raise ValueError("feature_names count differs from X")
        group_values = self._normalize_groups(groups, matrix.shape[0])
        self.groups_ = tuple(sorted({str(value) for value in group_values}))
        design = self._design(matrix, group_values)
        penalty = np.zeros(design.shape[1], dtype=float)
        penalty[1 : matrix.shape[1] + 1] = 1.0 / (self.coefficient_prior_scale ** 2)
        if design.shape[1] > matrix.shape[1] + 1:
            penalty[matrix.shape[1] + 1 :] = 1.0 / (self.group_prior_scale ** 2)
        theta = np.zeros(design.shape[1], dtype=float)
        prior_probability = (labels.sum() + 0.5) / (labels.size + 1.0)
        theta[0] = float(np.log(prior_probability / (1.0 - prior_probability)))
        for _ in range(self.max_iter):
            probabilities = self._sigmoid(design @ theta)
            weights = np.maximum(probabilities * (1.0 - probabilities), 1e-6)
            gradient = design.T @ (probabilities - labels) + penalty * theta
            hessian = design.T @ (weights[:, None] * design) + np.diag(penalty + 1e-8)
            try:
                step = np.linalg.solve(hessian, gradient)
            except np.linalg.LinAlgError:
                step = np.linalg.pinv(hessian) @ gradient
            theta_next = theta - step
            if float(np.max(np.abs(theta_next - theta))) < self.tolerance:
                theta = theta_next
                break
            theta = theta_next
        self.theta_ = theta
        try:
            self.posterior_covariance_ = np.linalg.inv(hessian)
        except np.linalg.LinAlgError:
            self.posterior_covariance_ = np.linalg.pinv(hessian)
        return self

    def decision_function(
        self,
        X: Iterable[Iterable[float]] | np.ndarray,
        groups: Optional[Iterable[object]] = None,
    ) -> np.ndarray:
        if self.theta_ is None:
            raise RuntimeError("model is not fitted")
        matrix = _as_matrix(X)
        if matrix.shape[1] != self.theta_.size - len(self.groups_):
            raise ValueError("feature count differs from fitted data")
        group_values = self._normalize_groups(groups, matrix.shape[0])
        return self._design(matrix, group_values) @ self.theta_

    def predict_proba(
        self,
        X: Iterable[Iterable[float]] | np.ndarray,
        groups: Optional[Iterable[object]] = None,
    ) -> np.ndarray:
        return self._sigmoid(self.decision_function(X, groups=groups))


class GameOnlyEnsemble:
    """Weighted ensemble of independent game-only probability estimators."""

    def __init__(
        self,
        models: Sequence[object],
        weights: Optional[Sequence[float]] = None,
        feature_names: Optional[Sequence[str]] = None,
    ) -> None:
        if not models:
            raise ValueError("at least one model is required")
        validate_game_features(feature_names)
        self.models = tuple(models)
        self.feature_names = None if feature_names is None else tuple(feature_names)
        if self.feature_names is not None:
            for model in self.models:
                names = getattr(model, "feature_names", None)
                if names is not None and tuple(names) != self.feature_names:
                    raise ValueError("ensemble feature schema differs from component model")
        if weights is None:
            self.weights = np.ones(len(models), dtype=float) / len(models)
        else:
            values = np.asarray(weights, dtype=float)
            if values.shape != (len(models),) or not np.all(np.isfinite(values)) or np.any(values < 0):
                raise ValueError("weights must be finite and non-negative")
            if values.sum() <= 0:
                raise ValueError("at least one weight must be positive")
            self.weights = values / values.sum()

    def fit(self, X: Iterable[Iterable[float]] | np.ndarray, y: Iterable[float]) -> "GameOnlyEnsemble":
        matrix = _as_matrix(X)
        if self.feature_names is not None and len(self.feature_names) != matrix.shape[1]:
            raise ValueError("feature_names count differs from X")
        for model in self.models:
            fit = getattr(model, "fit", None)
            if fit is None:
                raise TypeError("every model must expose fit(X, y)")
            fit(matrix, y)
        return self

    def component_predictions(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        predictions = []
        for model in self.models:
            predict = getattr(model, "predict_proba", None)
            if predict is None:
                raise TypeError("every model must expose predict_proba(X)")
            prediction = np.asarray(predict(X), dtype=float).reshape(-1)
            if not np.all(np.isfinite(prediction)) or np.any((prediction < 0) | (prediction > 1)):
                raise ValueError("component returned probability outside [0, 1]")
            predictions.append(prediction)
        return np.vstack(predictions)

    def predict_proba(self, X: Iterable[Iterable[float]] | np.ndarray) -> np.ndarray:
        component = self.component_predictions(X)
        return np.average(component, axis=0, weights=self.weights)

    def predict_with_disagreement(
        self, X: Iterable[Iterable[float]] | np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        component = self.component_predictions(X)
        return np.average(component, axis=0, weights=self.weights), np.std(component, axis=0)
