# OpenDota Dota 2 Glicko diagnostic

This is a game-only diagnostic on the same 2,328 valid rows used by the Elo
audit. It uses stable provider team IDs and the outcome only; market prices,
order books, and settlement data are excluded. Rows are ordered by match time,
and each prediction is recorded before the corresponding update.

| Metric | Glicko result |
|---|---:|
| Rows | 2,328 |
| Accuracy | 55.71% |
| Brier score | 0.2565 |
| Log loss | 0.7187 |
| ECE | 0.1029 |
| Coverage | 100% |

The uncertainty-aware rating improves neither calibration nor the release
criteria on this bounded, terms-review sample. Confidence filtering is also
not a substitute for coverage: the 80%-confidence subset contains 332 rows at
65.36% accuracy. This result is diagnostic only and does not support a live or
paper-trading edge.
