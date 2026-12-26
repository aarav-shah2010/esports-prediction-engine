import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from esports_engine.feature_pipeline import PointInTimeFeaturePipeline
from esports_engine.replays import ParsedReplay, ReplayArchive, ReplayError, ReplayProvenance
from esports_engine.structured_data import NormalizedFixture


class StubParser:
    parser_name = "legal-export-stub"
    parser_version = "1.2.0"

    def __init__(self, played_at):
        self.played_at = played_at

    def parse(self, payload):
        return ParsedReplay(
            title="cs2", match_id="match-1", game_id="game-1", series_id="series-1",
            tournament_id="cup-1", tournament_stage="semifinal", team_a_id="a",
            team_a_name="Alpha", team_b_id="b", team_b_name="Beta", winner_id="a",
            played_at=self.played_at, map_name="Mirage", side_a="CT", side_b="T",
            patch="1.0", roster_a=("a1",), roster_b=("b1",), roles={"a1": "rifler"},
            draft=("Mirage",), match_format="BO3",
        )


class ReplayBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.played = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        self.prediction = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)
        self.fixture = NormalizedFixture(
            source_id="fixture", title="cs2", match_id="future", series_id="future-series",
            tournament_id="cup-2", tournament_name="Cup", team_a_id="a", team_a_name="Alpha",
            team_b_id="b", team_b_name="Beta", scheduled_start=self.prediction + timedelta(days=1),
            captured_at=self.prediction - timedelta(hours=1), lineup_status="CONFIRMED",
            roster_a=("a1",), roster_b=("b1",), match_format="BO3", patch="1.0",
        )

    def provenance(self, captured_at):
        return ReplayProvenance("licensed-replays", "https://example.test/replays/1", captured_at, "licensed", "model research", "retain 30 days")

    def test_archive_preserves_raw_hash_parser_version_and_game_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = ReplayArchive(directory)
            item = archive.ingest(b"lawful replay export", StubParser(self.played), self.provenance(self.played + timedelta(hours=1)))
            duplicate = archive.ingest(b"lawful replay export", StubParser(self.played), self.provenance(self.played + timedelta(hours=1)))
            record = item.to_game_record()
            self.assertEqual(item.replay_sha256, duplicate.replay_sha256)
            self.assertEqual(record.map_name, "Mirage")
            self.assertEqual(record.patch, "1.0")
            self.assertEqual(record.metadata["parser_version"], "1.2.0")
            self.assertEqual(record.metadata["side_a"], "CT")
            self.assertEqual(len(archive.manifest_path.read_text().splitlines()), 1)

    def test_post_prediction_replay_capture_cannot_enter_pre_match_features(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = ReplayArchive(directory)
            late = archive.ingest(b"late replay", StubParser(self.played), self.provenance(self.prediction + timedelta(minutes=1)))
            early = archive.ingest(b"early replay", StubParser(self.played), self.provenance(self.prediction - timedelta(minutes=1)))
            pipeline = PointInTimeFeaturePipeline()
            pipeline.add_records((late.to_game_record(), early.to_game_record()))
            bundle = pipeline.build(self.fixture, self.prediction)
            control = PointInTimeFeaturePipeline()
            control.add_record(early.to_game_record())
            self.assertEqual(bundle.feature_snapshot, control.build(self.fixture, self.prediction).feature_snapshot)
            self.assertNotIn(self.prediction + timedelta(minutes=1), bundle.feature_timestamps)

    def test_unapproved_or_naive_provenance_fails_closed(self):
        with self.assertRaises(ReplayError):
            ReplayProvenance("source", "https://example.test", self.prediction, "unknown", "research")
        with self.assertRaises(ReplayError):
            ReplayProvenance("source", "https://example.test", self.prediction.replace(tzinfo=None), "licensed", "research")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ReplayError):
                ReplayArchive(directory).ingest(
                    b"impossible early capture", StubParser(self.played),
                    self.provenance(self.played - timedelta(seconds=1)),
                )


if __name__ == "__main__":
    unittest.main()
