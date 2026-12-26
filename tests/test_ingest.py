import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from esports_engine.ingest import IngestionError, collect_kalshi_markets, collect_kalshi_orderbooks, collect_opendota_match_details, collect_opendota_pro_matches, collect_pandascore_matches, collect_polymarket_events, collect_polymarket_orderbooks, write_jsonl
from esports_engine.schemas import ApiPage


class FakeKalshi:
    def __init__(self):
        self.calls = []

    def list_markets(self, **kwargs):
        self.calls.append(kwargs)
        cursor = kwargs.get("cursor")
        return ApiPage({"markets": [1], "next_cursor": None if cursor else "c1"}, datetime.now(timezone.utc), None if cursor else "c1", "https://api.elections.kalshi.com/x")


class FakePoly:
    def __init__(self):
        self.tags = []

    def list_events(self, **kwargs):
        self.tags.append(kwargs.get("tag_slug"))
        rows = [{"id": i} for i in range(kwargs["limit"] if kwargs["offset"] == 0 else 1)]
        return ApiPage({"events": rows}, datetime.now(timezone.utc), request_url="https://gamma-api.polymarket.com/events")


class FakeBooks:
    def __init__(self):
        self.calls = []

    def get_orderbook(self, ticker, *, depth=None):
        self.calls.append((ticker, depth))
        return ApiPage({"orderbook": {"yes": []}, "ticker": ticker}, datetime.now(timezone.utc), request_url=f"https://api.elections.kalshi.com/{ticker}")


class FakePolyBooks:
    def __init__(self):
        self.calls = []

    def get_orderbook(self, asset_id):
        self.calls.append(asset_id)
        return ApiPage({"bids": [], "asks": [], "asset_id": asset_id}, datetime.now(timezone.utc), request_url=f"https://clob.polymarket.com/book?asset_id={asset_id}")


class FakePanda:
    def __init__(self):
        self.pages = []

    def list_matches(self, **kwargs):
        self.pages.append(kwargs["page"])
        rows = [{"id": i} for i in range(kwargs["per_page"] if kwargs["page"] == 1 else 1)]
        return ApiPage({"data": rows}, datetime.now(timezone.utc), request_url="https://api.pandascore.co/matches")


class FakeOpenDota:
    def __init__(self):
        self.cursors = []

    def list_pro_matches(self, *, less_than_match_id=None):
        self.cursors.append(less_than_match_id)
        if less_than_match_id is None:
            rows = [{"match_id": 300 - index} for index in range(100)]
        else:
            rows = [{"match_id": 100}]
        return ApiPage({"data": rows}, datetime.now(timezone.utc), request_url="https://api.opendota.com/api/proMatches")

    def get_match(self, match_id):
        self.cursors.append(f"detail:{match_id}")
        return ApiPage({"match_id": int(match_id)}, datetime.now(timezone.utc), request_url=f"https://api.opendota.com/api/matches/{match_id}")


class IngestTests(unittest.TestCase):
    def test_cursor_and_offset_pagination(self):
        kalshi = FakeKalshi()
        pages = collect_kalshi_markets(kalshi, page_limit=2)
        self.assertEqual(len(pages), 2)
        self.assertEqual(kalshi.calls[1]["cursor"], "c1")
        poly = FakePoly()
        self.assertEqual(len(collect_polymarket_events(poly, page_limit=2, tag_slug="esports")), 2)
        self.assertEqual(poly.tags, ["esports", "esports"])

    def test_repeated_cursor_fails_closed_and_jsonl_preserves_provenance(self):
        class Repeater:
            def list_markets(self, **kwargs):
                return ApiPage({"markets": []}, datetime.now(timezone.utc), "same", "https://api.elections.kalshi.com/x")
        with self.assertRaises(IngestionError):
            collect_kalshi_markets(Repeater(), max_pages=3)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw.jsonl"
            page = ApiPage({"x": 1}, datetime.now(timezone.utc), request_url="https://example.test")
            self.assertEqual(write_jsonl([page], path), 1)
            self.assertIn("request_url", path.read_text())

    def test_orderbook_capture_requires_explicit_bounded_tickers(self):
        client = FakeBooks()
        pages = collect_kalshi_orderbooks(client, ["A", "A", "B"], depth=10, max_markets=1)
        self.assertEqual(len(pages), 1)
        self.assertEqual(client.calls, [("A", 10)])
        with self.assertRaises(ValueError):
            collect_kalshi_orderbooks(client, ["A"], max_markets=0)
        poly = FakePolyBooks()
        self.assertEqual(len(collect_polymarket_orderbooks(poly, ["x", "x", "y"], max_markets=1)), 1)
        self.assertEqual(poly.calls, ["x"])
        panda = FakePanda()
        self.assertEqual(len(collect_pandascore_matches(panda, per_page=2, max_pages=3, videogame_slug="csgo")), 2)
        self.assertEqual(panda.pages, [1, 2])
        dota = FakeOpenDota()
        self.assertEqual(len(collect_opendota_pro_matches(dota, max_pages=3)), 2)
        self.assertEqual(dota.cursors, [None, 201])

    def test_opendota_partial_capture_requires_explicit_opt_in(self):
        dota = FakeOpenDota()
        with self.assertRaises(IngestionError):
            collect_opendota_pro_matches(dota, max_pages=1)
        dota = FakeOpenDota()
        pages = collect_opendota_pro_matches(dota, max_pages=1, allow_truncated=True)
        self.assertEqual(len(pages), 1)

    def test_opendota_detail_capture_requires_explicit_finite_ids(self):
        dota = FakeOpenDota()
        pages = collect_opendota_match_details(dota, [123, "123", 456], max_matches=2)
        self.assertEqual(len(pages), 2)
        self.assertEqual(dota.cursors[-2:], ["detail:123", "detail:456"])
        with self.assertRaises(ValueError):
            collect_opendota_match_details(dota, ["not-an-id"])


if __name__ == "__main__":
    unittest.main()
