# Polymarket esports discovery and book probe

Captured 2026-08-03 through the documented public Gamma/CLOB endpoints. Discovery is intentionally title-tagged and then independently filtered; a tag result is not accepted as an esports contract merely because the tag name looks plausible.

| Tag query | Events | Markets | Candidate match-like | Strict resolver accepted | Result |
|---|---:|---:|---:|---:|---|
| `cs2` | 20 | 41 | 0 | 0 | Mostly tournament/prop questions; no current head-to-head winner event in this page |
| `dota2` | 1 | 20 | 0 | 0 | The International 2026 tournament-winner market set |
| `lol` | 45 | 711 | 0 | 0 | Mostly league/season/prop markets |
| `valorant` | 58 | 747 | 240 | 107 | Multiple upcoming BO3/BO5 match and map-winner events; props/totals rejected |
| `lcs` | 100 | 1,060 | 665 | 0 | Returned soccer fixtures; rejected as a false-positive tag query |

For the upcoming Valorant event “FunPlus Phoenix vs JD Gaming,” four explicit CLOB token books were captured for Map 1 and Map 2 YES/NO legs. Each normalized successfully:

| Token books | Best bid | Best ask | Bid levels | Ask levels |
|---:|---:|---:|---:|---:|
| 4 | $0.43–$0.48 | $0.52–$0.57 | 17–28 | 17–28 |

The two YES-token books were also converted to provider-neutral quotes: Map 1 ask $0.57, bid $0.48, depth 9,785.68; Map 2 ask $0.57, bid $0.48, depth 9,191.04. Their `mapping_confirmed` flag remains false because no permitted Valorant structured match record exists yet, so the decision layer would PASS regardless of apparent price edge.

The books were captured at approximately 2026-08-03 20:53:44 UTC. They are executable snapshots, not historical replay data; no trade or order was placed. Market prices remain isolated from the game-only model and are used only after `p_game` is frozen.

Raw discovery pages are in [work/raw](<<local-path>), including `polymarket_*_events_2026-08-03.jsonl` and `polymarket_valorant_books_2026-08-03.jsonl`.

The 107 accepted contracts were materialized into the silver-layer file [polymarket_valorant_contracts_2026-08-03.jsonl](<local-path>); the 640 rejected markets were not silently promoted.

Because no permitted Valorant structured match/roster feed is currently available, the new contract-to-match alignment gate would reject these contracts for trading rather than guess an identity. No paper BET was issued from this discovery probe.
