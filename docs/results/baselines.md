# Rule and TF-IDF baselines on the labels (grouped evaluation, untuned)

All numbers are measured (M). Values are percentages. Learned models are fitted on the training part of each fold only (vectorizer and encoder are inside the pipeline). Same 5 folds and 10 seeds as the floors.

## Fixed settings (no tuning)

- TF-IDF: {'ngram_range': (1, 2), 'lowercase': True, 'min_df': 2}.
- Logistic regression: {'class_weight': 'balanced', 'C': 1.0, 'max_iter': 2000, 'random_state': 0}.
- Rule A patterns (written in baselines.py, not tuned on the labels): number, percentage, currency, year, named_product, action_word. A sentence that matches any pattern is concrete; otherwise it is risk in Risk Factors and vague elsewhere. Reading of the task text: the concrete test comes first, so a Risk Factors sentence with a number is concrete.

## Three classes, n = 234 (median over 10 seeds [min to max])

| metric | majority class (floor) | section rule (floor) | A rule (unfitted) | B TF-IDF + LR, text | C TF-IDF + LR, text + section |
|---|---|---|---|---|---|
| accuracy | 49.1 [49.1 to 49.1] | 68.8 [68.8 to 68.8] | 66.2 [66.2 to 66.2] | 73.1 [70.1 to 75.6] | 70.5 [69.7 to 73.1] |
| macro_f1 | 22.0 [22.0 to 22.0] | 51.4 [51.4 to 51.4] | 62.1 [62.1 to 62.1] | 67.8 [64.5 to 70.3] | 62.9 [60.6 to 65.9] |
| precision_concrete | 0.0 [0.0 to 0.0] | 50.9 [50.9 to 50.9] | 52.9 [52.9 to 52.9] | 66.4 [63.0 to 68.5] | 56.3 [54.0 to 59.5] |
| recall_concrete | 0.0 [0.0 to 0.0] | 96.7 [96.7 to 96.7] | 45.0 [45.0 to 45.0] | 60.8 [55.0 to 70.0] | 79.2 [71.7 to 83.3] |
| f1_concrete | 0.0 [0.0 to 0.0] | 66.7 [66.7 to 66.7] | 48.6 [48.6 to 48.6] | 64.3 [58.9 to 67.2] | 64.8 [62.8 to 69.4] |
| precision_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] | 48.1 [48.1 to 48.1] | 52.6 [47.5 to 58.3] | 52.4 [47.1 to 60.0] |
| recall_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] | 66.1 [66.1 to 66.1] | 52.5 [47.5 to 55.9] | 28.8 [22.0 to 32.2] |
| f1_vague | 0.0 [0.0 to 0.0] | 0.0 [0.0 to 0.0] | 55.7 [55.7 to 55.7] | 52.6 [47.5 to 55.7] | 36.9 [30.2 to 41.8] |
| precision_risk | 49.1 [49.1 to 49.1] | 85.8 [85.8 to 85.8] | 87.3 [87.3 to 87.3] | 87.3 [84.3 to 88.3] | 85.8 [85.8 to 85.8] |
| recall_risk | 100.0 [100.0 to 100.0] | 89.6 [89.6 to 89.6] | 77.4 [77.4 to 77.4] | 90.9 [88.7 to 93.9] | 89.6 [89.6 to 89.6] |
| f1_risk | 65.9 [65.9 to 65.9] | 87.7 [87.7 to 87.7] | 82.0 [82.0 to 82.0] | 89.1 [86.4 to 90.4] | 87.7 [87.7 to 87.7] |

| model | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| majority class (floor) | 49.1 [42.2 to 57.1] | 22.0 [19.8 to 24.2] |
| section rule (floor) | 68.8 [62.6 to 75.0] | 51.4 [47.5 to 55.0] |
| A rule (unfitted) | 66.2 [59.4 to 72.7] | 62.1 [54.4 to 68.9] |
| B TF-IDF + LR, text | 75.2 [68.9 to 81.7] | 69.7 [62.1 to 77.1] |
| C TF-IDF + LR, text + section | 71.8 [66.4 to 77.2] | 64.2 [56.9 to 70.4] |

