# Initial game-feature baseline

A point-in-time CS2 feature builder was run on the initial 1,534 settled matches. Features were generated strictly before each match from prior outcomes: recency-weighted team form, head-to-head history, map/patch/side placeholders, games played, and roster-continuity fields. No market price, bid, ask, volume, or closing-line field was used. Later pages were kept outside this sealed baseline.

Chronological split: 60% train, 20% unused calibration window, 20% untouched test window.

| Test metric | Result |
|---|---:|
| Accuracy | 54.87% |
| Brier score | 0.2493 |
| Log loss | 0.6921 |
| ECE | 0.0302 |
| Test coverage | 100% |

The test-set majority-class accuracy was 55.84%, so this first feature model is not yet a usable edge. A selective threshold of 0.55 produced 56.83% accuracy at 59.61% coverage; higher thresholds had too few observations and did not approach the release target. This is why richer licensed telemetry, proper map/patch/roster data, and executable historical books remain required.
