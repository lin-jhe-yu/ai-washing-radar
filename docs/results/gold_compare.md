# Gold comparison: owner labels against the existing labels, Gemini and model B

All numbers are measured (M); values are percentages (kappa also in percent of 1.0). Pre-registered in docs/decisions.md (2026-11-17 and 2026-11-19 "Gold comparison: pre-registration of details"). The owner labels are frozen (sha256 c2046f6deef2e8a565bcae477e7d2e65c60f53c0b0a982c26c2f485e37bb25f0) and were not edited. Intervals: cluster bootstrap by cik, 2000 resamples, seed 0, 95 percent. n = 54 sentences (32 concrete, 13 vague, 7 risk, 2 not_ai by the owner); the three-class comparisons use n = 52 from 38 companies. Results are indicative only; per-class numbers are not interpreted.

## 1. Owner labels against the existing labels

| classes | n | accuracy [95% interval] | Cohen's kappa [95% interval] |
|---|---|---|---|
| four (concrete, vague, risk, not_ai) | 54 | 77.8 [68.4 to 87.7] | 61.9 [45.2 to 77.0] |
| three (not_ai rows removed) | 52 | 80.8 [70.9 to 90.2] | 66.1 [48.4 to 81.7] |

The existing labels contain no not_ai (the evaluation set keeps three classes), so the two not_ai rows count as disagreements in the four-class row.

## 2. Gemini and model B against the owner labels versus the existing labels (same 52 sentences, three classes)

Gemini: the single cached run of gemini-3.5-flash-lite (invalid outputs in these rows: 0, counted as wrong). Model B: median over 10 seeds of the out-of-fold predictions; its interval comes from the seed 0 predictions only, so the point value of the interval can differ from the median.

| model | reference labels | accuracy | macro-F1 | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|---|---|---|
| Gemini | owner | 86.5 | 85.5 | 86.5 [77.4 to 94.4] | 85.5 [74.7 to 94.7] |
| Gemini | existing | 90.4 | 90.5 | 90.4 [82.0 to 97.9] | 90.5 [79.5 to 98.1] |
| Model B | owner | 47.1 | 46.6 | 48.1 [35.3 to 60.8] | 46.1 [27.9 to 60.0] |
| Model B | existing | 59.6 | 58.9 | 61.5 [48.9 to 76.0] | 58.9 [43.8 to 73.8] |

Difference (against existing minus against owner), percentage points of macro-F1, with the 95 percent bootstrap interval of the difference (same resamples; report only):

| model | point difference (E, arithmetic) | interval |
|---|---|---|
| Gemini | +4.9 | -9.9 to +19.4 |
| Model B (median over seeds; interval from seed 0) | +12.3 | +1.4 to +28.7 |

## 3. Interpretation rule (pre-registered)

Gemini macro-F1 against the existing labels minus against the owner labels: +4.9 points; threshold 10.

GOLD RULE: NO DROP OF MORE THAN 10 POINTS. There is no clear sign of circularity in this comparison, with the caveat that n is small and the intervals are wide.

## Appendix (report only): disagreements between the owner and the existing labels, by class pair

12 of 54 rows differ. Pairs are (existing label, owner label).

| existing | owner | rows | gold_ids |
|---|---|---|---|
| concrete | not_ai | 1 | 6 |
| concrete | vague | 2 | 31, 37 |
| risk | concrete | 1 | 8 |
| vague | concrete | 5 | 11, 22, 24, 32, 44 |
| vague | not_ai | 1 | 5 |
| vague | risk | 2 | 39, 54 |

No sentence text appears in this file. The sheet stays untracked; its hash above is the record.

## Post-hoc: model E

Added after seeing the results for Gemini and model B; not pre-registered. Report only: it changes no number or text above and no decision. Model E is MiniLM embeddings plus logistic regression with the settings of docs/results/embeddings.md (no tuning, cached embeddings, no model download). Method as for model B: out-of-fold predictions of the grouped 5-fold CV by cik, median over seeds 0 to 9, on the same 52 three-class gold sentences; the interval comes from the seed 0 predictions only, with the same cik bootstrap (2000 resamples, seed 0).

| model | reference labels | accuracy | macro-F1 | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|---|---|---|
| Model E | owner | 57.7 | 56.7 | 57.7 [45.5 to 70.9] | 54.5 [36.5 to 70.4] |
| Model E | existing | 66.3 | 69.3 | 65.4 [54.2 to 77.8] | 68.5 [52.7 to 80.0] |

Difference in macro-F1 (against existing minus against owner), percentage points; interval from the same resamples (report only):

| model | point difference (E, arithmetic) | interval |
|---|---|---|
| Model E (median over seeds; interval from seed 0) | +12.6 | +0.7 to +29.0 |

Small n and few companies: indicative only; no per-class numbers are shown or interpreted. The 10-point rule of section 3 applies to Gemini only.
