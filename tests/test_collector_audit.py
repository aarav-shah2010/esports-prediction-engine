from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from esports_engine.collector_audit import CollectorAuditStore
from esports_engine.schemas import ApiPage


class CollectorAuditTests(unittest.TestCase):
    def test_success_persists_raw_provenance_and_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectorAuditStore(tmp)
            page = ApiPage({"matches": [{"id": 1}]}, datetime(2026, 8, 9, tzinfo=timezone.utc), request_url="https://api.opendota.com/api/proMatches")
            result = store.capture(run_id="run-1", source_id="opendota", operation="pro-matches", collect=lambda: [page])
            self.assertEqual(result.raw_records, 1)
            row = json.loads((Path(tmp) / "raw/opendota/pro-matches.jsonl").read_text())
            self.assertEqual((row["run_id"], row["source_id"], row["captured_at"]), ("run-1", "opendota", "2026-08-09T00:00:00+00:00"))
            self.assertTrue(store.health_monitor.summaries()[0].healthy)

    def test_same_run_retry_is_idempotent_and_does_not_call_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectorAuditStore(tmp)
            calls = []
            page = ApiPage({"events": []}, datetime(2026, 8, 9, tzinfo=timezone.utc), request_url="https://gamma-api.polymarket.com/events")
            def collect():
                calls.append(True)
                return [page]
            first = store.capture(run_id="job-1", source_id="polymarket", operation="events", collect=collect)
            second = store.capture(run_id="job-1", source_id="polymarket", operation="events", collect=collect)
            self.assertEqual((first.raw_records, second.raw_records, len(calls)), (1, 1, 1))
            self.assertEqual(len((Path(tmp) / "raw/polymarket/events.jsonl").read_text().splitlines()), 1)
            self.assertEqual(second.pages[0].payload, {"events": []})

    def test_failure_is_sanitized_recorded_and_reraised(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectorAuditStore(tmp)
            def fail():
                raise RuntimeError("secret-token=https://private.example")
            with self.assertRaises(RuntimeError):
                store.capture(run_id="run-2", source_id="pandascore", operation="matches", collect=fail)
            text = (Path(tmp) / "rejections/pandascore.jsonl").read_text()
            row = json.loads(text)
            self.assertEqual(row["error_code"], "RuntimeError")
            self.assertNotIn("secret-token", text)
            self.assertFalse(store.health_monitor.summaries()[0].healthy)

    def test_path_identifiers_and_page_schema_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectorAuditStore(tmp)
            with self.assertRaises(ValueError):
                store.capture(run_id="../escape", source_id="opendota", operation="matches", collect=lambda: [])
            with self.assertRaises(TypeError):
                store.capture(run_id="run-3", source_id="opendota", operation="matches", collect=lambda: [{"not": "a page"}])


if __name__ == "__main__":
    unittest.main()
