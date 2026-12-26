# Agent 1 source-discovery audit — 2026-08-09

## Decision summary

This audit reviewed the repository's source registry against current first-party documentation. It does **not** approve any source for live trading or order placement. The system remains paper-trading only.

- **Usable now for bounded paper-research collection:** unauthenticated Kalshi public REST market data and unauthenticated Polymarket Gamma/CLOB public market data, subject to their developer terms and geographic/legal restrictions. Market data remains strictly post-freeze and outside `p_game`.
- **Usable only as a bounded research prototype:** OpenDota. The repository has already observed a 429 and stopped without evasion. Do not promote its data to production until intended-use and retention terms are cleared.
- **Application/contract required:** GRID Open Access for CS2/Dota 2 research; commercial Riot/GRID esports data for League of Legends and VALORANT; PandaScore for historical/post-match data. No application was submitted by this audit.
- **Excluded from this prediction-market product:** Riot's ordinary Developer APIs/Data Dragon as a production input, because Riot's published General, LoL, and VALORANT developer policies say products cannot feature betting or gambling functionality; Liquipedia, because its API eligibility page explicitly says betting-related projects are never accepted.
- **Not approved as generic collectors:** tournament pages, team social accounts, broadcast pages, and replay-download sites. Each would need a named source, explicit automation permission, provenance, and replay/data rights. Public visibility alone is not permission to scrape or redistribute.

This is an engineering policy audit, not legal advice. Contract language and jurisdiction-specific participation rules still require review by the project owner or counsel.

## Audited source inventory

### Kalshi public market data

