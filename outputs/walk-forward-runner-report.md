# Sealed walk-forward runner smoke on current CS2 labels

The reusable walk-forward runner was exercised on the initial 1,534 parsed CS2 labels using only the existing point-in-time historical feature builder (recency-weighted form, head-to-head, games played, and placeholder map/patch/roster fields). It used chronological folds with 800 training rows, 200 calibration rows, a five-row embargo, and 200-row test blocks. Each fold fit a fresh NumPy logistic model, then fitted isotonic calibration and conformal intervals only on its calibration block. Later pages were kept outside this sealed runner smoke.

| Evaluation | Test rows | Accepted coverage | Accuracy | Brier | Log loss | ECE |
|---|---:|---:|---:|---:|---:|---:|
| All out-of-sample rows | 400 | 100.00% | 53.75% | 0.2527 | 0.8594 | 0.0711 |
| Safety gate (`min_confidence=0.55`, interval width ≤0.30) | 400 | 0.00% | n/a | n/a | n/a | n/a |

## Interpretation

This validates the evaluation plumbing and demonstrates why uncertainty must be reported with coverage: on the current sparse feature set, the conformal intervals are too wide for the configured selective gate, so it correctly abstains rather than fabricating high-confidence bets. The result is not a paper-trading run, contains no executable market prices, and does not pass any release gate.

The next run requires licensed roster/player/patch/map features and real pre-match order-book snapshots. It must remain sealed and prospective when used for the 500-decision/90-day release test.
