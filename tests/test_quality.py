import unittest

from esports_engine.quality import inspect_market_rows, inspect_match_rows
from esports_engine.source_health import SourceHealthEvent, SourceHealthMonitor
from esports_engine.readiness import DataReadinessAssessment
from esports_engine.structured_data import StructuredDataError, normalize_opendota_match, normalize_opendota_pages, normalize_pandascore_fixture, normalize_pandascore_fixture_pages, normalize_pandascore_match
from esports_engine.schemas import ApiPage
from datetime import datetime, timezone


class QualityTests(unittest.TestCase):
    def test_quality_report_catches_duplicates_and_invalid_prices(self):
        report = inspect_market_rows([
            {"ticker": "a", "title": "x", "yes_bid_dollars": "0.3", "yes_ask_dollars": "0.4"},
            {"ticker": "a", "title": "x", "yes_bid_dollars": "2.0", "yes_ask_dollars": "0.4"},
        ])
        self.assertEqual(report.total, 2)
        self.assertEqual(report.valid, 1)
        self.assertEqual(report.pass_rate, 0.5)
        self.assertTrue(any(issue.code == "duplicate_id" for issue in report.issues))

    def test_quality_report_rejects_invalid_or_naive_timestamps(self):
        report = inspect_market_rows([
            {"ticker": "bad", "title": "x", "open_time": "not-a-time", "close_time": "2026-08-01T00:00:00Z"},
            {"ticker": "naive", "title": "x", "open_time": "2026-08-01T00:00:00", "close_time": "2026-08-01T01:00:00Z"},
        ])
        self.assertEqual(report.valid, 0)
        self.assertEqual({issue.code for issue in report.issues}, {"invalid_timestamp", "naive_timestamp"})

    def test_match_quality_report_rejects_bad_entities_scores_and_ties(self):
        report = inspect_match_rows([
            {"match_id": "m1", "team_a": "A", "team_b": "B", "winner": "C", "played_at": "2026-08-01T00:00:00Z"},
            {"match_id": "m1", "team_a": "A", "team_b": "A", "winner": "A", "played_at": "2026-08-01T00:00:00Z", "score_a": 1, "score_b": 1},
        ])
        self.assertEqual(report.valid, 0)
        self.assertTrue(any(issue.code == "winner_not_participant" for issue in report.issues))
        self.assertTrue(any(issue.code == "duplicate_id" for issue in report.issues))
        self.assertTrue(any(issue.code == "tied_score" for issue in report.issues))

    def test_source_health_summarizes_failures_without_urls_or_secrets(self):
        monitor = SourceHealthMonitor()
        now = datetime(2026, 8, 3, tzinfo=timezone.utc)
        monitor.record(SourceHealthEvent("kalshi", now, True, 20.0, row_count=4))
        monitor.record(SourceHealthEvent("kalshi", now, False, 100.0, error_code="dns"))
        summary = monitor.summaries()[0]
        self.assertEqual((summary.requests, summary.successes, summary.failures, summary.rows), (2, 1, 1, 4))
        self.assertEqual(summary.last_failure_code, "dns")
        self.assertFalse(summary.healthy)

    def test_data_readiness_requires_all_title_entry_checks(self):
        assessment = DataReadinessAssessment("CS2", 10000, 3000, True, True, True, True, 100)
        self.assertTrue(assessment.eligible)
        incomplete = DataReadinessAssessment("VALORANT", 500, 100, True, True, False, False, 54)
        self.assertFalse(incomplete.eligible)
        self.assertIn("roster_history", incomplete.missing)
        self.assertAlmostEqual(incomplete.score, 2 / 6)

    def test_pandascore_normalizer_preserves_games_rosters_patch_and_capture_time(self):
        captured = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        payload = {
            "id": 77,
            "status": "finished",
            "begin_at": "2026-08-01T10:00:00Z",
            "match_type": "best_of",
            "number_of_games": 3,
            "winner": {"id": 10},
            "videogame": {"slug": "csgo"},
            "serie": {"id": 5},
            "tournament": {"id": 6},
            "opponents": [
                {"opponent": {"id": 10, "name": "Alpha", "players": [{"id": 1}, {"id": 2}], "position": 1}},
                {"opponent": {"id": 20, "name": "Beta", "players": [{"id": 3}, {"id": 4}], "position": 2}},
            ],
            "games": [
                {"id": 101, "begin_at": "2026-08-01T10:00:00Z", "winner": {"id": 10}, "map": {"name": "Mirage"}, "version": "1.40"},
                {"id": 102, "begin_at": "2026-08-01T11:00:00Z", "winner": {"id": 20}, "map": {"name": "Nuke"}, "version": "1.40"},
                {"id": 103, "begin_at": "2026-08-01T12:00:00Z"},
            ],
        }
        rows = normalize_pandascore_match(payload, captured)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].map_name, "Mirage")
        self.assertEqual(rows[0].patch, "1.40")
        self.assertEqual(rows[0].roster_a, ("1", "2"))
        self.assertEqual(rows[0].captured_at, captured)
        self.assertEqual(rows[1].winner_id, "20")
        self.assertEqual(rows[0].as_observation(use_ids=True).team_a, "10")

    def test_pandascore_normalizer_rejects_ambiguous_or_cancelled_matches(self):
        captured = datetime(2026, 8, 3, tzinfo=timezone.utc)
        with self.assertRaises(StructuredDataError):
            normalize_pandascore_match({"id": 1, "status": "finished", "opponents": []}, captured)
        with self.assertRaises(StructuredDataError):
            normalize_pandascore_match({"id": 1, "status": "canceled"}, captured)

    def test_pandascore_fixture_normalizer_keeps_upcoming_rosters_without_a_winner(self):
        captured = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        fixture = normalize_pandascore_fixture({
            "id": 88,
            "status": "scheduled",
            "begin_at": "2026-08-04T18:00:00Z",
            "match_type": "best_of",
            "number_of_games": 3,
            "videogame": {"slug": "valorant"},
            "serie": {"id": 9},
            "tournament": {"id": 10, "name": "Independent Cup"},
            "opponents": [
                {"opponent": {"id": 1, "name": "Alpha", "players": [{"id": 11}, {"id": 12}], "position": 1}},
                {"opponent": {"id": 2, "name": "Beta", "players": [{"id": 21}, {"id": 22}], "position": 2}},
            ],
        }, captured)
        self.assertEqual(fixture.lineup_status, "CONFIRMED")
        self.assertEqual(fixture.roster_a, ("11", "12"))
        self.assertEqual(fixture.match_format, "BO3")
        self.assertEqual(fixture.as_slate_candidate()["mapping_confirmed"], True)

    def test_fixture_batch_keeps_rejection_reasons(self):
        captured = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        page = ApiPage({"data": [{"id": 1, "status": "canceled"}, {"id": 2, "status": "scheduled", "begin_at": "2026-08-04T18:00:00Z", "opponents": []}]}, captured)
        result = normalize_pandascore_fixture_pages([page])
        self.assertEqual((result.pages, result.raw_rows, result.normalized_rows), (1, 2, 0))
        self.assertEqual(len(result.issues), 2)

    def test_opendota_normalizer_uses_point_in_time_epoch_and_side_rosters(self):
        captured = datetime(2026, 8, 3, tzinfo=timezone.utc)
        row = {
            "match_id": 123,
            "start_time": 1785578400,
            "radiant_team_id": 10,
            "radiant_name": "Radiant",
            "dire_team_id": 20,
            "dire_name": "Dire",
            "radiant_win": False,
            "patch": 7,
            "series_id": 55,
            "leagueid": 66,
            "players": [
                {"account_id": 1, "player_slot": 0},
                {"account_id": 2, "player_slot": 128},
            ],
        }
        normalized = normalize_opendota_match(row, captured)
        self.assertEqual(normalized.winner_id, "20")
        self.assertEqual(normalized.roster_a, ("1",))
        self.assertEqual(normalized.roster_b, ("2",))
        self.assertEqual(normalized.patch, "7")
        self.assertEqual(normalized.as_observation(use_ids=True).winner, "20")

    def test_batch_normalizer_preserves_rejection_reasons(self):
        captured = datetime(2026, 8, 3, tzinfo=timezone.utc)
        valid = {"match_id": 1, "start_time": 1785578400, "radiant_team_id": 10, "dire_team_id": 20, "radiant_win": True}
        invalid = {"match_id": 2, "start_time": 1785578400, "radiant_team_id": None, "dire_team_id": 20, "radiant_win": True}
        result = normalize_opendota_pages([ApiPage({"data": [valid, invalid]}, captured)])
        self.assertEqual((result.pages, result.raw_rows, result.normalized_rows), (1, 2, 1))
        self.assertAlmostEqual(result.acceptance_rate, 0.5)
        self.assertEqual(result.issues[0].record_id, "2")


if __name__ == "__main__":
    unittest.main()
