# Student (MiniLM + logistic regression) trained on teacher labels

Aggregates only, no sentence text. Values are percentages. M = measured. Rule and plan: docs/decisions.md 2026-11-21 "Teacher-student plan: pre-registration of the sampling rule and the student acceptance rule". One section per batch set; a rerun replaces its own section.

## Batches 1

Training set: 1500 teacher-labeled sentences (1500 sampled, 0 invalid dropped). Student: MiniLM (frozen) + logistic regression {'class_weight': 'balanced', 'C': 1.0, 'max_iter': 2000, 'random_state': 0}, text only, no tuning.

- batch1_ids: sha256 d1bd4fb9a8108afc93dd78c917ea0f3f40613d2f298deadde7815327c03d35a1
- batch1_labels: sha256 ec3094ee0327476a52e50d9de3f96a3384f25934c17840e27bbc1781d49ee424

Training labels by section:

```
label         concrete  risk  vague   All
section                                  
Business           281    53    266   600
MD&A               188    19    193   400
Risk Factors        41   363     96   500
All                510   435    555  1500
```

Training labels by filing year:

```
label  concrete  risk  vague   All
year                              
2022        118    65    117   300
2023        122    68    110   300
2024        102    92    106   300
2025         93   108     99   300
2026         75   102    123   300
All         510   435    555  1500
```

### Results (point value [95% cik bootstrap interval, 2,000 resamples, seed 0])

| evaluation | n | accuracy | macro-F1 |
|---|---|---|---|
| 234 evaluation sentences against the existing labels | 234 | 81.6 [76.4 to 86.9] | 78.8 [72.7 to 84.6] |
| owner gold labels (three classes) | 52 | 55.8 [42.3 to 69.1] | 55.3 [40.2 to 68.8] |

For reference (M, earlier documents): model B 67.8 and model E 70.3 on the 234; model B 46.6, model E 56.7 and Gemini 85.5 against the owner labels on the 52; Gemini 88.9 on the 234.

Agreement with the cached Gemini 3.5 Flash Lite labels on the 234: accuracy 80.3 [74.7 to 86.3], kappa 68.8 (n = 234; 0 invalid Gemini outputs dropped).

### Learning curve (nested subsets of one fixed random order, seed 0; point values only)

| training size | macro-F1 on the 234 | macro-F1 on the owner gold |
|---|---|---|
| 500 | 76.0 | 54.9 |
| 1000 | 77.8 | 59.0 |
| 1500 | 78.8 | 55.3 |

### Decision

Registered rule (information unless two batches were used; point values decide, intervals are reported):
- (a) macro-F1 on the 234 sentences, three classes, at least 75.0: 78.8 -> met
- (b) macro-F1 against the owner gold labels on the 52 three-class sentences, at least 65.0: 55.3 -> NOT met
BATCH 1 ONLY: informational; the registered verdict uses batch 2, or batch 1 if the owner stops early (to be stated)

Limits: teacher labels come from an AI and inherit its bias (the owner gold labels, n = 52 and one annotator, are the independent check); the thresholds are proposals fixed before any teacher label; 8-K sentences are not covered; the intervals are wide.
