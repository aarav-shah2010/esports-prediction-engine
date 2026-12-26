# Daily slate capture: 2026-08-06 UTC

The strict Polymarket Valorant contract file produced five deduplicated
series-level match candidates for August 6. The map legs were collapsed into
their parent series for the match slate; the individual token IDs remain in
the contract silver data for later quote capture.

| State | Count |
|---|---:|
| Candidates | 5 |
| Eligible predictions | 0 |
| Rejected | 5 |

Every candidate was rejected because the capture contains market contracts but
no independently permitted fixture/roster record that confirms the real-world
match mapping and lineup. This is intentional: a market question is not used
as a substitute for game data, and no `p_game` or paper BET was generated.

The reproducible command is:

```text
PYTHONPATH=src python3 -m esports_engine.cli build-slate \
  --contracts-input work/silver/polymarket_valorant_contracts_2026-08-03.jsonl \
  --day 2026-08-06 \
  --output work/silver/polymarket_valorant_slate_2026-08-06.jsonl
```

The raw contracts and output retain provider capture time and source URLs.
