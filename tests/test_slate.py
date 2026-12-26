import sys
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, "src")

from esports_engine import (  # noqa: E402
    NormalizedFixture,
    build_daily_slate,
    contracts_and_fixtures_to_daily_candidates,
    contracts_to_daily_candidates,
)
from esports_engine.schemas import MarketContract  # noqa: E402


class SlateTests(unittest.TestCase):
    def test_daily_slate_keeps_rejected_reasons_and_eligible_matches(self):
        generated = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        common = {
            "title": "valorant",
            "tournament": "Cup",
            "team_a_id": "a",
            "team_a_name": "Alpha",
            "team_b_id": "b",
            "team_b_name": "Beta",
            "scheduled_start": "2026-08-03T18:00:00+00:00",
            "match_format": "BO3",
            "map_context": "veto pending",
            "captured_at": "2026-08-03T10:00:00+00:00",
            "mapping_confirmed": True,
            "lineup_status": "CONFIRMED",
        }
        candidates = [
            {**common, "match_id": "m1"},
            {**common, "match_id": "m2", "lineup_status": "UNCONFIRMED"},
            {**common, "match_id": "m3", "status": "canceled"},
            {**common, "match_id": "m4", "mapping_confirmed": False},
        ]
        slate = build_daily_slate(candidates, target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(slate.matches), 4)
        self.assertEqual([match.match_id for match in slate.eligible], ["m1"])
        self.assertIn("lineup", slate.matches[1].rejection_reason)
        self.assertEqual(len(slate.rejected), 3)

    def test_future_capture_and_other_days_are_not_eligible(self):
        generated = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        candidate = {
            "match_id": "future",
            "title": "cs2",
            "tournament": "Cup",
            "team_a_id": "a",
            "team_a_name": "A",
            "team_b_id": "b",
            "team_b_name": "B",
            "scheduled_start": "2026-08-03T18:00:00+00:00",
            "captured_at": "2026-08-03T13:00:00+00:00",
            "mapping_confirmed": True,
            "lineup_status": "CONFIRMED",
        }
        slate = build_daily_slate([candidate], target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(slate.eligible), 0)
        self.assertIn("future", slate.matches[0].rejection_reason)

    def test_market_contracts_are_deduplicated_and_fail_closed_without_fixture_feed(self):
        generated = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        contracts = [
            MarketContract("polymarket", "series-1", "Valorant: A vs. B (BO3)", event_id="e1", scheduled_time=datetime(2026, 8, 3, 18, tzinfo=timezone.utc), captured_at=generated, participant_a="A", participant_b="B", game_title="Valorant", series_format="BO3", status="open"),
            MarketContract("polymarket", "map-1", "Valorant: A vs. B - Map 1 Winner", event_id="e1", scheduled_time=datetime(2026, 8, 3, 18, tzinfo=timezone.utc), captured_at=generated, participant_a="A", participant_b="B", game_title="Valorant", map_number=1, status="open"),
        ]
        candidates = contracts_to_daily_candidates(contracts, target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(set(candidates[0]["contract_ids"]), {"series-1", "map-1"})
        slate = build_daily_slate(candidates, target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(slate.eligible), 0)
        self.assertIn("mapping", slate.rejected[0].rejection_reason)

    def test_independent_fixture_join_promotes_stable_ids_and_contract_ids(self):
        generated = datetime(2026, 8, 3, 12, tzinfo=timezone.utc)
        contract = MarketContract(
            "polymarket", "market-1", "Valorant: Alpha vs. Beta (BO3)", event_id="event-1",
            scheduled_time=datetime(2026, 8, 3, 18, tzinfo=timezone.utc), captured_at=generated,
            participant_a="Alpha", participant_b="Beta", game_title="Valorant", series_format="BO3", status="open",
        )
        fixture = NormalizedFixture(
            source_id="licensed-fixtures", title="valorant", match_id="fixture-1", series_id="series-1",
            tournament_id="cup-1", tournament_name="Independent Cup", team_a_id="team-a", team_a_name="Alpha",
            team_b_id="team-b", team_b_name="Beta", scheduled_start=datetime(2026, 8, 3, 18, tzinfo=timezone.utc),
            captured_at=datetime(2026, 8, 3, 10, tzinfo=timezone.utc), lineup_status="CONFIRMED",
            roster_a=("p1", "p2"), roster_b=("p3", "p4"), match_format="BO3",
        )
        candidates = contracts_and_fixtures_to_daily_candidates([contract], [fixture], target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(candidates), 1)
        self.assertTrue(candidates[0]["mapping_confirmed"])
        self.assertEqual(candidates[0]["team_a_id"], "team-a")
        self.assertEqual(candidates[0]["contract_ids"], ("market-1",))
        slate = build_daily_slate(candidates, target_day=date(2026, 8, 3), generated_at=generated)
        self.assertEqual(len(slate.eligible), 1)
        self.assertEqual(slate.eligible[0].contract_ids, ("market-1",))


if __name__ == "__main__":
    unittest.main()
