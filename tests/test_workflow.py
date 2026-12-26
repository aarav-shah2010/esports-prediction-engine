import tempfile
import unittest
from datetime import datetime, timezone

from esports_engine import (
    DailyPredictionWorkflow,
    GoldFeatureStore,
    NumpyLogisticModel,
    PointInTimeFeaturePipeline,
    PredictionLogStore,
    PreMatchForecaster,
    SelectivePredictionGate,
    SlateMatch,
    TitleModelRegistry,
    build_daily_slate,
)
from esports_engine.structured_data import NormalizedFixture


class WorkflowTests(unittest.TestCase):
    def _fixture(self):
        return NormalizedFixture(
            source_id="fixture-feed",
            title="cs2",
            match_id="m1",
            series_id="s1",
            tournament_id="t1",
            tournament_name="Cup",
            team_a_id="a",
            team_a_name="Alpha",
            team_b_id="b",
            team_b_name="Beta",
            scheduled_start=datetime(2026, 8, 4, 18, tzinfo=timezone.utc),
            captured_at=datetime(2026, 8, 4, 10, tzinfo=timezone.utc),
            lineup_status="CONFIRMED",
            roster_a=("a1",),
            roster_b=("b1",),
            match_format="BO3",
        )

    def test_freezes_eligible_rows_and_retries_without_duplicate_events(self):
        fixture = self._fixture()
        slate = build_daily_slate([fixture.as_slate_candidate(contract_ids=("c1",))], target_day=datetime(2026, 8, 4, tzinfo=timezone.utc).date(), generated_at=datetime(2026, 8, 4, 12, tzinfo=timezone.utc))
        names = PointInTimeFeaturePipeline.FEATURE_NAMES
        model = NumpyLogisticModel(epochs=100, feature_names=names).fit([[0.0] * len(names), [1.0] * len(names)], [0, 1])
        forecaster = PreMatchForecaster(model, feature_names=names, model_version="cs2-v1", gate=SelectivePredictionGate(max_interval_width=1.0))
        registry = TitleModelRegistry({"cs2": forecaster})
        pipeline = PointInTimeFeaturePipeline()
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(f"{directory}/predictions.jsonl")
            feature_store = GoldFeatureStore(f"{directory}/gold.jsonl")
            workflow = DailyPredictionWorkflow(registry=registry, feature_pipeline=pipeline, log_store=store, feature_store=feature_store)
            first = workflow.freeze_slate(slate, [fixture], prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc))
            second = workflow.freeze_slate(slate, [fixture], prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc))
            self.assertEqual((first.attempted, first.frozen, first.rejected, first.skipped), (1, 1, 0, 0))
            self.assertEqual((second.attempted, second.frozen, second.rejected, second.skipped), (1, 1, 0, 0))
            self.assertEqual(len(store.events()), 1)
            self.assertEqual(len(feature_store.records()), 1)

    def test_missing_fixture_is_rejected_without_fabricating_probability(self):
        fixture = self._fixture()
        slate = build_daily_slate([fixture.as_slate_candidate(contract_ids=("c1",))], target_day=fixture.scheduled_start.date(), generated_at=datetime(2026, 8, 4, 12, tzinfo=timezone.utc))
        names = PointInTimeFeaturePipeline.FEATURE_NAMES
        model = NumpyLogisticModel(epochs=50, feature_names=names).fit([[0.0] * len(names), [1.0] * len(names)], [0, 1])
        registry = TitleModelRegistry({"cs2": PreMatchForecaster(model, feature_names=names, model_version="cs2-v1")})
        with tempfile.TemporaryDirectory() as directory:
            run = DailyPredictionWorkflow(registry=registry, feature_pipeline=PointInTimeFeaturePipeline(), log_store=PredictionLogStore(f"{directory}/predictions.jsonl")).freeze_slate(slate, [], prediction_timestamp=datetime(2026, 8, 4, 12, tzinfo=timezone.utc))
        self.assertEqual(run.frozen, 0)
        self.assertEqual(run.rejected, 1)
        self.assertIn("fixture is missing", run.errors[0])


if __name__ == "__main__":
    unittest.main()
