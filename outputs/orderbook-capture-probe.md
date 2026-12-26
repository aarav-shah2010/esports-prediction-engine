# Executable order-book capture probe

On 2026-08-03, the bounded read-only collector captured one live Kalshi CS2 order-book page for ticker `KXCS2GAME-26AUG0504001WINCYB-CYB` and stored the immutable response at `work/raw/kalshi_cs2_orderbooks_probe_2026-08-03.jsonl`.

The provider payload contained separate YES and NO bids. The normalizer converted NO bids to executable YES asks using `YES ask = 1 − NO bid`, preserving exact Decimal prices and the provider capture timestamp.

| Field | Value |
|---|---:|
| Capture time (UTC) | 2026-08-03 19:54:13.993937 |
| Best YES bid | $0.0600 (32 contracts) |
| Best YES ask | $0.5900 (32 contracts) |
| YES bid depth captured | 2,022 contracts |
| YES ask depth captured | 2,013 contracts |

This is a connectivity and normalization probe, not historical evidence and not a trading signal. It does not establish liquidity persistence, fill probability, or profitability. The collector remains explicit-ticker, bounded, GET-only, and paper-only.

The equivalent Polymarket CLOB path was also probed against one currently accepting public token book (the raw page is `work/raw/polymarket_orderbook_probe_2026-08-03.jsonl`). Its direct token levels normalized to a best bid of $0.17 and best ask of $0.22. That probe is deliberately not treated as an esports market; it validates the venue adapter only.
