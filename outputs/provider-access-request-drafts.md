# Provider-access request drafts

These drafts are preparation only. No application, account, credential, or commercial-use acceptance has been submitted. A parent/guardian and legal review are required before any market participation or provider agreement because the project owner is a minor.

## GRID Open Access — CS2/Dota 2 research prototype

**Subject:** Research access request for point-in-time esports model validation

**Project:** Read-only academic/research prototype for pre-match esports win-probability calibration. The system will remain paper-only, will not place orders, and will not redistribute raw data. It needs historical matches/series, maps, teams, players, rosters, patches, tournaments, and event timestamps to construct point-in-time features and evaluate leakage-resistant walk-forward models.

**Questions to confirm before use:**

- Are CS2/Dota 2 maps, rounds, player/team statistics, roster and patch metadata available for the requested date range?
- What are the API quotas, retention limits, attribution requirements, and deletion obligations?
- Is prediction-market or betting-related research permitted under the selected access tier? If not, can the use be limited to non-commercial academic validation?
- May derived aggregate features and published metrics be retained after access ends?

Reference: [GRID Open Access](https://grid.gg/open-access/).

## Riot / GRID — League of Legends and VALORANT

**Subject:** Permission and policy clarification for research-only esports data access

The project requests only sanctioned match, series, roster, patch, draft/map, tournament, and timestamp data needed for pre-match modeling. It will exclude private data, health data, scrim leaks, and any post-match feature from a pre-match prediction. No automated betting or order placement is requested.

**Questions:**

- Which official feed and license covers historical LoL/VALORANT esports data for research?
- Are commercial, prediction-market, or betting-adjacent analyses prohibited, restricted, or separately licensed?
- What are the approved collection rate, storage, attribution, and deletion rules?

Reference: [Riot developer portal](https://developer.riotgames.com/).

## Market venues — historical executable books

Request written confirmation from Kalshi and Polymarket on whether public APIs expose historical order-book/trade history for the requested esports contracts, and what retention, redistribution, rate-limit, fee, and market-resolution rules apply. The engine will use only public read endpoints and paper replay until those terms are reviewed.

- [Kalshi market-data documentation](https://docs.kalshi.com/getting_started/quick_start_market_data)
- [Polymarket market-data overview](https://docs.polymarket.com/market-data/overview)

The requested output is a license/terms decision and data dictionary, not credentials. Any source that cannot confirm permitted use remains marked `license_review_required` in `config/source_registry.json`.

## PandaScore — historical statistics candidate

PandaScore documents coverage for fixtures and historical CS2, League of Legends, Dota 2, and VALORANT statistics. Request the lowest-cost plan that supplies historical player/team/map/format/roster fields, and ask explicitly whether research tied to prediction-market evaluation is permitted. Do not send a token until the plan, retention, attribution, and commercial-use terms are accepted.
