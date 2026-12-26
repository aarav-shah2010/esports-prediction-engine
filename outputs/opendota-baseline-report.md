# OpenDota Dota 2 baseline audit

This is a game-only diagnostic on the 25-page OpenDota research capture. It uses the provider's match outcome and team IDs only; no Kalshi/Polymarket prices, odds, books, or closing data enter the model.

## Dataset quality

- 2,500 raw professional-match rows were captured across 25 pages.
- 2,328 rows normalized (93.12%); 172 were rejected because one or both stable team IDs were missing.
- The valid rows span 73.05 days, 441 stable teams, and 1,245 series IDs.
- The capture is not a complete historical corpus and remains terms-review/research-only.

## Sequential baseline

A time-decayed Elo model (`k=24`, 30-day half-life) predicted each row before updating on its result.

| Metric | Result |
|---|---:|
| Accuracy | 55.41% |
| Brier score | 0.2449 |
| Log loss | 0.6826 |
| ECE | 0.0285 |
| Coverage | 100% |
| Majority baseline | 52.92% |

| Minimum confidence | Accepted rows | Coverage | Accuracy |
|---:|---:|---:|---:|
| 55% | 861 | 36.98% | 58.77% |
| 60% | 339 | 14.56% | 64.31% |
| 65% | 134 | 5.76% | 75.37% |
| 70% | 50 | 2.15% | 74.00% |
| 75% | 18 | 0.77% | 72.22% |
| 80% | 6 | 0.26% | 83.33% |

The 83.33% figure is only six rows and does not meet the required coverage or prospective-paper gates. No 85–90% claim is supported. The next Dota experiment needs larger permitted history, roster/patch/player features, tournament-aware walk-forward splits, and executable-book replay after terms approval.
