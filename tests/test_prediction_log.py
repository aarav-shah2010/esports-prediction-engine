import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "src")

from esports_engine import PredictionLogStore, PredictionRecord  # noqa: E402


class PredictionLogTests(unittest.TestCase):
    def _record(self, *, prediction_id="p1", scheduled=None, created=None, action="WATCH"):
        scheduled = scheduled or datetime(2026, 8, 4, 18, 0, tzinfo=timezone.utc)
        created = created or scheduled - timedelta(hours=2)
        return PredictionRecord(
            prediction_id=prediction_id,
            match_id="m1",
            title="valorant",
            tournament="test cup",
            team_a_id="a",
            team_a_name="Alpha",
            team_b_id="b",
            team_b_name="Beta",
            scheduled_start=scheduled,
            prediction_timestamp=created,
            lineup_status="CONFIRMED",
            feature_snapshot={"rating_diff": 42.0, "rest_hours": 24},
            p_game=0.64,
            p_low=0.58,
            p_high=0.70,
            confidence=0.64,
            model_version="test-v1",
            influential_factors=("rating_diff", "rest_hours"),
            feature_timestamps=(created - timedelta(minutes=5),),
            source_ids=("fixture-feed", "history-feed"),
            action=action,
        )

    def test_freeze_rejects_post_start_and_market_features(self):
        scheduled = datetime(2026, 8, 4, 18, 0, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            self._record(created=scheduled)
        with self.assertRaises(ValueError):
            PredictionRecord(**{**self._record().__dict__, "feature_snapshot": {"closing_price": 0.2}})
        with self.assertRaises(ValueError):
            PredictionRecord(**{**self._record().__dict__, "feature_timestamps": (self._record().prediction_timestamp + timedelta(seconds=1),)})

    def test_append_is_idempotent_and_immutable(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(Path(directory) / "predictions.jsonl")
            record = self._record()
            self.assertTrue(store.append_prediction(record))
            self.assertFalse(store.append_prediction(record))
            with self.assertRaises(ValueError):
                store.append_prediction(self._record(prediction_id="p1", action="PASS"))
            self.assertEqual(len(store.events()), 1)

    def test_market_quote_and_resolution_are_appended_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(Path(directory) / "predictions.jsonl")
            store.append_prediction(self._record(action="BET"))
            quote = {"observed_at": "2026-08-04T17:05:00+00:00", "yes_ask": 0.30, "depth": 50}
            self.assertTrue(store.append_market_quote("p1", quote))
            self.assertFalse(store.append_market_quote("p1", quote))
            settled = datetime(2026, 8, 4, 19, 0, tzinfo=timezone.utc)
            self.assertTrue(store.resolve("p1", "TEAM_A", resolved_at=settled, paper_pnl=0.12))
            self.assertFalse(store.resolve("p1", "TEAM_A", resolved_at=settled, paper_pnl=0.12))
            self.assertEqual(len(store.events()), 3)
            record = store.get("p1")
            self.assertEqual(record.status, "RESOLVED")
            self.assertTrue(record.correct)
            self.assertEqual(record.market_quote["yes_ask"], 0.30)
            raw = Path(directory, "predictions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(json.loads(raw[0])["event_type"], "PREDICTION_FROZEN")
            self.assertEqual(json.loads(raw[1])["event_type"], "MARKET_QUOTE")
            self.assertEqual(json.loads(raw[2])["event_type"], "RESOLUTION")

    def test_legacy_market_quote_rejects_missing_or_out_of_window_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(Path(directory) / "predictions.jsonl")
            store.append_prediction(self._record())
            with self.assertRaises(ValueError):
                store.append_market_quote("p1", {"yes_ask": 0.3})
            with self.assertRaises(ValueError):
                store.append_market_quote("p1", {"observed_at": "2026-08-04T16:00:00+00:00", "yes_ask": 0.3})
            with self.assertRaises(ValueError):
                store.append_market_quote("p1", {"observed_at": "2026-08-04T19:00:00+00:00", "yes_ask": 0.3})

    def test_market_decision_is_post_freeze_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(Path(directory) / "predictions.jsonl")
            store.append_prediction(self._record())
            decision = {
                "action": "BET",
                "side": "YES",
                "executable_price": 0.30,
                "expected_value": 0.25,
                "break_even_probability": 0.31,
                "max_paper_stake": 4.0,
                "depth": 100.0,
                "reason": "accepted",
            }
            quote = {"observed_at": "2026-08-04T17:05:00+00:00", "yes_ask": 0.30, "yes_bid": 0.28, "depth": 100}
            self.assertTrue(store.append_market_decision("p1", quote_id="q1", quote=quote, decision=decision))
            self.assertFalse(store.append_market_decision("p1", quote_id="q1", quote=quote, decision=decision))
            record = store.get("p1")
            self.assertEqual(record.action, "BET")
            self.assertAlmostEqual(record.expected_value, 0.25)
            self.assertAlmostEqual(record.max_paper_stake, 4.0)
            self.assertEqual(len(store.events()), 2)

    def test_replay_filters_without_mutating_feature_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PredictionLogStore(Path(directory) / "predictions.jsonl")
            store.append_prediction(self._record())
            record = store.replay(day="2026-08-04", title="VALORANT", tournament="Test Cup", match_id="m1")[0]
            self.assertEqual(record.feature_snapshot["rating_diff"], 42.0)
            self.assertIsNone(record.final_result)


if __name__ == "__main__":
    unittest.main()
