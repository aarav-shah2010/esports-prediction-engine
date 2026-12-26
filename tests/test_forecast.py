import sys
import tempfile
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, "src")

from esports_engine import (  # noqa: E402
    ForecastError,
    NumpyLogisticModel,
    PreMatchForecaster,
    PredictionLogStore,
    SelectivePredictionGate,
    SlateMatch,
    TitleModelRegistry,
    GameOnlyEnsemble,
)


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.model = NumpyLogisticModel(epochs=250, feature_names=["rating_difference"]).fit(
            [[-3], [-2], [2], [3]], [0, 0, 1, 1]
        )
        self.match = SlateMatch(
            match_id="m1",
            title="cs2",
            tournament="Cup",
            team_a_id="a",
            team_a_name="Alpha",
            team_b_id="b",
            team_b_name="Beta",
            scheduled_start=datetime(2026, 8, 4, 18, tzinfo=timezone.utc),
            match_format="BO3",
            map_context="",
            lineup_status="CONFIRMED",
            mapping_confirmed=True,
            captured_at=datetime(2026, 8, 4, 10, tzinfo=timezone.utc),
        )

    def test_freezes_game_only_prediction_before_market_is_read(self):
        forecaster = PreMatchForecaster(
            self.model,
            feature_names=["rating_difference"],
            model_version="cs2-test-v1",
            gate=SelectivePredictionGate(max_interval_width=1.0),
        )
        result = forecaster.freeze(
            self.match,
            feature_snapshot={"rating_difference": 3},
            prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
            feature_timestamps=[datetime(2026, 8, 4, 11, tzinfo=timezone.utc)],
            influential_factors=["rating_difference"],
            contract_ids=["poly-1"],
        )
        self.assertEqual(result.record.status, "FROZEN")
        self.assertEqual(result.record.action, "WATCH")
        self.assertGreater(result.record.p_game, 0.5)
        self.assertEqual(result.record.market_quote, None)

    def test_future_feature_timestamp_fails_closed(self):
        forecaster = PreMatchForecaster(self.model, feature_names=["rating_difference"], model_version="v1")
        with self.assertRaises(ForecastError):
            forecaster.freeze(
                self.match,
                feature_snapshot={"rating_difference": 3},
                prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
                feature_timestamps=[datetime(2026, 8, 4, 13, tzinfo=timezone.utc)],
            )

    def test_feature_schema_and_recursive_market_keys_fail_closed(self):
        forecaster = PreMatchForecaster(self.model, feature_names=["rating_difference"], model_version="v1")
        with self.assertRaises(ForecastError):
            forecaster.freeze(
                self.match,
                feature_snapshot={"rating_difference": 3, "market": {"price": 0.3}},
                prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
            )

    def test_freeze_and_persist_is_idempotent_and_registry_is_title_specific(self):
        forecaster = PreMatchForecaster(
            self.model,
            feature_names=["rating_difference"],
            model_version="cs2-v1",
            gate=SelectivePredictionGate(max_interval_width=1.0),
        )
        registry = TitleModelRegistry({"Counter-Strike 2": forecaster})
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(f"{directory}/predictions.jsonl")
            kwargs = {
                "feature_snapshot": {"rating_difference": 3},
                "prediction_timestamp": datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
                "log_store": store,
                "prediction_id": "p1",
            }
            first = registry.get("cs2").freeze_and_persist(self.match, **kwargs)
            second = registry.get("CS2").freeze_and_persist(self.match, **kwargs)
            self.assertEqual(first.record.as_dict(), second.record.as_dict())
            self.assertEqual(len(store.events()), 1)
            with self.assertRaises(KeyError):
                registry.get("valorant")

    def test_ensemble_disagreement_reaches_gate_and_registry_contract_is_auditable(self):
        class FixedModel:
            feature_names = ("rating_difference",)

            def __init__(self, probability):
                self.probability = probability

            def fit(self, X, y):
                return self

            def predict_proba(self, X):
                return [self.probability] * len(X)

        ensemble = GameOnlyEnsemble([FixedModel(0.2), FixedModel(0.8)], feature_names=["rating_difference"])
        forecaster = PreMatchForecaster(
            ensemble,
            feature_names=["rating_difference"],
            model_version="cs2-disagreement-v1",
            gate=SelectivePredictionGate(min_confidence=0.5, max_interval_width=1.0, max_disagreement=0.1),
        )
        result = forecaster.freeze(
            self.match,
            feature_snapshot={"rating_difference": 1},
            prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
        )
        self.assertEqual(result.record.status, "REJECTED")
        self.assertIn("model disagreement too high", result.gate_reasons)
        contract = TitleModelRegistry({"cs2": forecaster}).contract("Counter-Strike 2")
        self.assertEqual(contract.title, "cs2")
        self.assertEqual(contract.feature_names, ("rating_difference",))
        self.assertEqual(contract.model_version, "cs2-disagreement-v1")

    def test_forecaster_rejects_model_schema_mismatch_and_new_patch(self):
        with self.assertRaises(ValueError):
            PreMatchForecaster(self.model, feature_names=["rest_days"], model_version="bad")
        forecaster = PreMatchForecaster(
            self.model,
            feature_names=["rating_difference"],
            model_version="cs2-patch-v1",
            gate=SelectivePredictionGate(max_interval_width=1.0, reject_new_patch=True),
        )
        result = forecaster.freeze(
            self.match,
            feature_snapshot={"rating_difference": 1},
            prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc),
            new_patch=True,
        )
        self.assertEqual(result.record.status, "REJECTED")
        self.assertIn("new patch is outside training support", result.gate_reasons)


if __name__ == "__main__":
    unittest.main()
