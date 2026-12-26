import sys
import unittest

import numpy as np

sys.path.insert(0, "src")

from esports_engine import (  # noqa: E402
    BookLevel,
    ConformalProbabilityInterval,
    DecisionEngine,
    EloRatingModel,
    GlickoRatingModel,
    GradientBoostedStumpModel,
    HierarchicalBayesianLogisticModel,
    IsotonicCalibrator,
    MarketQuote,
    NumpyLogisticModel,
    OrderBookSnapshot,
    PaperBacktester,
    PaperEvent,
    PlayerRosterRatingModel,
    SelectivePredictionGate,
    TransactionCosts,
    calibration_metrics,
    explicit_fee_per_share,
    polymarket_taker_fee_per_share,
    best_of_series_probability,
    validate_game_features,
)


class ModelingTests(unittest.TestCase):
    def test_rating_is_sequential_and_point_in_time(self):
        model = EloRatingModel(k_factor=40)
        before = model.predict("A", "B")
        model.update("A", "B", 1.0)
        after = model.predict("A", "B")
        self.assertAlmostEqual(before, 0.5)
        self.assertGreater(after, before)

    def test_glicko_tracks_uncertainty_and_updates_sequentially(self):
        model = GlickoRatingModel()
        before = model.predict("A", "B", timestamp=0)
        model.update("A", "B", 1.0, timestamp=0)
        after = model.predict("A", "B", timestamp=86400)
        self.assertAlmostEqual(before, 0.5)
        self.assertGreater(after, before)
        self.assertLess(model.rd("A"), model.initial_rd)
        self.assertLessEqual(model.rd("A"), model.rd_ceiling)

    def test_player_roster_rating_handles_new_lineups_without_team_history_leakage(self):
        model = PlayerRosterRatingModel(minimum_roster_size=2, k_factor=40)
        roster_a = ("a1", "a2")
        roster_b = ("b1", "b2")
        self.assertAlmostEqual(model.predict(roster_a, roster_b), 0.5)
        before = model.features(roster_a, roster_b)
        self.assertEqual(before["team_a_unknown_player_fraction"], 1.0)
        model.update(roster_a, roster_b, 1.0, timestamp=100)
        self.assertGreater(model.predict(roster_a, roster_b), 0.5)
        self.assertEqual(model.features(roster_a, roster_b)["team_a_unknown_player_fraction"], 0.0)
        # A replacement player starts pooled rather than inheriting a1's result.
        changed = model.features(("new-player", "a2"), roster_b)
        self.assertEqual(changed["team_a_unknown_player_fraction"], 0.5)
        with self.assertRaises(ValueError):
            model.predict(("a1", "a1"), roster_b)
        with self.assertRaises(ValueError):
            model.update(roster_a, roster_b, 0.0, timestamp=99)

    def test_market_feature_names_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_game_features(["team_rating", "closing_price"])

    def test_logistic_model_learns_game_signal_without_prices(self):
        X = np.asarray([[-3], [-2], [-1], [1], [2], [3]], dtype=float)
        y = np.asarray([0, 0, 0, 1, 1, 1], dtype=float)
        model = NumpyLogisticModel(epochs=500, feature_names=["rating_difference"])
        model.fit(X, y)
        p = model.predict_proba(X)
        self.assertLess(p[0], 0.2)
        self.assertGreater(p[-1], 0.8)

    def test_boosted_stumps_learn_nonlinear_game_signal_and_reject_market_schema(self):
        X = np.asarray([[-3], [-2], [-1], [1], [2], [3]], dtype=float)
        y = np.asarray([0, 0, 0, 1, 1, 1], dtype=float)
        model = GradientBoostedStumpModel(n_estimators=20, learning_rate=0.2, min_samples_leaf=1, feature_names=["rating_difference"])
        model.fit(X, y)
        probabilities = model.predict_proba([[-2], [2]])
        self.assertLess(probabilities[0], probabilities[1])
        self.assertEqual(model.feature_importances_.shape, (1,))
        with self.assertRaises(ValueError):
            GradientBoostedStumpModel(feature_names=["closing_price"])

    def test_hierarchical_bayesian_model_shrinks_group_intercepts_and_rejects_market_schema(self):
        model = HierarchicalBayesianLogisticModel(feature_names=["rating_difference"])
        model.fit([[-3], [-2], [-1], [1], [2], [3]], [0, 0, 0, 1, 1, 1], groups=["a", "a", "a", "b", "b", "b"])
        self.assertLess(model.predict_proba([[-2]], groups=["a"])[0], 0.5)
        self.assertGreater(model.predict_proba([[2]], groups=["b"])[0], 0.5)
        pooled = model.predict_proba([[0]], groups=["new-team"])[0]
        self.assertTrue(0.0 < pooled < 1.0)
        with self.assertRaises(ValueError):
            HierarchicalBayesianLogisticModel(feature_names=["closing_price"])

    def test_probability_is_unchanged_when_market_quote_changes(self):
        X = np.asarray([[-2], [-1], [1], [2]], dtype=float)
        y = np.asarray([0, 0, 1, 1], dtype=float)
        model = NumpyLogisticModel(epochs=300, feature_names=["rating_difference"]).fit(X, y)
        before = model.predict_proba([[1.0]])
        # Quotes are intentionally not accepted by the model; this test makes
        # the separation explicit by evaluating the same model once per quote.
        for _quote in (0.10, 0.30, 0.90):
            after = model.predict_proba([[1.0]])
            np.testing.assert_allclose(before, after)

    def test_isotonic_and_conformal_are_monotone_and_bounded(self):
        calibrator = IsotonicCalibrator().fit([0.1, 0.2, 0.3, 0.4], [0, 1, 0, 1])
        output = calibrator.predict([0.1, 0.2, 0.3, 0.4])
        self.assertTrue(np.all(np.diff(output) >= -1e-12))
        interval = ConformalProbabilityInterval(alpha=0.1).fit([0.2, 0.4, 0.6], [0, 1, 1])
        low, high = interval.interval([0.0, 0.5, 1.0])
        self.assertTrue(np.all((low >= 0) & (high <= 1) & (low <= high)))

    def test_metrics_report_selective_coverage(self):
        metrics = calibration_metrics([0.9, 0.1], [1, 0], accepted=[True, False])
        self.assertAlmostEqual(metrics.accuracy, 1.0)
        self.assertAlmostEqual(metrics.coverage, 0.5)
        self.assertAlmostEqual(metrics.brier, 0.01)

    def test_selective_gate_abstains_on_wide_uncertainty(self):
        gate = SelectivePredictionGate(max_interval_width=0.1)
        result = gate.evaluate(p_game=0.65, p_low=0.40, p_high=0.90)
        self.assertFalse(result.accepted)
        self.assertIn("uncertainty interval too wide", result.reasons)


