# Embeddings + logistic regression (model E) against model B (grouped evaluation, untuned)

All numbers are measured (M). Values are percentages. Same 234 evaluation sentences, same grouped 5-fold CV by cik, same 10 seeds and same cluster bootstrap as docs/results/baselines.md.

## Fixed settings (no tuning)

- Encoder: sentence-transformers/all-MiniLM-L6-v2, device cpu, batch size 32, normalize_embeddings=True; frozen, not fine-tuned. Text only, no section feature.
- Versions: sentence-transformers 5.6.0, torch 2.11.0.
- Logistic regression (same as model B): {'class_weight': 'balanced', 'C': 1.0, 'max_iter': 2000, 'random_state': 0}.
- Embedding cache: data/emb_cache/ (git-ignored).

## Decision rule (fixed before any run)

- IMPROVED if the median paired macro-F1 difference E minus B is at least +3.0 points AND it is positive in at least 8 of the 10 seeds. Otherwise NOT IMPROVED.
- This is a decision rule, not a significance test.

## Three classes, n = 234 (median over 10 seeds [min to max])

| metric | section rule (floor) | B TF-IDF + LR, text | E MiniLM + LR, text |
|---|---|---|---|
| accuracy | 68.8 [68.8 to 68.8] | 73.1 [70.1 to 75.6] | 74.4 [73.5 to 76.9] |
| macro_f1 | 51.4 [51.4 to 51.4] | 67.8 [64.5 to 70.3] | 70.3 [69.1 to 73.4] |
| precision_concrete | 50.9 [50.9 to 50.9] | 66.4 [63.0 to 68.5] | 63.3 [62.1 to 68.3] |
| recall_concrete | 96.7 [96.7 to 96.7] | 60.8 [55.0 to 70.0] | 65.0 [61.7 to 71.7] |
| f1_concrete | 66.7 [66.7 to 66.7] | 64.3 [58.9 to 67.2] | 63.9 [63.3 to 69.9] |
| precision_vague | 0.0 [0.0 to 0.0] | 52.6 [47.5 to 58.3] | 52.5 [50.7 to 56.9] |
| recall_vague | 0.0 [0.0 to 0.0] | 52.5 [47.5 to 55.9] | 59.3 [57.6 to 64.4] |
| f1_vague | 0.0 [0.0 to 0.0] | 52.6 [47.5 to 55.7] | 56.7 [54.0 to 59.7] |
| precision_risk | 85.8 [85.8 to 85.8] | 87.3 [84.3 to 88.3] | 93.9 [92.6 to 97.0] |
| recall_risk | 89.6 [89.6 to 89.6] | 90.9 [88.7 to 93.9] | 87.0 [85.2 to 87.8] |
| f1_risk | 87.7 [87.7 to 87.7] | 89.1 [86.4 to 90.4] | 90.5 [89.6 to 90.9] |

| model | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| section rule (floor) | 68.8 [62.6 to 75.0] | 51.4 [47.5 to 55.0] |
| B TF-IDF + LR, text | 75.2 [68.9 to 81.7] | 69.7 [62.1 to 77.1] |
| E MiniLM + LR, text | 74.4 [68.6 to 80.3] | 70.1 [64.0 to 76.1] |

The bootstrap interval uses seed 0 predictions only, so its point value can differ from the median.

## Paired difference in macro-F1 per seed

| seed | E minus B | E minus section rule | B minus section rule (reference) |
|---|---|---|---|
| 0 | +0.4 | +18.7 | +18.3 |
| 1 | +5.4 | +18.5 | +13.1 |
| 2 | +1.8 | +20.7 | +18.9 |
| 3 | +5.8 | +21.9 | +16.1 |
| 4 | +2.2 | +18.2 | +16.0 |
| 5 | +0.7 | +19.4 | +18.8 |
| 6 | +1.9 | +20.1 | +18.2 |
| 7 | +1.1 | +17.7 | +16.6 |
| 8 | +3.1 | +18.7 | +15.6 |
| 9 | +3.0 | +19.0 | +16.0 |
| **median** | **+2.0** | **+18.9** | **+16.4** |
| min to max | +0.4 to +5.8 | +17.7 to +21.9 | +13.1 to +18.9 |

Units: percentage points of macro-F1.

## Hard question: Business and MD&A rows, concrete versus vague (report only, not part of the decision rule), n = 102

- 51 companies; classes: concrete 58, vague 44.
- Splits are made again on this subset; macro-F1 averages two classes.

| metric | E MiniLM + LR, text (hard question) | majority of training part (floor) |
|---|---|---|
| accuracy | 65.7 [62.7 to 68.6] | 56.9 [56.9 to 56.9] |
| macro_f1 | 65.3 [62.5 to 68.3] | 36.2 [36.2 to 36.2] |
| precision_concrete | 70.9 [69.2 to 74.1] | 56.9 [56.9 to 56.9] |
| recall_concrete | 67.2 [62.1 to 70.7] | 100.0 [100.0 to 100.0] |
| f1_concrete | 69.0 [65.5 to 71.9] | 72.5 [72.5 to 72.5] |
| precision_vague | 59.6 [56.0 to 63.0] | 0.0 [0.0 to 0.0] |
| recall_vague | 63.6 [59.1 to 70.5] | 0.0 [0.0 to 0.0] |
| f1_vague | 61.5 [59.6 to 65.2] | 0.0 [0.0 to 0.0] |

| model | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| E MiniLM + LR, text (hard question) | 65.7 [56.7 to 75.0] | 65.3 [56.1 to 74.4] |
| majority of training part (floor) | 56.9 [45.2 to 67.6] | 36.2 [31.1 to 40.3] |

E median accuracy 65.7 against the 56.9% floor (above it). Few rows and companies: indicative only.

## Decision

Median E minus B: +2.0 points; positive in 10 of 10 seeds (rule: at least +3.0 and at least 8 seeds).

EMBEDDINGS DECISION: NOT IMPROVED

## What this says and does not say

One frozen encoder, one classifier, no tuning, n = 234 from 97 companies. The result compares two untuned models on a small labeled set; it does not show how a tuned model or an LLM would do.
