import unittest
import tempfile
from datetime import datetime, timedelta, timezone

from esports_engine import (
    FeaturePipelineError,
    GoldFeatureStore,
    NumpyLogisticModel,
    PointInTimeFeaturePipeline,
    PreMatchForecaster,
    SelectivePredictionGate,
    SlateMatch,
)
from esports_engine.structured_data import NormalizedFixture, NormalizedGameRecord


class FeaturePipelineTests(unittest.TestCase):
    def setUp(self):
        self.t0 = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        self.as_of = datetime(2026, 1, 4, 12, tzinfo=timezone.utc)
        self.fixture = NormalizedFixture(
            source_id="licensed-fixture",
            title="cs2",
            match_id="upcoming-1",
            series_id="s1",
            tournament_id="t1",
            tournament_name="Research Cup",
            team_a_id="alpha-id",
            team_a_name="Alpha",
            team_b_id="beta-id",
            team_b_name="Beta",
            scheduled_start=datetime(2026, 1, 6, 12, tzinfo=timezone.utc),
            captured_at=datetime(2026, 1, 4, 10, tzinfo=timezone.utc),
            lineup_status="CONFIRMED",
            roster_a=("a1", "a2"),
            roster_b=("b1", "b2"),
            match_format="BO3",
            map_context="Mirage",
            patch="1.2",
        )
        self.slate = SlateMatch(
            match_id="upcoming-1",
            title="cs2",
            tournament="Research Cup",
            team_a_id="alpha-id",
            team_a_name="Alpha",
            team_b_id="beta-id",
            team_b_name="Beta",
            scheduled_start=self.fixture.scheduled_start,
            match_format="BO3",
            map_context="Mirage",
            lineup_status="CONFIRMED",
            mapping_confirmed=True,
            captured_at=self.fixture.captured_at,
            contract_ids=("market-1",),
            roster_a=self.fixture.roster_a,
            roster_b=self.fixture.roster_b,
            patch="1.2",
        )

    def _record(self, game_id, played_at, captured_at, winner_id="alpha-id"):
        return NormalizedGameRecord(
            source_id="licensed-history",
            title="cs2",
            match_id=f"series-{game_id}",
            game_id=game_id,
            series_id="history-series",
            tournament_id="history-tournament",
            team_a_id="alpha-id",
            team_a_name="Alpha",
            team_b_id="beta-id",
            team_b_name="Beta",
            winner_id=winner_id,
            played_at=played_at,
            captured_at=captured_at,
            map_name="Mirage",
            patch="1.2",
            roster_a=("a1", "a2"),
            roster_b=("b1", "b2"),
        )

    def test_build_uses_two_clocks_and_produces_immutable_game_only_snapshot(self):
        pipeline = PointInTimeFeaturePipeline()
        pipeline.add_records(
            (
                self._record("old", self.t0, self.t0 + timedelta(hours=1)),
                # The result happened before the decision, but the source was
                # captured afterward; it must not leak into the vector.
                self._record("late-backfill", self.t0 + timedelta(days=1), self.as_of + timedelta(hours=1), "beta-id"),
                self._record("future", self.as_of + timedelta(hours=1), self.as_of, "beta-id"),
            )
        )
        bundle = pipeline.build(self.fixture, self.as_of)
        self.assertEqual(bundle.match_id, "upcoming-1")
        self.assertEqual(set(bundle.feature_snapshot), set(PointInTimeFeaturePipeline.FEATURE_NAMES))
        self.assertEqual(bundle.feature_snapshot["format_best_of"], 3.0)
        self.assertEqual(bundle.feature_snapshot["patch_known"], 1.0)
        self.assertEqual(bundle.feature_snapshot["schedule_density_7d_a"], 1.0)
        self.assertEqual(bundle.feature_snapshot["schedule_density_7d_b"], 1.0)
        self.assertEqual(bundle.source_ids, ("licensed-fixture", "licensed-history"))
        with self.assertRaises(TypeError):
            bundle.feature_snapshot["form_a"] = 0.5

    def test_pipeline_freezes_through_forecaster_and_rejects_mismatched_fixture(self):
        pipeline = PointInTimeFeaturePipeline()
        pipeline.add_record(self._record("old", self.t0, self.t0 + timedelta(hours=1)))
        names = PointInTimeFeaturePipeline.FEATURE_NAMES
        matrix = [[0.0] * len(names), [1.0] * len(names), [-1.0] * len(names), [0.5] * len(names)]
        model = NumpyLogisticModel(epochs=200, feature_names=names).fit(matrix, [0, 1, 0, 1])
        forecaster = PreMatchForecaster(
            model,
            feature_names=names,
            model_version="cs2-pit-v1",
            gate=SelectivePredictionGate(max_interval_width=1.0),
        )
        result = pipeline.freeze(forecaster, self.slate, self.fixture, as_of=self.as_of)
        self.assertEqual(result.record.status, "FROZEN")
        self.assertEqual(result.record.prediction_timestamp, self.as_of)
        self.assertIn(self.fixture.captured_at, result.record.feature_timestamps)
        self.assertEqual(result.record.source_ids[0], "licensed-fixture")
        self.assertNotIn("price", result.record.feature_snapshot)
        with self.assertRaises(FeaturePipelineError):
            pipeline.freeze(forecaster, self.slate, NormalizedFixture(**{**self.fixture.__dict__, "match_id": "other"}), as_of=self.as_of)

    def test_future_fixture_capture_and_started_fixture_fail_closed(self):
        pipeline = PointInTimeFeaturePipeline()
        future_capture = NormalizedFixture(**{**self.fixture.__dict__, "captured_at": self.as_of + timedelta(minutes=1)})
        with self.assertRaises(FeaturePipelineError):
            pipeline.build(future_capture, self.as_of)
        started = NormalizedFixture(**{**self.fixture.__dict__, "scheduled_start": self.as_of})
        with self.assertRaises(FeaturePipelineError):
            pipeline.build(started, self.as_of)

    def test_gold_feature_store_is_append_only_and_replays_bundle(self):
        pipeline = PointInTimeFeaturePipeline()
        bundle = pipeline.build(self.fixture, self.as_of)
        with tempfile.TemporaryDirectory() as directory:
            store = GoldFeatureStore(f"{directory}/gold.jsonl")
            self.assertTrue(store.append(bundle, title=self.fixture.title, tournament=self.fixture.tournament_name, scheduled_start=self.fixture.scheduled_start))
            self.assertFalse(store.append(bundle, title=self.fixture.title, tournament=self.fixture.tournament_name, scheduled_start=self.fixture.scheduled_start))
            record = store.records()[0]
            self.assertEqual(record.bundle.feature_snapshot, bundle.feature_snapshot)
            self.assertEqual(record.bundle.feature_timestamps, bundle.feature_timestamps)


if __name__ == "__main__":
    unittest.main()
