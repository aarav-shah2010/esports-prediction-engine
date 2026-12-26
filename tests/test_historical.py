import unittest
from datetime import timezone

from esports_engine.historical import settled_rows_to_matches


class HistoricalTests(unittest.TestCase):
    def test_binary_winner_rows_become_labels_and_scalar_rows_are_ignored(self):
        rows = [
            {"event_ticker": "E1", "result": "yes", "title": "Will Team A win the Team A vs. Team B CS2 match?", "close_time": "2026-07-01T12:00:00Z"},
            {"event_ticker": "E1", "result": "no", "title": "Will Team B win the Team A vs. Team B CS2 match?", "close_time": "2026-07-01T12:00:00Z"},
            {"event_ticker": "E2", "result": "scalar", "title": "Total maps", "close_time": "2026-07-01T12:00:00Z"},
        ]
        matches = settled_rows_to_matches(rows, game="CS2")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].winner, "Team A")
        self.assertEqual(matches[0].close_time.tzinfo, timezone.utc)

    def test_accepts_title_case_variants_without_normalizing_entities(self):
        rows = [
            {"event_ticker": "E1", "result": "yes", "title": "Will Team A win the Team A vs. Team B Valorant match?", "close_time": "2026-08-01T12:00:00Z"},
            {"event_ticker": "E1", "result": "no", "title": "Will Team B win the Team A vs. Team B Valorant match?", "close_time": "2026-08-01T12:00:00Z"},
        ]
        matches = settled_rows_to_matches(rows, game="VALORANT")
        self.assertEqual(len(matches), 1)
        self.assertEqual((matches[0].team_a, matches[0].team_b, matches[0].winner), ("Team A", "Team B", "Team A"))

    def test_deduplicates_overlapping_market_pages_before_grouping_legs(self):
        rows = [
            {"ticker": "YES-E1", "event_ticker": "E1", "result": "yes", "title": "Will Team A win the Team A vs. Team B CS2 match?", "close_time": "2026-08-01T12:00:00Z"},
            {"ticker": "YES-E1", "event_ticker": "E1", "result": "yes", "title": "Will Team A win the Team A vs. Team B CS2 match?", "close_time": "2026-08-01T12:00:00Z"},
            {"ticker": "NO-E1", "event_ticker": "E1", "result": "no", "title": "Will Team B win the Team A vs. Team B CS2 match?", "close_time": "2026-08-01T12:00:00Z"},
        ]
        self.assertEqual(len(settled_rows_to_matches(rows, game="CS2")), 1)


if __name__ == "__main__":
    unittest.main()
