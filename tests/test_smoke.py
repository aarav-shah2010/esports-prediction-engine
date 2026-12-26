import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SmokeTest(unittest.TestCase):
    def test_demo_is_offline_and_json(self):
        env = {"PYTHONPATH": str(ROOT / "src")}
        proc = subprocess.run(
            [sys.executable, "-m", "esports_engine.cli", "demo"],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(proc.stdout)
        self.assertIn("decisions", payload)
        self.assertIn("pnl", payload)

    def test_build_slate_accepts_independent_fixture_jsonl(self):
        contract = {
            "venue": "polymarket", "market_id": "market-1", "question": "Valorant: Alpha vs. Beta (BO3)",
            "event_id": "event-1", "status": "open", "scheduled_time": "2026-08-04T18:00:00+00:00",
            "captured_at": "2026-08-03T10:00:00+00:00", "participant_a": "Alpha", "participant_b": "Beta",
            "game_title": "Valorant", "series_format": "BO3",
        }
        fixture = {
            "source_id": "licensed", "title": "valorant", "match_id": "fixture-1", "series_id": "series-1",
            "tournament_id": "cup-1", "tournament_name": "Cup", "team_a_id": "a", "team_a_name": "Alpha",
            "team_b_id": "b", "team_b_name": "Beta", "scheduled_start": "2026-08-04T18:00:00+00:00",
            "captured_at": "2026-08-03T10:00:00+00:00", "lineup_status": "CONFIRMED", "roster_a": ["p1"],
            "roster_b": ["p2"], "match_format": "BO3", "map_context": "", "patch": "", "status": "scheduled",
            "source_url": "https://licensed.example/fixture-1", "metadata": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            contract_path = Path(directory) / "contracts.jsonl"
            fixture_path = Path(directory) / "fixtures.jsonl"
            output_path = Path(directory) / "slate.jsonl"
            contract_path.write_text(json.dumps(contract) + "\n", encoding="utf-8")
            fixture_path.write_text(json.dumps(fixture) + "\n", encoding="utf-8")
            env = {"PYTHONPATH": str(ROOT / "src")}
            proc = subprocess.run(
                [sys.executable, "-m", "esports_engine.cli", "build-slate", "--contracts-input", str(contract_path), "--fixtures-input", str(fixture_path), "--day", "2026-08-04", "--output", str(output_path)],
                cwd=ROOT, env=env, check=True, capture_output=True, text=True,
            )
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["eligible"], 1)
            row = json.loads(output_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row["team_a_id"], "a")
            self.assertEqual(row["contract_ids"], ["market-1"])

    def test_build_features_writes_replayable_gold_snapshot(self):
        fixture = {
            "source_id": "licensed", "title": "cs2", "match_id": "fixture-1", "series_id": "series-1",
            "tournament_id": "cup-1", "tournament_name": "Cup", "team_a_id": "a", "team_a_name": "Alpha",
            "team_b_id": "b", "team_b_name": "Beta", "scheduled_start": "2026-08-04T18:00:00+00:00",
            "captured_at": "2026-08-03T10:00:00+00:00", "lineup_status": "CONFIRMED", "roster_a": ["p1"],
            "roster_b": ["p2"], "match_format": "BO3", "map_context": "Mirage", "patch": "1.2", "status": "scheduled",
            "source_url": "https://licensed.example/fixture-1", "metadata": {},
        }
        history = {
            "source_id": "licensed", "title": "cs2", "match_id": "old-series", "game_id": "old-game",
            "series_id": "old-series", "tournament_id": "old-cup", "team_a_id": "a", "team_a_name": "Alpha",
            "team_b_id": "b", "team_b_name": "Beta", "winner_id": "a", "played_at": "2026-08-01T18:00:00+00:00",
            "captured_at": "2026-08-02T10:00:00+00:00", "map_name": "Mirage", "patch": "1.2", "roster_a": ["p1"],
            "roster_b": ["p2"], "match_format": "BO3", "number_of_games": 3, "metadata": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            fixture_path = Path(directory) / "fixtures.jsonl"
            history_path = Path(directory) / "history.jsonl"
            output_path = Path(directory) / "gold.jsonl"
            fixture_path.write_text(json.dumps(fixture) + "\n", encoding="utf-8")
            history_path.write_text(json.dumps(history) + "\n", encoding="utf-8")
            env = {"PYTHONPATH": str(ROOT / "src")}
            proc = subprocess.run(
                [sys.executable, "-m", "esports_engine.cli", "build-features", "--fixtures-input", str(fixture_path), "--history-input", str(history_path), "--as-of", "2026-08-03T12:00:00+00:00", "--output", str(output_path)],
                cwd=ROOT, env=env, check=True, capture_output=True, text=True,
            )
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["snapshots_appended"], 1)
            row = json.loads(output_path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row["event_type"], "FEATURE_SNAPSHOT")
            self.assertEqual(row["record"]["bundle"]["feature_snapshot"]["format_best_of"], 3.0)


if __name__ == "__main__":
    unittest.main()