- **Official documentation:** [Market-data quick start](https://docs.kalshi.com/getting_started/quick_start_market_data), [orderbook responses](https://docs.kalshi.com/getting_started/orderbook_responses), [rate limits](https://docs.kalshi.com/getting_started/rate_limits), [Developer Agreement entry point](https://docs.kalshi.com/welcome)
- **Titles:** whatever esports winner markets Kalshi lists, currently modeled for CS2, Dota 2, League of Legends, and VALORANT.
- **Fields:** series, events, markets, tickers, rules, status, open/close times, settlements, trades, YES/NO bids, fixed-point depth, and derived executable asks using the documented binary complement.
- **Access:** public REST `GET` at `https://external-api.kalshi.com/trade-api/v2`; the official quick start says these market-data endpoints need no authentication. WebSockets require authentication and are not approved here.
- **Rate limit:** Kalshi now documents token budgets for authenticated use (Basic read budget 200 tokens/second; most operations cost 10 tokens). Public collectors should remain substantially below that, cache, and exponentially back off on 429. Kalshi documents that 429 currently does not include `Retry-After`.
- **License/permitted use:** access is governed by Kalshi's Developer Agreement. Approved here only for read-only paper-research collection; redistribution/commercial use remains subject to the agreement and market-specific rules.
- **Capture/retention:** immutable timestamped raw JSON with endpoint/ticker provenance; retain the minimum needed for reproducibility and honor provider deletion requirements. Repository last successful capture: `2026-08-03T18:00:00Z`.
- **Status:** **candidate / bounded paper research**. No order endpoints, credentials, accounts, or wallets.

### Polymarket public market data

- **Official documentation:** [API introduction](https://docs.polymarket.com/api-reference/introduction), [market-data overview](https://docs.polymarket.com/market-data/overview), [rate limits](https://docs.polymarket.com/api-reference/rate-limits), [changelog](https://docs.polymarket.com/changelog)
- **Titles:** discoverable esports winner markets across CS2, Dota 2, League of Legends, and VALORANT, but every event still requires exact match/contract resolution.
- **Fields:** events, markets, tags, teams, outcome/token IDs, rules/resolution source, open/close times, order books, best executable asks, depth, spread, trades, liquidity, and final resolution.
- **Access:** public unauthenticated `GET` on Gamma and public orderbook/price endpoints on CLOB. Trading endpoints are out of scope. The Data API exists for trades/analytics but user-position endpoints are unnecessary.
- **Rate limit:** official current limits include Gamma `/events` 500 requests/10 seconds, Gamma `/markets` 300/10 seconds, CLOB `/book` 1,500/10 seconds, and `/books` 500/10 seconds. Cloudflare throttles over-limit requests. Repository collectors should remain far below these ceilings. New bulk discovery should use the documented keyset endpoints because offset endpoints are slated for deprecation.
- **License/permitted use:** approved only for read-only paper research after checking Polymarket terms and geographic restrictions. No wallet, authentication, or trading calls.
- **Capture/retention:** immutable timestamped Gamma metadata and CLOB books, with token/outcome mapping and exact capture time. Repository last successful capture: `2026-08-03T17:00:00Z`.
- **Status:** **candidate / bounded paper research**. Existing Valorant discoveries must remain rejected until independent fixture/team mapping is confirmed.

### GRID Open Access

- **Official documentation:** [GRID Open Access](https://grid.gg/open-access/), [application](https://grid.gg/open-access-application-form/)
- **Titles:** CS2 and Dota 2.
- **Fields advertised:** official historical/in-game data, match statistics, player performance, team statistics, and in-game events. GRID states Series Events is a separate paid product.
- **Access:** application-gated GRID data feeds/API.
- **Rate limit:** provider-specific approved quota; no request should be made before approval.
- **License/permitted use:** the public page describes eligibility for pre-revenue startups, academics, independent developers, researchers, and fans. It does not by itself grant this prediction-market project production betting rights. Application terms and written use approval control.
- **Capture/retention:** contract/application terms control both raw and derived data, attribution, and deletion. Preserve agreement version and dataset/feed revision.
- **Status:** **license review required**. Useful research candidate, not production-approved.
- **Failure reason:** no application or approved agreement; user identity and project representations are required.

### Riot official esports data through GRID

- **Official documentation:** [official VALORANT esports data](https://riotesportsdata.com/en-us/valorant/); the site identifies GRID as Riot's exclusive VALORANT data distribution partner and describes live data, fixtures, and commercial A/V feeds.
- **Titles:** League of Legends and VALORANT.
- **Fields advertised:** live in-game data, fixtures, tournaments, teams, players, match times, and commercial audio/visual feeds; exact historical coverage must be confirmed with GRID.
- **Access:** commercial contract through GRID; not a public developer API.
- **Rate limit / retention:** contract-specific.
- **License/permitted use:** only what the executed Riot/GRID agreement explicitly grants. The prediction-market use case must be disclosed and authorized in writing.
- **Status:** **contract required**; do not ingest before approval.
- **Failure reason:** no contract, coverage schedule, quota, retention terms, or explicit prediction-market permission.

### Riot Developer APIs and Data Dragon

- **Official documentation:** [Riot General Policies](https://developer.riotgames.com/policies/general), [League policy/docs](https://developer.riotgames.com/docs/lol), [VALORANT policy/docs](https://developer.riotgames.com/docs/valorant)
- **Titles:** League of Legends and VALORANT player/game ecosystem; Data Dragon provides League static patch/champion/item/rune metadata, not a professional esports match feed.
- **Fields:** static versions and game metadata; ordinary developer endpoints do not replace esports fixtures, roster history, or official tournament telemetry.
- **Access/rate limit:** public static files or registered developer keys, depending on endpoint.
- **License/permitted use:** Riot's published policies explicitly state that a product cannot feature betting or gambling functionality. Therefore these sources are not production inputs for this project unless Riot separately authorizes the use in writing.
- **Capture/retention:** the repository's existing static patch capture may remain an offline research artifact with provenance; it is not production evidence.
- **Status:** **excluded from production due to policy conflict**.
- **Failure reason:** betting/gambling prohibition and lack of separate written Riot authorization.

### PandaScore

- **Official documentation:** [overview](https://developers.pandascore.co/docs/introduction), [plan reference](https://developers.pandascore.co/docs/plan-reference), [rate limits](https://developers.pandascore.co/docs/rate-and-connections-limits), [getting started](https://developers.pandascore.co/docs/getting-started), [match lifecycle](https://developers.pandascore.co/docs/matches-lifecycle)
- **Titles:** CS2, Dota 2, League of Legends, and VALORANT.
- **Fields:** fixtures, schedules, results, format, opponents, rosters, leagues/series/tournaments; paid historical plans add games and player/team statistics. Availability varies by title and coverage flags.
- **Access:** Bearer-token REST. Fixtures/schedules/results/context are available on the free plan; detailed historical/post-match fields require the relevant paid plan. The token must stay in a secret store/environment variable and never enter URLs or raw captures.
- **Rate limit:** 1,000 REST requests/hour for Schedules, Results & Context; 10,000/hour for Historical & Post-Match and real-time plans. Observe `X-Rate-Limit-Remaining`. Pagination defaults to 50 and allows at most 100 rows/page.
- **License/permitted use:** plan access is not the same as permission for a prediction-market product. Obtain written confirmation covering the intended paper/commercial use, storage, derived models, and redistribution.
- **Capture/retention:** provider plan/contract controls; store coverage flags (`detailed_stats`, `complete`, `live_supported`) and match lifecycle state. Reject canceled, postponed, or incomplete records as appropriate.
- **Status:** **token + plan + terms review required**.
- **Failure reason:** no approved token or written use confirmation.

### OpenDota

- **Official/project documentation:** [OpenDota API](https://docs.opendota.com/), [OpenDota core repository](https://github.com/odota/core)
- **Title:** Dota 2.
- **Fields:** professional match IDs, team IDs, scores/results, start time, league/series IDs; match detail can include players, player slots/sides, picks/bans, heroes, patch/version, objectives, and replay-derived fields when present.
- **Access:** public GET endpoints, optionally a paid/API-key plan.
- **Rate limit:** the current repository policy uses approximately 60 requests/minute and fail-closed behavior. A 25-page repository probe observed HTTP 429 and stopped. Do not retry aggressively or evade limits.
- **License/permitted use:** suitable only for bounded research until API terms, replay rights, retention, and prediction-market use are explicitly cleared.
- **Capture/retention:** timestamp raw response, endpoint, match ID, parser version, and replay provenance. Do not treat a public replay URL as automatic redistribution or commercial-use permission.
- **Status:** **research only / terms review required**.
- **Failure reason:** intended-use and replay-rights ambiguity; observed throttling on broader collection.

### Valve / Steam Web API

- **Official documentation:** [Steam Web API](https://steamcommunity.com/dev), [Steam Web API Terms](https://steamcommunity.com/dev/apiterms)
- **Title:** Dota 2 where supported endpoints/data are available.
- **Fields:** interface-dependent match/game and Steam data; exact Dota endpoint availability and schema must be validated before collector work.
- **Access:** Valve states all Steam Web API use requires an API key and agreement to its API Terms. Keep the key confidential.
- **Rate limit:** 100,000 calls/day under the published terms unless Valve approves a higher limit.
- **License/permitted use:** terms allow an identified application to retrieve and present Steam Data subject to restrictions. They do not clearly authorize this prediction-market use; legal/terms review remains required.
- **Capture/retention:** only data allowed by the terms; store application/key provenance without persisting the key. Terms include privacy obligations for nonpublic end-user data.
- **Status:** **candidate for research after terms/key approval**, not production-approved.
- **Failure reason:** no approved key/application and no prediction-market use clearance.

### Liquipedia

- **Official documentation:** [API eligibility](https://liquipedia.net/api), [API Terms of Use](https://liquipedia.net/api-terms-of-use)
- **Titles:** broad esports coverage including all four target titles.
- **Access/rate limit:** approved LPDB API access normally; terms document no more than 60 requests/hour. Automated access to generated HTML pages is prohibited.
- **License/permitted use:** Liquipedia says betting-related projects involving real or virtual currency gambling are **never accepted**.
- **Status:** **rejected**.
- **Failure reason:** explicit policy incompatibility. Do not scrape HTML and do not request API access for this project.

### Replays, tournament feeds, schedules, and team announcements

No generic source in this category is production-approved by this audit.

- A replay parser is acceptable only for files lawfully obtained under terms that permit the intended analysis and retention. Preserve the raw replay hash, source URL, acquisition time, match ID, parser name/version, and rights record.
- An official tournament schedule or roster announcement may be captured only after registering that exact provider/domain and confirming its API or automated-access terms. A visible webpage or social post is not a blanket scraping license.
- Public announcements should be low-trust features with effective time, capture time, author/account identity, URL, correction/retraction status, and confidence. Never use private messages, leaked lineups, health data, or doxxed information.
- Broadcast extraction requires explicit rights. Do not infer that streaming access grants data-extraction or rebroadcast rights.

## Title-by-title lawful path

| Title | Best structured path | Current fallback | Main blocker |
|---|---|---|---|
| CS2 | GRID Open Access for research; GRID/PandaScore contract for broader use | Existing settled-market labels and research-only ESTA audit | Licensed roster/map/player history and replay rights |
| Dota 2 | GRID Open Access or licensed PandaScore; Valve/OpenDota after terms review | Existing bounded OpenDota capture | Terms, rate limits, roster completeness, and replay rights |
| League of Legends | Commercial Riot/GRID feed or PandaScore contract | Existing market labels; Riot static data only as offline research artifact | Riot Developer API betting prohibition; licensed esports history needed |
| VALORANT | Commercial Riot/GRID feed or PandaScore contract | Existing Polymarket discovery only, rejected until fixture mapping | Licensed fixtures/rosters/history and exact contract mapping |

## Registry changes made

`config/source_registry.json` was updated only where first-party evidence was clear:

1. Added exact audited rate-limit notes for Kalshi, Polymarket, PandaScore, and Steam.
2. Clarified that Riot/GRID esports data is contract-gated and requires explicit authorization for this use.
3. Changed Riot Data Dragon from a production candidate to excluded, while preserving the existing static capture as an offline research artifact.
4. Added Liquipedia as an explicitly rejected source so future collectors fail closed.
5. Kept OpenDota, GRID Open Access, PandaScore, and Valve unpromoted.

## Immediate source-acquisition recommendation

The highest-value lawful next step is to obtain written, use-case-specific access from **GRID** for CS2/Dota 2 and Riot esports data, or from **PandaScore** for fixtures plus historical/post-match data. The request must explicitly describe a pre-match prediction-market paper-research application and ask about model training, derived features, storage/retention, attribution, redistribution, and later commercial use. Until that approval exists, additional quantity from unofficial pages should not be substituted for reliable licensed roster, patch, map, and player data.

