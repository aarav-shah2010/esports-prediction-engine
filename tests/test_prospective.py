import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from esports_engine import ProspectiveRunManifest, ProspectiveRunStore


class ProspectiveRunTests(unittest.TestCase):
    def test_run_boundary_rejects_backfills_and_reports_coverage(self):
        started = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            store = ProspectiveRunStore(Path(directory) / "run.jsonl")
            manifest = ProspectiveRunManifest("run-1", started, target_days=1, target_decisions=2, minimum_accepted=1)
            self.assertTrue(store.start(manifest))
            self.assertFalse(store.start(manifest))
            with self.assertRaises(ValueError):
                store.append_decision("run-1", decision_id="old", prediction_timestamp=started - timedelta(minutes=1), scheduled_start=started + timedelta(hours=1), action="PASS", title="cs2", tournament="cup")
            self.assertTrue(store.append_decision("run-1", decision_id="d1", prediction_timestamp=started, scheduled_start=started + timedelta(hours=1), action="BET", title="cs2", tournament="cup", paper_pnl=.1))
            self.assertFalse(store.append_decision("run-1", decision_id="d1", prediction_timestamp=started, scheduled_start=started + timedelta(hours=1), action="BET", title="cs2", tournament="cup", paper_pnl=.1))
            self.assertTrue(store.append_decision("run-1", decision_id="d2", prediction_timestamp=started + timedelta(days=1), scheduled_start=started + timedelta(days=1, hours=1), action="PASS", title="dota2", tournament="cup-2"))
            summary = store.summary("run-1")
            self.assertEqual(summary["decisions"], 2)
            self.assertEqual(summary["accepted_decisions"], 1)
            self.assertEqual(summary["coverage"], .5)
            self.assertTrue(summary["ready_for_release_evaluation"])
            self.assertTrue(store.seal("run-1"))
            self.assertEqual(store.manifest("run-1").status, "SEALED")
            with self.assertRaises(ValueError):
                store.append_decision("run-1", decision_id="d3", prediction_timestamp=started + timedelta(days=2), scheduled_start=started + timedelta(days=2, hours=1), action="PASS", title="cs2", tournament="cup")

    def test_seal_requires_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ProspectiveRunStore(Path(directory) / "run.jsonl")
            store.start(ProspectiveRunManifest("run-2", datetime(2026, 1, 1, tzinfo=timezone.utc)))
            with self.assertRaises(ValueError):
                store.seal("run-2")


if __name__ == "__main__":
    unittest.main()
