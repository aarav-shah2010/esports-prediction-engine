import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "src")

from esports_engine import (  # noqa: E402
    Entity,
    EntityResolver,
    MatchAlignmentError,
    NormalizedFixture,
    RosterPeriod,
    RosterResolutionError,
    RosterTimeline,
    inspect_fixture_rows,
    link_contract_to_fixture,
)
from esports_engine.schemas import MarketContract  # noqa: E402


class IdentityQualityTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 8, 9, 12, tzinfo=timezone.utc)

    def fixture(self, a="Natus Vincere", b="Spirit", match_id="fixture-1"):
        return NormalizedFixture(
            source_id="official", title="CS2", match_id=match_id, series_id="series-1",
            tournament_id="cup", tournament_name="Cup", team_a_id="team-navi", team_a_name=a,
            team_b_id="team-spirit", team_b_name=b, scheduled_start=self.now + timedelta(hours=6),
            captured_at=self.now, lineup_status="CONFIRMED", roster_a=("p1",), roster_b=("p2",),
        )

    def contract(self, a="NAVI", b="Team Spirit"):
        return MarketContract(
            "polymarket", "market-1", f"CS2: {a} vs. {b}", participant_a=a, participant_b=b,
            game_title="CS2", scheduled_time=self.now + timedelta(hours=6), captured_at=self.now,
        )

    def test_name_changes_join_only_through_explicit_stable_aliases(self):
        resolver = EntityResolver()
        resolver.register(Entity("team-navi", "Natus Vincere"), aliases=("NAVI",))
        resolver.register(Entity("team-spirit", "Spirit"), aliases=("Team Spirit",))
        link = link_contract_to_fixture(self.contract(), [self.fixture()], entity_resolver=resolver)
        self.assertEqual(link.fixture_id, "fixture-1")

    def test_academy_team_does_not_collapse_into_parent(self):
        resolver = EntityResolver()
        resolver.register(Entity("team-navi", "NAVI"))
        resolver.register(Entity("team-navi-junior", "NAVI Junior"), aliases=("NAVI Academy",))
        resolver.register(Entity("team-spirit", "Spirit"), aliases=("Team Spirit",))
        with self.assertRaises(MatchAlignmentError):
            link_contract_to_fixture(
                self.contract(a="NAVI Academy"), [self.fixture(a="NAVI")], entity_resolver=resolver
            )

    def test_wrong_or_unknown_market_identity_fails_closed(self):
        resolver = EntityResolver()
        resolver.register(Entity("team-navi", "NAVI"))
        resolver.register(Entity("team-spirit", "Team Spirit"))
        with self.assertRaises(MatchAlignmentError):
            link_contract_to_fixture(self.contract(a="Unregistered Team"), [self.fixture()], entity_resolver=resolver)

    def test_roster_timeline_preserves_standins_and_capture_time(self):
        timeline = RosterTimeline()
        period = RosterPeriod(
            "r1", "team-navi", ("p1", "sub"), self.now - timedelta(days=1), self.now,
            stand_in_ids=("sub",), source_id="official-roster-notice",
        )
        timeline.add(period)
        timeline.add(period)  # identical retries are idempotent
        self.assertEqual(timeline.resolve("team-navi", self.now + timedelta(minutes=1)).stand_in_ids, ("sub",))
        with self.assertRaises(RosterResolutionError):
            timeline.resolve("team-navi", self.now - timedelta(minutes=1))

    def test_conflicting_and_overlapping_rosters_fail_closed(self):
        first = RosterPeriod("r1", "t", ("p1",), self.now, self.now, source_id="s")
        timeline = RosterTimeline([first])
        with self.assertRaises(RosterResolutionError):
            timeline.add(RosterPeriod("r1", "t", ("p2",), self.now, self.now, source_id="s"))
        timeline.add(RosterPeriod("r2", "t", ("p2",), self.now, self.now, source_id="s"))
        with self.assertRaises(RosterResolutionError):
            timeline.resolve("t", self.now + timedelta(minutes=1))

    def test_roster_requires_timezone_and_standin_membership(self):
        with self.assertRaises(RosterResolutionError):
            RosterPeriod("r", "t", ("p1",), self.now.replace(tzinfo=None), self.now, source_id="s")
        with self.assertRaises(RosterResolutionError):
            RosterPeriod("r", "t", ("p1",), self.now, self.now, stand_in_ids=("other",), source_id="s")

    def test_fixture_quality_flags_duplicate_reschedule_cancel_and_naive_time(self):
        base = {"match_id": "m1", "team_a_id": "a", "team_b_id": "b", "scheduled_start": "2026-08-10T12:00:00Z"}
        report = inspect_fixture_rows([
            base,
            dict(base),
            {**base, "scheduled_start": "2026-08-10T14:00:00Z"},
            {**base, "match_id": "m2", "status": "canceled"},
            {**base, "match_id": "m3", "scheduled_start": "2026-08-10T12:00:00"},
        ])
        codes = {issue.code for issue in report.issues}
        self.assertTrue({"duplicate_id", "conflicting_revision", "inactive_fixture", "naive_timestamp"} <= codes)
        self.assertEqual(report.valid, 1)


if __name__ == "__main__":
    unittest.main()