Rule A and the floors do not depend on the random split, so their range over seeds is zero; the bootstrap interval (seed 0 predictions only, so its point value can differ from the median) is the honest uncertainty. Precision, recall and F1 of a class that is never predicted are 0 here.

## Paired difference in macro-F1 per seed (model minus section rule)

| seed | B minus section rule | C minus section rule |
|---|---|---|
| 0 | +18.3 | +12.7 |
| 1 | +13.1 | +9.2 |
| 2 | +18.9 | +11.2 |
| 3 | +16.1 | +14.4 |
| 4 | +16.0 | +12.0 |
| 5 | +18.8 | +11.0 |
| 6 | +18.2 | +10.7 |
| 7 | +16.6 | +14.2 |
| 8 | +15.6 | +11.6 |
| 9 | +16.0 | +10.4 |
| **median** | **+16.4** | **+11.4** |
| min to max | +13.1 to +18.9 | +9.2 to +14.4 |

Units: percentage points of macro-F1. The section rule is the same in every seed, so the spread comes from the learned model. With n = 234 from 97 companies this is a small sample; read it together with the bootstrap intervals above.

## Hard question: Business and MD&A rows, concrete versus vague (separate table), n = 102

- 51 companies; classes: concrete 58, vague 44; sections: Business 75, MD&A 27.
- Macro-F1 here averages two classes. Splits are made again on this subset (5 folds, seeds 0 to 9). The floor is section-agnostic: the majority class of the training part.

| metric | D TF-IDF + LR, text + section | majority of training part (floor) |
|---|---|---|
| accuracy | 52.9 [46.1 to 56.9] | 56.9 [56.9 to 56.9] |
| macro_f1 | 52.2 [44.5 to 55.5] | 36.2 [36.2 to 36.2] |
| precision_concrete | 58.8 [52.5 to 61.3] | 56.9 [56.9 to 56.9] |
| recall_concrete | 56.9 [48.3 to 65.5] | 100.0 [100.0 to 100.0] |
| f1_concrete | 58.2 [51.4 to 63.3] | 72.5 [72.5 to 72.5] |
| precision_vague | 45.6 [36.6 to 50.0] | 0.0 [0.0 to 0.0] |
| recall_vague | 46.6 [34.1 to 50.0] | 0.0 [0.0 to 0.0] |
| f1_vague | 46.4 [35.3 to 48.4] | 0.0 [0.0 to 0.0] |

| model | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| D TF-IDF + LR, text + section | 52.9 [43.9 to 61.7] | 52.3 [43.4 to 60.4] |
| majority of training part (floor) | 56.9 [45.2 to 67.6] | 36.2 [31.1 to 40.3] |

accuracy: D median 52.9, floor median 56.9, bootstrap intervals overlap; macro-F1: D median 52.2, floor median 36.2, bootstrap intervals do not overlap. Few rows and companies: treat as indicative only.

## Descriptive only, not an evaluation result

Model B trained on all rows (no split). Coefficient of concrete minus coefficient of vague; word or two-word phrase and value.

| toward concrete | toward vague |
|---|---|
| platform (+1.02) | intelligence ai (-1.14) |
| when (+0.86) | infrastructure (-1.07) |
| we have (+0.83) | business (-1.00) |
| by (+0.78) | software (-0.98) |
| powered (+0.77) | in our (-0.96) |
| algorithms (+0.76) | and ai (-0.93) |
| built (+0.71) | product and (-0.75) |
| customers to (+0.71) | ai (-0.74) |
| provider (+0.70) | other (-0.71) |
| fresh (+0.68) | products (-0.71) |
| ai powered (+0.68) | see (-0.69) |
| solution (+0.68) | system (-0.69) |
| with (+0.64) | growth (-0.68) |
| 2024 (+0.63) | cloud and (-0.67) |
| user (+0.63) | potential (-0.67) |
| underwriting (+0.62) | continue to (-0.67) |
| customers (+0.62) | continue (-0.67) |
| delivery (+0.62) | include (-0.66) |
| c3 (+0.61) | intelligence and (-0.65) |
| scale (+0.61) | companies (-0.64) |

## What this says and does not say

These are untuned baselines on a small labeled set. No embeddings, no LLM, no tuning. They show how far words alone get against the section rule; they do not show how a better model will do.
