# Title data-readiness report

Generated 2026-08-03 from the currently captured, read-only Kalshi corpus and the source registry. This is an admission gate for title-specific modeling, not a claim that more raw rows automatically improve prediction.

## Entry criteria

A title must have all six checks below before it enters the production candidate set:

- at least 10,000 historical maps **or** 3,000 historical series from a permitted structured source;
- stable entity identifiers;
- reliable, timezone-aware timestamps;
- point-in-time roster history;
- patch/version history;
- at least 100 matching prediction-market contracts.

The current settled Kalshi rows are winner labels, not a licensed structured match/series feed. They therefore count as market labels only; they do not satisfy the structured-history, roster, or patch checks. A research-only OpenDota capture now adds 2,328 normalized map-level rows and 1,245 series IDs, but that remains below the 10,000-map/3,000-series threshold and is not yet a permitted betting feature source.

| Title | Captured market labels | Structured history | Stable IDs | Timestamps | Roster history | Patch history | Matching markets | Score | Eligible |
|---|---:|:---:|:---:|:---:|:---:|:---:|---:|---:|:---:|
| CS2 | 1,536 | no | yes | yes | no | no | yes (1,536) | 2/6 | no |
| Dota 2 | 385 | no | yes | yes | no | no | yes (385) | 2/6 | no |
| League of Legends | 673 | no | yes | yes | no | no | yes (673) | 2/6 | no |
| VALORANT | 483 | no | yes | yes | no | no | yes (483) | 2/6 | no |

## Interpretation

The broad-source inventory is useful for discovery, but no unapproved “random” source is silently promoted to betting data. PandaScore and OpenDota are connector-ready but require the relevant token/plan and terms review. GRID/Riot or another permitted provider is needed for reliable roster, patch, map, and player features. EsportsBench and ESTA remain research-only until their licenses and intended use are reviewed.

No title is currently eligible for a high-confidence production candidate set. The next measurable step is to obtain permitted structured history and build point-in-time joins; then rerun this gate before any title-specific paper signal is considered.
