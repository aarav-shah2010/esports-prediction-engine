import unittest

from esports_engine.evaluation import (
    ReleaseGateReport,
    assert_point_in_time,
    bootstrap_accuracy_ci,
    bootstrap_mean_ci,
    evaluate_release_gate,
    run_walk_forward,
    tournament_aware_walk_forward_folds,
    walk_forward_folds,
)
from esports_engine.models import NumpyLogisticModel
from esports_engine.calibration import SelectivePredictionGate
import numpy as np


class EvaluationTests(unittest.TestCase):
    def test_walk_forward_folds_are_temporal_and_embargoed(self):
        folds = walk_forward_folds(30, train_size=10, calibration_size=5, test_size=5, step=5, embargo=2)
        self.assertEqual(folds[0].train, tuple(range(10)))
        self.assertEqual(folds[0].calibration, tuple(range(10, 15)))
        self.assertEqual(folds[0].test, tuple(range(17, 22)))
        self.assertLess(max(folds[0].calibration), min(folds[0].test))
        with self.assertRaisesRegex(ValueError, "duplicate test rows"):
            walk_forward_folds(30, train_size=10, calibration_size=5, test_size=5, step=4)

    def test_future_features_fail_closed(self):
        assert_point_in_time([1, 2, 3], 3)
        with self.assertRaises(ValueError):
            assert_point_in_time([1, 4], 3)

    def test_ci_is_reproducible_and_release_report_exposes_failed_gates(self):
        self.assertEqual(bootstrap_mean_ci([1, 2, 3], seed=11), bootstrap_mean_ci([1, 2, 3], seed=11))
        report = ReleaseGateReport(10, 2, 0.9, 0.01, 0.1, 0.1, True, 0.1, 0.2, 0.3)
        self.assertFalse(report.passes)
        self.assertIn("paper_decisions", report.failed_gates())

    def test_accuracy_ci_is_reproducible_and_can_resample_tournaments(self):
        probabilities = [0.9, 0.8, 0.2, 0.1]
        labels = [1, 1, 0, 1]
        groups = ["t1", "t1", "t2", "t2"]
        first = bootstrap_accuracy_ci(probabilities, labels, groups=groups, seed=19, samples=300)
        self.assertEqual(first, bootstrap_accuracy_ci(probabilities, labels, groups=groups, seed=19, samples=300))
        self.assertLessEqual(first[0], first[1])
        with self.assertRaises(ValueError):
            bootstrap_accuracy_ci(probabilities, labels, accepted=[False] * 4)

    def test_walk_forward_fits_and_calibrates_only_within_each_fold(self):
        X = np.arange(20, dtype=float).reshape(-1, 1)
        y = (X[:, 0] >= 10).astype(float)
        result = run_walk_forward(
            X,
            y,
            model_factory=lambda: NumpyLogisticModel(epochs=50, feature_names=["rating_difference"]),
            train_size=8,
            calibration_size=4,
            test_size=4,
            step=4,
            gate=SelectivePredictionGate(require_lineup_confirmation=False, max_interval_width=1.0, min_confidence=0.5),
        )
        self.assertEqual(len(result.probabilities), 8)
        self.assertEqual(len(result.fold_ids), 8)
        self.assertGreaterEqual(result.coverage, 0.0)
        self.assertLessEqual(result.coverage, 1.0)
        with self.assertRaises(ValueError):
            run_walk_forward(
                X,
                y,
                timestamps=np.arange(20, dtype=float)[::-1],
                model_factory=lambda: NumpyLogisticModel(epochs=10),
                train_size=8,
                calibration_size=4,
                test_size=4,
            )
        with self.assertRaises(ValueError):
            run_walk_forward(X, y, model_factory=lambda: NumpyLogisticModel(), train_size=18, calibration_size=2, test_size=2)

    def test_tournament_aware_folds_remove_groups_seen_before_test(self):
        groups = ["t1"] * 6 + ["t2"] * 6
        folds = tournament_aware_walk_forward_folds(groups, train_size=4, calibration_size=2, test_size=3, step=3)
        self.assertTrue(folds)
        for fold in folds:
            prior = {groups[index] for index in (*fold.train, *fold.calibration)}
            self.assertTrue(prior.isdisjoint({groups[index] for index in fold.test}))
        self.assertEqual(folds[0].test, (6, 7, 8))

    def test_grouped_runner_accepts_explicit_tournament_groups(self):
        X = np.arange(12, dtype=float).reshape(-1, 1)
        y = (X[:, 0] >= 6).astype(float)
        groups = ["t1"] * 6 + ["t2"] * 6
        result = run_walk_forward(
            X,
            y,
            model_factory=lambda: NumpyLogisticModel(epochs=30, feature_names=["rating_difference"]),
            train_size=4,
            calibration_size=2,
            test_size=3,
            step=3,
            groups=groups,
            gate=SelectivePredictionGate(require_lineup_confirmation=False, max_interval_width=1.0, min_confidence=0.5),
        )
        self.assertEqual(len(result.probabilities), 3)

    def test_release_gate_is_computed_from_sealed_evaluation_and_contributions(self):
        evaluation = run_walk_forward(
            np.asarray([[-3], [-2], [1], [2], [-3], [-2], [1], [2]], dtype=float),
            [0, 0, 1, 1, 0, 0, 1, 1],
            model_factory=lambda: NumpyLogisticModel(epochs=20, feature_names=["rating_difference"]),
            train_size=4,
            calibration_size=2,
            test_size=2,
            gate=SelectivePredictionGate(require_lineup_confirmation=False, max_interval_width=1.0, min_confidence=0.5),
        )
        report = evaluate_release_gate(
            evaluation,
            paper_decisions=len(evaluation.probabilities),
            calendar_days=3,
            roi_values=[0.1] * sum(evaluation.accepted),
            brier_elo=0.5,
            brier_market=0.5,
            profit_contributions={
                "title": {"cs2": 0.2, "dota2": 0.1},
                "team": {"a": 0.2, "b": 0.1},
                "tournament": {"t1": 0.2, "t2": 0.1},
                "price_bucket": {"low": 0.2, "high": 0.1},
            },
            bootstrap_samples=100,
        )
        self.assertEqual(report.accepted_decisions, len(evaluation.probabilities))
        self.assertTrue(report.accuracy_ci_lower <= report.accuracy_ci_upper)
        self.assertAlmostEqual(report.max_profit_concentration, 2 / 3)
        self.assertIn("paper_decisions", report.failed_gates())

    def test_release_gate_rejects_unrelated_or_incomplete_paper_evidence(self):
        evaluation = run_walk_forward(
            np.asarray([[-3], [-2], [1], [2], [-3], [-2], [1], [2]], dtype=float),
            [0, 0, 1, 1, 0, 0, 1, 1],
            model_factory=lambda: NumpyLogisticModel(epochs=20, feature_names=["rating_difference"]),
            train_size=4,
            calibration_size=2,
            test_size=2,
        )
        with self.assertRaisesRegex(ValueError, "sealed prospective evaluation"):
            evaluate_release_gate(
                evaluation, paper_decisions=500, calendar_days=90,
                roi_values=[0.1] * sum(evaluation.accepted), brier_elo=0.5, brier_market=0.5,
            )
        with self.assertRaisesRegex(ValueError, "one after-cost return"):
            evaluate_release_gate(
                evaluation, paper_decisions=len(evaluation.probabilities), calendar_days=90,
                roi_values=[0.1], brier_elo=0.5, brier_market=0.5,
            )

    def test_missing_concentration_dimensions_fail_closed(self):
        report = ReleaseGateReport(
            500, 90, 0.9, 0.01, 0.1, 0.1, True, 0.01, 0.2, 0.2,
            accepted_decisions=100, accuracy_ci_lower=0.86, accuracy_ci_upper=0.94,
        )
        self.assertFalse(report.passes)
        self.assertIn("profit_concentration_dimensions", report.failed_gates())

    def test_group_bootstrap_weights_observations_not_cluster_means(self):
        # A one-row perfect tournament and a nine-row failed tournament have
        # 10% observed accuracy, not the 50% produced by averaging group means.
        probabilities = [0.9] + [0.9] * 9
        labels = [1] + [0] * 9
        groups = ["tiny"] + ["large"] * 9
        low, high = bootstrap_accuracy_ci(probabilities, labels, groups=groups, samples=1000, seed=3)
        self.assertLessEqual(low, 0.1)
        self.assertGreaterEqual(high, 0.1)


if __name__ == "__main__":
    unittest.main()
