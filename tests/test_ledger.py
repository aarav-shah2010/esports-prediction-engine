import tempfile
import unittest
from pathlib import Path

from esports_engine.ledger import PaperLedger, PaperLedgerRecord
from esports_engine.decision import DecisionEngine, MarketQuote
from esports_engine.paper import PaperCandidate, PaperScanner
from esports_engine.prospective import ProspectiveRunManifest, ProspectiveRunStore
from datetime import datetime, timedelta, timezone


class LedgerTests(unittest.TestCase):
    def test_append_is_idempotent_and_summary_is_after_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            record = PaperLedgerRecord("r1", "e1", "2026-08-03T00:00:00+00:00", "m1", .7, .65, .75, "BET", .3, 1.0, fees=.02, outcome=True, payout=1 / .3)
            self.assertTrue(ledger.append(record))
            self.assertFalse(ledger.append(record))
            summary = ledger.summary()
            self.assertEqual(summary["bets"], 1)
            self.assertAlmostEqual(summary["pnl"], 1 / .3 - 1.02)

    def test_pass_records_count_for_coverage_but_not_pnl(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            ledger.append(PaperLedgerRecord("r1", "e1", "t", "m1", .6, .55, .65, "PASS", .3, 0))
            summary = ledger.summary()
            self.assertEqual(summary["records"], 1)
            self.assertEqual(summary["bets"], 0)
            self.assertEqual(summary["coverage"], 0.0)

    def test_append_decision_records_paper_bet_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            quote = MarketQuote("e1", 1.0, 0.30, depth=100)
            decision = DecisionEngine(edge_threshold=0.05, bankroll=100, max_stake_per_trade=10).evaluate(
                p_game=0.70, p_low=0.65, p_high=0.75, quote=quote
            )
            self.assertEqual(decision.action, "BET")
            self.assertTrue(ledger.append_decision(
                record_id="r1", event_id="e1", captured_at="2026-08-03T00:00:00+00:00",
                model_version="cs2-v1", decision=decision, source_url="https://example.test/e1"
            ))
            self.assertFalse(ledger.append_decision(
                record_id="r1", event_id="e1", captured_at="2026-08-03T00:00:00+00:00",
                model_version="cs2-v1", decision=decision
            ))
            record = ledger.records()[0]
            self.assertEqual(record.action, "BET")
            self.assertGreater(record.shares, 0)
            self.assertAlmostEqual(record.fees, 0.0)
            self.assertAlmostEqual(record.expected_value, decision.expected_value)

    def test_paper_scanner_persists_bet_and_pass_without_order_placement(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            scanner = PaperScanner(DecisionEngine(edge_threshold=0.05, bankroll=100, max_stake_per_trade=10), ledger)
            candidates = [
                PaperCandidate("r1", "e1", "2026-08-03T00:00:00+00:00", "v1", .70, .65, .75, MarketQuote("e1", 1, .30, depth=100)),
                PaperCandidate("r2", "e2", "2026-08-03T00:00:00+00:00", "v1", .45, .40, .50, MarketQuote("e2", 1, .50, depth=100)),
            ]
            result = scanner.scan(candidates)
            self.assertEqual([decision.action for decision in result.decisions], ["BET", "PASS"])
            self.assertEqual(result.persisted, 2)
            self.assertEqual(len(ledger.records()), 2)

    def test_paper_scanner_rejects_quotes_outside_frozen_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            scanner = PaperScanner(DecisionEngine(), ledger)
            before = PaperCandidate(
                "r-before", "e-before", "2026-08-04T12:00:00+00:00", "v1", .70, .65, .75,
                MarketQuote("e-before", datetime_timestamp("2026-08-04T11:59:00+00:00"), .30, depth=100),
                prediction_timestamp="2026-08-04T12:00:00+00:00", scheduled_start="2026-08-04T18:00:00+00:00",
            )
            with self.assertRaises(ValueError):
                scanner.scan([before])

    def test_paper_scanner_can_evaluate_no_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            scanner = PaperScanner(DecisionEngine(edge_threshold=0.01), ledger)
            candidate = PaperCandidate(
                "r-no", "e-no", "2026-08-04T12:00:00+00:00", "v1", .65, .58, .72,
                MarketQuote("e-no", 1, .70, yes_bid=.68, depth=100, no_ask=.25, no_bid=.22, no_depth=100),
                side="NO",
            )
            result = scanner.scan([candidate])
            self.assertEqual(result.decisions[0].side, "NO")
            self.assertEqual(result.decisions[0].action, "BET")
            self.assertEqual(ledger.records()[0].side, "NO")

    def test_paper_scanner_can_append_to_a_named_prospective_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = PaperLedger(Path(tmp) / "paper.jsonl")
            prospective = ProspectiveRunStore(Path(tmp) / "prospective.jsonl")
            started = datetime(2026, 8, 1, tzinfo=timezone.utc)
            prospective.start(ProspectiveRunManifest("run-1", started, target_days=0.5, target_decisions=1, minimum_accepted=1))
            scanner = PaperScanner(DecisionEngine(edge_threshold=0.05), ledger, prospective_store=prospective, prospective_run_id="run-1")
            prediction = started + timedelta(hours=1)
            scheduled = started + timedelta(days=1)
            candidate = PaperCandidate(
                "r-prospective", "e-prospective", prediction.isoformat(), "v1", .70, .65, .75,
                MarketQuote("e-prospective", (prediction + timedelta(minutes=5)).timestamp(), .30, depth=100),
                prediction_timestamp=prediction.isoformat(), scheduled_start=scheduled.isoformat(), title="cs2", tournament="cup",
            )
            scanner.scan([candidate])
            summary = prospective.summary("run-1")
            self.assertEqual(summary["decisions"], 1)
            self.assertEqual(summary["accepted_decisions"], 1)


def datetime_timestamp(value):
    from datetime import datetime
    return datetime.fromisoformat(value).timestamp()


if __name__ == "__main__":
    unittest.main()