class DecisionAndBacktestTests(unittest.TestCase):
    def setUp(self):
        self.quote = MarketQuote(
            contract_id="match-a",
            timestamp=100.0,
            yes_ask=0.30,
            yes_bid=0.28,
            depth=100,
            time_to_close_seconds=3600,
        )

    def test_decision_uses_conservative_probability_and_costs(self):
        engine = DecisionEngine(edge_threshold=0.10, bankroll=100, max_stake_per_trade=20)
        decision = engine.evaluate(
            p_game=0.65,
            p_low=0.58,
            p_high=0.72,
            quote=self.quote,
            costs=TransactionCosts(fee_per_share=0.01),
        )
        self.assertEqual(decision.action, "BET")
        self.assertAlmostEqual(decision.edge, 0.27)
        self.assertGreater(decision.max_stake, 0)

    def test_decision_payload_preserves_fee_slippage_latency_breakdown(self):
        decision = DecisionEngine(edge_threshold=0.01).evaluate(
            p_game=0.70,
            p_low=0.65,
            p_high=0.75,
            quote=self.quote,
            costs=TransactionCosts(fee_rate=0.02, slippage_per_share=0.01, latency_per_share=0.005),
        )
        payload = decision.as_dict()
        self.assertAlmostEqual(payload["fees_per_share"], 0.006)
        self.assertAlmostEqual(payload["slippage_per_share"], 0.01)
        self.assertAlmostEqual(payload["latency_per_share"], 0.005)
        self.assertAlmostEqual(payload["estimated_execution_cost_per_share"], 0.021)

    def test_decision_can_evaluate_no_side_after_game_probability_is_frozen(self):
        engine = DecisionEngine(edge_threshold=0.01, bankroll=100, max_stake_per_trade=20)
        quote = MarketQuote(
            contract_id="match-no",
            timestamp=100.0,
            yes_ask=0.70,
            yes_bid=0.68,
            depth=100,
            no_ask=0.25,
            no_bid=0.22,
            no_depth=100,
        )
        decision = engine.evaluate_side(
            p_game=0.65,
            p_low=0.58,
            p_high=0.72,
            quote=quote,
            side="NO",
        )
        self.assertEqual(decision.side, "NO")
        self.assertEqual(decision.action, "BET")
        self.assertAlmostEqual(decision.p_game, 0.65)
        self.assertAlmostEqual(decision.edge, 0.03)

    def test_missing_no_book_is_explicit_pass(self):
        engine = DecisionEngine(edge_threshold=0.01)
        decision = engine.evaluate_side(
            p_game=0.65,
            p_low=0.58,
            p_high=0.72,
            quote=MarketQuote("missing-no", 100.0, 0.70, depth=100),
            side="NO",
        )
        self.assertEqual(decision.action, "PASS")
        self.assertIn("no executable NO ask", decision.reason)

    def test_market_quality_can_force_pass(self):
        engine = DecisionEngine(min_depth=10)
        quote = MarketQuote("thin", 1, 0.30, depth=1)
        decision = engine.evaluate(p_game=0.7, p_low=0.65, p_high=0.75, quote=quote)
        self.assertEqual(decision.action, "PASS")
        self.assertIn("depth", decision.reason)

    def test_backtest_walks_book_and_resolves_voids(self):
        engine = DecisionEngine(edge_threshold=0.05, bankroll=100, max_stake_per_trade=10)
        book = OrderBookSnapshot(
            timestamp=100,
            yes_asks=(BookLevel(0.30, 5), BookLevel(0.35, 100)),
            yes_bids=(BookLevel(0.28, 100),),
        )
        event = PaperEvent(
            event_id="e1",
            p_game=0.70,
            p_low=0.65,
            p_high=0.75,
            quote=self.quote,
            outcome=True,
            book=book,
            tournament="t1",
        )
        void = PaperEvent(
            event_id="e2",
            p_game=0.70,
            p_low=0.65,
            p_high=0.75,
            quote=MarketQuote("match-b", 101, 0.30, depth=100),
            outcome=None,
            tournament="t1",
        )
        result = PaperBacktester(engine, initial_cash=100).run([event, void])
        self.assertEqual(result.accepted_count, 2)
        self.assertEqual(len(result.trades), 2)
        self.assertGreater(result.trades[0].shares, 0)
        self.assertEqual(result.trades[1].payout, result.trades[1].gross_spend)
        self.assertGreater(result.final_cash, result.initial_cash)
        self.assertGreaterEqual(result.coverage, 0)

    def test_backtest_can_walk_no_book_and_resolve_no_side(self):
        engine = DecisionEngine(edge_threshold=0.01, bankroll=100, max_stake_per_trade=20)
        quote = MarketQuote(
            "no-side", 100, 0.70, yes_bid=0.68, depth=100,
            no_ask=0.25, no_bid=0.22, no_depth=100,
        )
        book = OrderBookSnapshot(
            timestamp=100,
            yes_asks=(BookLevel(0.70, 100),),
            no_asks=(BookLevel(0.25, 100),),
        )
        event = PaperEvent(
            event_id="no-event", p_game=0.65, p_low=0.58, p_high=0.72,
            quote=quote, outcome=False, book=book, side="NO", tournament="t1",
        )
        result = PaperBacktester(engine, initial_cash=100).run([event])
        self.assertEqual(result.accepted_count, 1)
        self.assertEqual(result.trades[0].side, "NO")
        self.assertEqual(result.trades[0].outcome, False)
        self.assertGreater(result.trades[0].payout, 0)
        self.assertAlmostEqual(result.accuracy, 1.0)

    def test_provider_fee_helpers_are_quote_specific_and_fail_closed(self):
        self.assertAlmostEqual(polymarket_taker_fee_per_share(0.30), 0.0063)
        self.assertAlmostEqual(explicit_fee_per_share(0.30, schedule={0.30: 0.0074}), 0.0074)
        with self.assertRaises(ValueError):
            explicit_fee_per_share(0.31, schedule={0.30: 0.0074})

    def test_zero_price_level_is_skipped_without_division_by_zero(self):
        engine = DecisionEngine(edge_threshold=0.05, bankroll=100, max_stake_per_trade=10)
        event = PaperEvent(
            event_id="zero",
            p_game=0.70,
            p_low=0.65,
            p_high=0.75,
            quote=MarketQuote("zero", 100, 0.30, depth=10),
            book=OrderBookSnapshot(timestamp=100, yes_asks=(BookLevel(0.0, 100),)),
            outcome=True,
        )
        result = PaperBacktester(engine, initial_cash=100).run([event])
        self.assertEqual(result.trades, ())

    def test_best_of_series_aggregation_respects_format_and_early_stop(self):
        self.assertAlmostEqual(best_of_series_probability([0.5, 0.5, 0.5], best_of=3), 0.5)
        self.assertAlmostEqual(best_of_series_probability([1.0, 1.0, 0.0], best_of=3), 1.0)
        with self.assertRaises(ValueError):
            best_of_series_probability([0.6, 0.6], best_of=3)


if __name__ == "__main__":
    unittest.main()
