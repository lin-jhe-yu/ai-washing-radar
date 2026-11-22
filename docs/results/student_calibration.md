# Student calibration and routing report

**Descriptive only.** These figures show how reliable the student's confidence (its maximum predicted probability) is on the existing evaluation data, so that the owner can later decide whether low-confidence sentences should be re-checked by Gemini. No routing rule is adopted by this report, no decision rule is attached to it, and the registered student is unchanged.

Read with care: the existing labels of the 234 sentences are mostly AI labels, so accuracy against them mostly measures agreement with AI labelers, and the routing simulation below is flattered because Gemini agrees with those labels (88.9 macro-F1 on the 234). The owner gold bins are tiny (n = 52), so their accuracies are report-only and cannot support any choice. Values are percentages unless stated; M = measured, E = arithmetic. No sentence text appears in this file.

Student: google/embeddinggemma-300m (read from docs/results/student_encoders_extension.json) with logistic regression (settings of docs/results/embeddings.md), text only, trained on the 1,500 batch 1 teacher labels. Evaluation sentences: the 234, and the 180 that are not gold sentences (the 54 rows of the frozen gold sheet are removed by id).

## (a) Accuracy by confidence bin: All 234 evaluation sentences, against the existing labels

| maximum probability | sentences | accuracy | mean confidence |
|---|---|---|---|
| below 0.5 | 13 | 23.1 | 43.3 |
| 0.5 to 0.6 | 29 | 75.9 | 55.4 |
| 0.6 to 0.7 | 30 | 86.7 | 64.9 |
| 0.7 to 0.8 | 33 | 93.9 | 75.8 |
| 0.8 to 0.9 | 45 | 97.8 | 84.8 |
| at least 0.9 | 84 | 100.0 | 96.5 |

(b) Expected calibration error over these bins (234 sentences): 12.8 points (sum over bins of n_bin / n times |accuracy - mean confidence|).

## (a) Accuracy by confidence bin: The 180 non-gold evaluation sentences, against the existing labels

| maximum probability | sentences | accuracy | mean confidence |
|---|---|---|---|
| below 0.5 | 11 | 18.2 | 43.3 |
| 0.5 to 0.6 | 21 | 76.2 | 55.2 |
| 0.6 to 0.7 | 17 | 82.4 | 65.0 |
| 0.7 to 0.8 | 25 | 92.0 | 75.8 |
| 0.8 to 0.9 | 29 | 96.6 | 85.2 |
| at least 0.9 | 77 | 100.0 | 96.8 |

(b) Expected calibration error over these bins (180 sentences): 11.0 points (sum over bins of n_bin / n times |accuracy - mean confidence|).

## (c) Owner gold, three classes (n = 52), REPORT ONLY, small n

| maximum probability | sentences | accuracy against the owner labels |
|---|---|---|
| below 0.7 | 22 | 63.6 |
| at least 0.7 | 30 | 86.7 |

With so few sentences per bin a difference of a few sentences moves the accuracy by many points; this table is not used anywhere else in this report.

## (d) Routing simulation (Gemini label for sentences below the threshold)

Gemini 3.5 Flash Lite labels come from the cache only (no API call). Against the existing labels. Gold labels are not used here. An invalid Gemini output keeps the student label and is counted.

### 180 non-gold sentences

Reference: student only macro-F1 84.6; Gemini on all of them 86.0 (0 invalid Gemini outputs).

| threshold | routed (share) | labels replaced | invalid Gemini kept as student | macro-F1 after routing |
|---|---|---|---|---|
| 0.5 | 11 (6.1%) | 11 | 0 | 89.5 |
| 0.6 | 32 (17.8%) | 32 | 0 | 88.9 |
| 0.7 | 49 (27.2%) | 49 | 0 | 88.6 |

### 234 sentences

Reference: student only macro-F1 87.9; Gemini on all of them 88.9 (0 invalid Gemini outputs).

| threshold | routed (share) | labels replaced | invalid Gemini kept as student | macro-F1 after routing |
|---|---|---|---|---|
| 0.5 | 13 (5.6%) | 13 | 0 | 91.5 |
| 0.6 | 42 (17.9%) | 42 | 0 | 91.1 |
| 0.7 | 72 (30.8%) | 72 | 0 | 90.2 |

## (e) Cost of routing at the floor scale (E, arithmetic only)

Share routed times the number of sentences times 0.000714 USD per sentence (measured 2026-11-21, list price). The shares come from the evaluation sentences (assumption A: they resemble the floor, which is doubtful because the evaluation set was sampled for labeling, not at random from the floor). The Business and MD&A column uses the share among the Business and MD&A evaluation sentences (n = 114).

| threshold | share routed (234) | estimated cost, 145,414 sentences (USD) | share routed (Business and MD&A) | estimated cost, 64,451 Business and MD&A sentences (USD) |
|---|---|---|---|---|
| 0.5 | 5.6% | 5.77 | 5.3% | 2.42 |
| 0.6 | 17.9% | 18.64 | 25.4% | 11.71 |
| 0.7 | 30.8% | 31.95 | 43.9% | 20.18 |

No threshold is recommended here. The real share can be measured later on the full sentence labels (data/student/sentence_labels.parquet).
