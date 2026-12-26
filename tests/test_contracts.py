import unittest
from datetime import datetime, timezone

from esports_engine.contracts import ContractResolutionError, ContractResolver
from esports_engine.alignment import MatchAlignmentError, link_contract_to_match
from esports_engine.structured_data import NormalizedGameRecord


class ContractTests(unittest.TestCase):
    def test_kalshi_match_contract_resolves_explicit_question(self):
        contract = ContractResolver.kalshi_match_contract({
            "ticker": "KXCS2GAME-E1-A",
            "event_ticker": "E1",
            "title": "Will Team A win the Team A vs. Team B CS2 match?",
            "status": "open",
            "open_time": "2026-08-03T00:00:00Z",
            "close_time": "2026-08-03T01:00:00Z",
        }, captured_at=datetime(2026, 8, 2, tzinfo=timezone.utc))
        self.assertEqual(contract.event_id, "E1")
        self.assertEqual(contract.close_time.tzinfo, timezone.utc)

    def test_ambiguous_or_non_match_contracts_are_rejected(self):
        with self.assertRaises(ContractResolutionError):
            ContractResolver.kalshi_match_contract({"ticker": "x", "title": "Will Team A win the tournament?"})
        with self.assertRaises(ContractResolutionError):
            ContractResolver.kalshi_match_contract({"ticker": "x", "title": "Will Team C win the Team A vs. Team B CS2 match?"})

    def test_polymarket_match_contract_resolves_json_outcomes_and_tokens(self):
        contract = ContractResolver.polymarket_match_contract({
            "id": "3126560",
            "conditionId": "condition-1",
            "question": "Valorant: FunPlus Phoenix vs JD Gaming - Map 1 Winner",
            "outcomes": '["FunPlus Phoenix", "JD Gaming"]',
            "clobTokenIds": '["yes-token", "no-token"]',
            "startDate": "2026-08-03T00:00:00Z",
            "endDate": "2026-08-06T08:00:00Z",
            "closed": False,
        }, event_id="event-1", captured_at=datetime(2026, 8, 3, tzinfo=timezone.utc))
        self.assertEqual(contract.venue, "polymarket")
        self.assertEqual(contract.map_number, 1)
        self.assertEqual(contract.yes_token_id, "yes-token")
        self.assertEqual(contract.participant_a, "FunPlus Phoenix")
        self.assertEqual(contract.event_id, "event-1")

        series = ContractResolver.polymarket_match_contract({
            "id": "3126636",
            "question": "Valorant: FunPlus Phoenix vs JD Gaming (BO3) - VCT China Stage 2 Play-Ins",
            "outcomes": ["FunPlus Phoenix", "JD Gaming"],
            "clobTokenIds": ["series-yes", "series-no"],
            "startDate": "2026-08-06T08:00:00Z",
            "endDate": "2026-08-06T11:00:00Z",
        }, captured_at=datetime(2026, 8, 3, tzinfo=timezone.utc))
        self.assertEqual(series.series_format, "BO3")
        self.assertIsNone(series.map_number)

    def test_polymarket_props_and_mismatched_outcomes_fail_closed(self):
        base = {
            "id": "x",
            "question": "Valorant: Team A vs Team B - Map 1 Winner",
            "outcomes": ["Team A", "Team B"],
            "clobTokenIds": ["a", "b"],
        }
        with self.assertRaises(ContractResolutionError):
            ContractResolver.polymarket_match_contract({**base, "question": "Games Total: O/U 2.5"})
        with self.assertRaises(ContractResolutionError):
            ContractResolver.polymarket_match_contract({**base, "outcomes": ["Yes", "No"]})

    def test_contract_match_alignment_requires_unique_participant_title_and_time_match(self):
        captured = datetime(2026, 8, 3, tzinfo=timezone.utc)
        contract = ContractResolver.polymarket_match_contract({
            "id": "m-1",
            "question": "Valorant: Team A vs Team B - Map 1 Winner",
            "outcomes": ["Team A", "Team B"],
            "clobTokenIds": ["a", "b"],
            "startDate": "2026-08-02T00:00:00Z",
            "gameStartTime": "2026-08-03T12:00:00Z",
        }, captured_at=captured)
        match = NormalizedGameRecord(
            source_id="test", title="Valorant", match_id="match-1", game_id="game-1", series_id=None, tournament_id=None,
            team_a_id="a-id", team_a_name="Team A", team_b_id="b-id", team_b_name="Team B", winner_id="a-id",
            played_at=datetime(2026, 8, 3, 12, 5, tzinfo=timezone.utc), captured_at=captured,
        )
        link = link_contract_to_match(contract, [match])
        self.assertEqual((link.market_id, link.match_id), ("m-1", "match-1"))
        with self.assertRaises(MatchAlignmentError):
            link_contract_to_match(contract, [match, match])


if __name__ == "__main__":
    unittest.main()
