# OpenDota Dota 2 feature walk-forward audit

This sealed diagnostic uses the 2,328 valid rows from the 25-page OpenDota capture. Each feature vector was built immediately before the row's result was added to the historical builder. No market field is present.

Configuration: 1,200 training rows, 300 held-out calibration rows, 20-row embargo, two 400-row test blocks, deterministic NumPy logistic model, held-out isotonic calibration and conformal interval, selective gate with lineup confirmation disabled only because the public summary rows contain no lineup data.

| Metric | All test rows | Gate-accepted rows |
|---|---:|---:|
| Test rows | 800 | 0 |
| Accuracy | 59.13% | not defined |
| Coverage | 100% | 0% |
| Brier | 0.2384 | not defined |
| Log loss | 0.7096 | not defined |
| ECE | 0.0563 | not defined |

The model improves raw accuracy over the 55.41% Elo diagnostic on this sample, but calibration fails the required ECE < 0.03 gate and the uncertainty gate accepts no rows. The feature vector currently has no verified player roster, map, side, or semantic patch information, so this is not evidence of a tradable edge or the 85–90% target.
