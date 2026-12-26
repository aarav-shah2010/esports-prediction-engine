from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import unittest

from esports_engine.clients import ApiClientError, ApiHttpError, KalshiClient, OpenDotaClient, PandaScoreClient, PolymarketClient, RiotDataDragonClient
from esports_engine.rate_limit import RateLimiter
from esports_engine.schemas import ApiPage, MarketContract, OrderBookLevel, OrderBookSnapshot, TradeTick
from esports_engine.market_data import MarketDataNormalizationError, normalize_kalshi_orderbook, normalize_polymarket_orderbook, snapshot_to_market_quote, snapshot_to_binary_market_quote
from esports_engine.security import UnsafeUrlError, UrlAllowlist, validate_url


class FakeTransport:
    def __init__(self, payload=None):
        self.calls = []
        self.payload = payload or {"markets": [], "next_cursor": "next-1"}

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers), timeout))
        return self.payload


class ConnectorTests(unittest.TestCase):
  def test_url_allowlist_is_exact_https_and_no_credentials(self):
    allowed = UrlAllowlist(frozenset({"api.elections.kalshi.com"}))
    assert allowed.validate("https://api.elections.kalshi.com/trade-api/v2/markets")
    assert validate_url("https://api.elections.kalshi.com/a", {"api.elections.kalshi.com"})
    with self.assertRaises(UnsafeUrlError):
        allowed.validate("http://api.elections.kalshi.com/a")
    with self.assertRaises(UnsafeUrlError):
        allowed.validate("https://api.elections.kalshi.com.attacker.test/a")
    with self.assertRaises(UnsafeUrlError):
        allowed.validate("https://user:password@api.elections.kalshi.com/a")
    with self.assertRaises(UnsafeUrlError):
        allowed.validate("https://api.elections.kalshi.com/a#secret")


  def test_rate_limiter_rejects_bad_values_and_refills_without_sleep(self):
    clock_value = [100.0]
    sleeps = []

    def clock():
        return clock_value[0]

    def sleeper(seconds):
        sleeps.append(seconds)
        clock_value[0] += seconds

    limiter = RateLimiter(2, capacity=1, clock=clock, sleeper=sleeper)
    limiter.acquire()
    limiter.acquire()
    self.assertEqual(len(sleeps), 1)
    self.assertAlmostEqual(sleeps[0], 0.5)
    with self.assertRaises(ValueError):
        limiter.acquire(2)

  def test_clients_retry_transient_transport_failures_with_a_bound(self):
    calls = []
    sleeps = []
    def transport(url, headers, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise ApiClientError("GET transport failed: temporary DNS error")
        return {"ok": True}
    client = KalshiClient(rate_limiter=RateLimiter(100), transport=transport, max_retries=2, sleep=sleeps.append)
    page = client.list_markets(limit=1)
    self.assertEqual(page.payload, {"ok": True})
    self.assertEqual(len(calls), 3)
    self.assertEqual(len(sleeps), 2)

  def test_clients_honor_retry_after_without_unbounded_retries(self):
    calls = []
    sleeps = []
    def transport(url, headers, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise ApiHttpError(429, url, retry_after_seconds=2.0)
        return {"ok": True}
    client = KalshiClient(rate_limiter=RateLimiter(100), transport=transport, max_retries=2, sleep=sleeps.append)
    self.assertEqual(client.list_markets(limit=1).payload, {"ok": True})
    self.assertEqual(sleeps, [2.0, 2.0])

  def test_retry_after_is_capped_and_unknown_exceptions_fail_closed(self):
    sleeps = []
    calls = []
    def rate_limited(url, headers, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise ApiHttpError(429, url, retry_after_seconds=3600.0)
        return {"ok": True}
    client = KalshiClient(rate_limiter=RateLimiter(100), transport=rate_limited, max_retries=1, sleep=sleeps.append)
    self.assertEqual(client.list_markets(limit=1).payload, {"ok": True})
    self.assertEqual(sleeps, [30.0])

    calls.clear()
    def invalid_transport(url, headers, timeout):
        calls.append(url)
        raise ValueError("schema/programming failure")
    client = KalshiClient(rate_limiter=RateLimiter(100), transport=invalid_transport, max_retries=5, sleep=sleeps.append)
    with self.assertRaises(ApiClientError):
        client.list_markets(limit=1)
    self.assertEqual(len(calls), 1)


  def test_kalshi_client_is_get_only_and_retains_cursor_and_capture_time(self):
    transport = FakeTransport()
    client = KalshiClient(rate_limiter=RateLimiter(100), transport=transport)
    page = client.list_markets(limit=25, status="open")
    assert page.next_cursor == "next-1"
    assert page.captured_at.tzinfo == timezone.utc
    assert transport.calls[0][0].startswith("https://api.elections.kalshi.com/trade-api/v2/markets?")
    assert "limit=25" in transport.calls[0][0]
    assert transport.calls[0][1]["Accept"] == "application/json"
    page = client.get_orderbook("ESPORTS-ABC")
    assert "/markets/ESPORTS-ABC/orderbook" in transport.calls[-1][0]
    assert all(call[1].get("Authorization") is None for call in transport.calls)


  def test_polymarket_client_uses_explicit_gamma_and_clob_allowlisted_hosts(self):
    transport = FakeTransport({"asks": [], "bids": []})
    client = PolymarketClient(rate_limiter=RateLimiter(100), transport=transport)
    client.list_events(limit=10, closed=False)
    client.list_events(limit=10, closed=False, tag_slug="esports")
    client.list_sports()
    client.get_orderbook("123456")
    assert transport.calls[0][0].startswith("https://gamma-api.polymarket.com/events?")
    assert "tag_slug=esports" in transport.calls[1][0]
    assert transport.calls[2][0].endswith("/sports")
    assert transport.calls[3][0].startswith("https://clob.polymarket.com/book?")
    with self.assertRaises(ValueError):
        client.list_trades()


  def test_schemas_are_point_in_time_and_validate_prices(self):
    captured = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    level = OrderBookLevel(Decimal("0.30"), Decimal("4"))
    snapshot = OrderBookSnapshot("kalshi", "ESPORTS-ABC", captured, bids=(level,))
    assert snapshot.captured_at == captured
    assert snapshot.bids[0].price == Decimal("0.30")
    trade = TradeTick("polymarket", "condition", "trade-1", "0.75", "2", captured)
    assert trade.price == Decimal("0.75")
    MarketContract("kalshi", "ESPORTS-ABC", "Will Team A win?", captured_at=captured)
    with self.assertRaises(ValueError):
        OrderBookLevel("1.1", "1")
        with self.assertRaises(ValueError):
            MarketContract("other", "id", "question")

  def test_pandascore_client_requires_token_and_keeps_it_out_of_urls(self):
    transport = FakeTransport({"matches": []})
    with self.assertRaises(ValueError):
        PandaScoreClient("", transport=transport)
    client = PandaScoreClient("secret-token", rate_limiter=RateLimiter(100), transport=transport)
    client.list_matches(page=1, per_page=10, status="finished", videogame_slug="csgo")
    client.get_game("csgo", "123")
    self.assertIn("Authorization", transport.calls[0][1])
    self.assertEqual(transport.calls[0][1]["Authorization"], "Bearer secret-token")
    self.assertNotIn("secret-token", transport.calls[0][0])
    self.assertNotIn("secret-token", repr(client))
    self.assertIn("filter%5Bvideogame_slug%5D=csgo", transport.calls[0][0])
    with self.assertRaises(ValueError):
        client.get_game("unknown", "123")

  def test_opendota_client_is_get_only_and_validates_numeric_ids(self):
    transport = FakeTransport({"data": []})
    client = OpenDotaClient(rate_limiter=RateLimiter(100), transport=transport)
    client.list_pro_matches(less_than_match_id=123)
    client.get_match(456)
    client.get_team("789")
    client.list_leagues()
    self.assertIn("/api/proMatches?less_than_match_id=123", transport.calls[0][0])
    self.assertTrue(transport.calls[1][0].endswith("/api/matches/456"))
    with self.assertRaises(ValueError):
        client.get_match("not-numeric")

  def test_riot_datadragon_client_is_exact_host_and_path_safe(self):
    transport = FakeTransport({"data": {}})
    client = RiotDataDragonClient(rate_limiter=RateLimiter(100), transport=transport)
    client.list_versions()
    client.get_realms("na")
    client.get_champion_data("14.15.1", "Ahri")
    self.assertTrue(transport.calls[0][0].endswith("/api/versions.json"))
    self.assertTrue(transport.calls[2][0].endswith("/cdn/14.15.1/data/en_US/champion/Ahri.json"))
    with self.assertRaises(ValueError):
        client.get_champion_data("14/15", "Ahri")

  def test_kalshi_binary_book_normalizes_no_bids_into_yes_asks(self):
    captured = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    page = ApiPage(
        {"orderbook_fp": {"yes_dollars": [["0.30", "4"]], "no_dollars": [["0.60", "3"]]}},
        captured,
        request_url="https://api.elections.kalshi.com/trade-api/v2/markets/M/orderbook",
    )
    snapshot = normalize_kalshi_orderbook(page, market_id="M")
    self.assertEqual(snapshot.bids[0].price, Decimal("0.30"))
    self.assertEqual(snapshot.asks[0].price, Decimal("0.40"))
    self.assertEqual(snapshot.captured_at, captured)
    with self.assertRaises(MarketDataNormalizationError):
        normalize_kalshi_orderbook(ApiPage({}, captured), market_id="M")

  def test_polymarket_clob_book_normalizes_direct_token_levels(self):
    captured = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    page = ApiPage({"bids": [{"price": "0.40", "size": "2"}], "asks": [["0.45", "3"]]}, captured)
    snapshot = normalize_polymarket_orderbook(page, asset_id="token-1")
    self.assertEqual(snapshot.bids[0].price, Decimal("0.40"))
    self.assertEqual(snapshot.asks[0].quantity, Decimal("3"))

  def test_snapshot_to_quote_requires_matching_contract_and_executable_ask(self):
    captured = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    snapshot = OrderBookSnapshot("polymarket", "token-1", captured, bids=(OrderBookLevel("0.40", "2"),), asks=(OrderBookLevel("0.45", "3"),))
    contract = MarketContract("polymarket", "m-1", "Valorant: A vs B - Map 1 Winner", yes_token_id="token-1", participant_a="A", participant_b="B")
    quote = snapshot_to_market_quote(snapshot, contract, mapping_confirmed=True)
    self.assertEqual((quote.yes_ask, quote.yes_bid, quote.depth), (0.45, 0.4, 3.0))
    with self.assertRaises(MarketDataNormalizationError):
        snapshot_to_market_quote(snapshot, MarketContract("polymarket", "m-2", "q", yes_token_id="token-2"))
    with self.assertRaises(MarketDataNormalizationError):
        snapshot_to_market_quote(OrderBookSnapshot("polymarket", "token-1", captured), contract)

  def test_binary_quote_combines_yes_and_no_books(self):
    captured = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    yes = OrderBookSnapshot("polymarket", "yes-1", captured, bids=(OrderBookLevel("0.60", "5"),), asks=(OrderBookLevel("0.65", "4"),))
    no = OrderBookSnapshot("polymarket", "no-1", captured, bids=(OrderBookLevel("0.30", "2"),), asks=(OrderBookLevel("0.35", "3"),))
    contract = MarketContract("polymarket", "m-1", "Valorant: A vs B", yes_token_id="yes-1", no_token_id="no-1")
    quote = snapshot_to_binary_market_quote(yes, contract, no_snapshot=no, mapping_confirmed=True)
    self.assertEqual((quote.yes_ask, quote.no_ask, quote.no_bid, quote.no_depth), (0.65, 0.35, 0.3, 3.0))


if __name__ == "__main__":
    unittest.main()
