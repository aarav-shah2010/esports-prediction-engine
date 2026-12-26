# Read-only data-acquisition snapshot

Captured on 2026-08-03 from the official public Kalshi market-data API. The raw responses are in `work/raw/` and are deliberately not treated as model evidence yet.

| Kalshi series | Open market rows captured |
|---|---:|
| Counter-Strike 2 game winner (`KXCS2GAME`) | 94 |
| Dota 2 game winner (`KXDOTA2GAME`) | 16 |
| League of Legends game winner (`KXLOLGAME`) | 211 |
| VALORANT game winner (`KXVALORANTGAME`) | 54 |

The raw-row quality pass found **375/375 rows structurally valid** (no duplicate identifiers, missing titles/questions, invalid prices, or inverted open/close timestamps). The fail-closed contract resolver accepted **372/375** rows: all CS2 (94), Dota 2 (16), and VALORANT (54), plus 208/211 League of Legends rows. The three rejected League rows explicitly asked whether `Tie` would win; they are excluded because the current model supports only two-team winner contracts.

The response includes current market identifiers, questions, bid/ask fields, volume, event tickers, and market status. This is enough to begin contract discovery and point-in-time quote capture, but it is not a historical training set. It contains no verified match labels, roster/patch feature history, complete order-book history, or 90-day prospective paper-trading evidence.

Polymarket’s first five open-event pages were also archived for endpoint validation; that page was not esports-specific. A dedicated esports query still requires confirmed tag/search semantics and should be added only after validating the official API contract.

The collector now exposes the documented `--tag-slug` parameter and a read-only `/sports` metadata call for that validation, but it does not treat a tag-filtered response as esports data until returned event titles, game identifiers, and contract rules are independently resolved.

A bounded order-book probe also succeeded for one CS2 ticker; the normalized result is documented in [orderbook-capture-probe.md](orderbook-capture-probe.md). This confirms the executable-book ingestion path, but one snapshot is not a historical book or a fill-performance sample.

Additional official settled pages were captured for `KXCS2GAME` and `KXLOLGAME` and deduplicated by market ticker. They expanded the diagnostic label corpus to 1,536 CS2 and 673 League of Legends matches; the raw page captures remain in `work/raw/` with their request and capture provenance.

One bounded OpenDota `/api/proMatches` page was also captured through the read-only connector. It returned 100 professional Dota 2 rows, and all 100 passed stable-ID, outcome, and timezone-aware timestamp normalization. The summary page exposed no player rosters, so it does not satisfy the roster/patch readiness gate and remains research-only pending terms review; details are in [opendota-normalization-report.md](opendota-normalization-report.md).

Two explicit OpenDota match-detail pages were then captured to validate the richer path. Both normalized successfully with 5+5 player IDs, patch `60`, series IDs, league IDs, and point-in-time start times; see [opendota-detail-report.md](opendota-detail-report.md). This is a connector/normalizer validation sample, not release evidence.

Polymarket's documented tag discovery was also exercised for `cs2`, `dota2`, `lol`, `valorant`, and `lcs`. The `lcs` result was rejected as a false-positive because it returned soccer fixtures; the Valorant result yielded 240 match-like winner markets, and four explicit CLOB token books were normalized for one upcoming match. Full details are in [polymarket-esports-discovery-report.md](polymarket-esports-discovery-report.md).

Riot Data Dragon's public version and NA realm pages were captured as a patch registry: 496 versions were returned and the current NA realm/Data Dragon version was `16.15.1`. This is static metadata only; it does not satisfy the required match/roster feature history. See [riot-patch-registry-report.md](riot-patch-registry-report.md).

No order, account, credential, or wallet operation was performed.
