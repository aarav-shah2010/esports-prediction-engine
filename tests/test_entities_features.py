import unittest
from datetime import datetime, timedelta, timezone

from esports_engine.entities import Entity, EntityResolutionError, EntityResolver
from esports_engine.features import HistoricalFeatureBuilder, PointInTimeFeatureVector, TeamGameObservation, make_matchup_vector


class EntityFeatureTests(unittest.TestCase):
    def test_unknown_and_ambiguous_aliases_fail_closed(self):
        resolver = EntityResolver()
        resolver.register(Entity("t1", "T1"), ("SK Telecom T1",))
        self.assertEqual(resolver.resolve("sk telecom t1").entity_id, "t1")
        with self.assertRaises(EntityResolutionError):
            resolver.resolve("unknown")
        resolver.register(Entity("t1a", "T1 Academy"), ("T1",))
        with self.assertRaises(EntityResolutionError):
            resolver.resolve("T1")

    def test_point_in_time_vector_rejects_future_observation(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        vector = make_matchup_vector("m1", now, team_rating_diff=10, roster_continuity_a=1, roster_continuity_b=1, patch_age_days=3)
        self.assertEqual(vector.names[0], "team_rating_diff")
        with self.assertRaises(ValueError):
            PointInTimeFeatureVector("m2", now, (vector.observations[0].__class__("x", 1, now + timedelta(seconds=1), "s"),))

    def test_historical_builder_excludes_future_results(self):
        t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
        builder = HistoricalFeatureBuilder(half_life_days=30)
        builder.add(TeamGameObservation("m1", "A", "B", "A", t0, map_name="map1", patch="p1", roster_a=("a1",), roster_b=("b1",)))
        before = builder.vector("q", "A", "B", t0 + timedelta(hours=1), map_name="map1", patch="p1", roster_a=("a1",), roster_b=("b1",))
        future_builder = HistoricalFeatureBuilder()
        future_builder.add(TeamGameObservation("future", "A", "B", "B", t0 + timedelta(days=1), map_name="map1", patch="p1"))
        after = future_builder.vector("q", "A", "B", t0 + timedelta(hours=1), map_name="map1", patch="p1")
        self.assertGreater(before.values[0], before.values[1])
        self.assertAlmostEqual(after.values[0], after.values[1])

    def test_side_history_is_relative_to_the_participant(self):
        t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
        builder = HistoricalFeatureBuilder()
        # Team B is the second participant and therefore played defense in
        # this historical row. It should contribute to B's defense rate.
        builder.add(TeamGameObservation("m1", "A", "B", "B", t0, side_a="attack"))
        vector = builder.vector("q", "A", "B", t0 + timedelta(hours=1), side_a="attack")
        names = dict(zip(vector.names, vector.values))
        self.assertLess(names["side_form_diff"], 0.0)


if __name__ == "__main__":
    unittest.main()
