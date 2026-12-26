# Initial real-data baseline

Using the initial settled binary match-winner snapshot from the public Kalshi `KXCS2GAME` series, the collector parsed **1,534 CS2 matches** from **3,211 deduplicated contract rows**. The data spans **70.4 days** (2026-05-25 through 2026-08-03), so it does not yet satisfy the required 90-day prospective gate. Later pagination captures add two deduplicated CS2 matches; this report remains the sealed initial baseline.

The point-in-time game-only baseline was a sequential, time-decayed Elo model. It did not use Kalshi prices, bid/ask values, volume, or closing lines as features.

| Metric | Result |
|---|---:|
| Accuracy | 50.46% |
| Brier score | 0.2503 |
| Log loss | 0.6937 |
| ECE | 0.0594 |
| Coverage | 100% |

This is an honest baseline, not a profitable strategy and not evidence for the 85–90% target. It confirms that raw settled market labels alone do not produce the desired edge. The next model iteration needs permitted team/player, roster, patch, map, tournament, and schedule features, plus executable historical order-book snapshots and a sealed prospective paper run.
