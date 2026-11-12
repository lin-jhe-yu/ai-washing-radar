# Floor baselines on the 256 labels (grouped evaluation, nothing trained)

All numbers are measured (M). Values are percentages. The floors learn only from the training part of each fold.

## Data

- Final n = 234 sentences from 97 companies (groups = cik) and 99 filings.
- Excluded: ids 1 to 20 (calibration, 20 rows); label not_ai, ids [36, 180] (inside ids 1 to 20: none).
- Classes: concrete 60, vague 59, risk 115.
- Sections: Risk Factors 120, Business 85, MD&A 29.
- Rows tagged generic_capability: 17 (labels used as they stand).
- Splits: StratifiedGroupKFold, 5 folds, shuffle, groups = cik, stratified on label, seeds 0 to 9.

## Out-of-fold metrics: median over 10 seeds [min to max]

| metric | majority class | section rule |
|---|---|---|
| accuracy | 49.1 [49.1 to 49.1] | 68.8 [68.8 to 68.8] |
| macro_f1 | 22.0 [22.0 to 22.0] | 51.4 [51.4 to 51.4] |
| precision_concrete | 0.0 [0.0 to 0.0] | 50.9 [50.9 to 50.9] |
| recall_concrete | 0.0 [0.0 to 0.0] | 96.7 [96.7 to 96.7] |
| f1_concrete | 0.0 [0.0 to 0.0] | 66.7 [66.7 to 66.7] |
| precision_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] |
| recall_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] |
| f1_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] |
| precision_risk | 49.1 [49.1 to 49.1] | 85.8 [85.8 to 85.8] |
| recall_risk | 100.0 [100.0 to 100.0] | 89.6 [89.6 to 89.6] |
| f1_risk | 65.9 [65.9 to 65.9] | 87.7 [87.7 to 87.7] |

Precision, recall and F1 of a class that is never predicted are 0 by definition here.

Every range is zero: the training majority never changes between folds and seeds, so both floors predict identically in all 10 seeds. The spread over seeds says nothing for these floors; the uncertainty is in the bootstrap below.

## Cluster bootstrap over ciks (2000 resamples, seed 0), out-of-fold predictions of seed 0

95 percent percentile interval; whole companies are resampled, not sentences.

| floor | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| majority class | 49.1 [42.2 to 57.1] | 22.0 [19.8 to 24.2] |
| section rule | 68.8 [62.6 to 75.0] | 51.4 [47.5 to 55.0] |

## Check only, NOT a held-out result

The section rule learned and evaluated on the same rows, no split: accuracy 68.4 on all 256 rows (all four labels, nothing excluded), and 68.8 on the 234 rows used above. This only checks the earlier arithmetic estimate of about 68.4 percent; it is an in-sample number and says nothing about generalization.

## What this says and does not say

Nothing has been trained. The floors say how much a model must beat; they say nothing about how a model will do.
