# Student encoder comparison: extension run (Amendment 1)

Aggregates only, no sentence text. Values are percentages. M = measured, E = projection. Rule: docs/decisions.md "Student encoder comparison: Amendment 1 (before any gte-modernbert score is seen)": the speed rule is 4.0 hours; the choice among the three candidates uses only the macro-F1 on the 180 non-gold evaluation sentences against the existing labels (compared at one decimal, ties to the smaller model). The stored values of MiniLM and EmbeddingGemma are reused unchanged from docs/results/student_encoders.md. Student: logistic regression with the settings of docs/results/embeddings.md, text only, trained on batch 1 (1500 teacher-labeled sentences).

| candidate | parameters | projected encoding time for 145,414 (E) | macro-F1, 180 non-gold sentences (selection) | macro-F1, 234 sentences [95% interval] | macro-F1, owner gold 52 [95% interval] (REPORT ONLY, not used for the choice) |
|---|---|---|---|---|---|
| sentence-transformers/all-MiniLM-L6-v2 | 22713216 | 0.11 h | 79.6 | 78.8 [72.7 to 84.6] | 55.3 [40.2 to 68.8] |
| google/embeddinggemma-300m | 307581696 | 1.01 h | 84.6 | 87.9 [83.4 to 92.0] | 75.4 [60.9 to 86.2] |
| Alibaba-NLP/gte-modernbert-base | 149014272 | 3.04 h | 84.5 | 87.1 [81.9 to 91.6] | 77.7 [62.3 to 88.2] |

Alibaba-NLP/gte-modernbert-base: eligible; prompt: no prefix; encoding 1000 sentences took 75.3 s, projected 3.04 h for 145,414 sentences (E).

Selected: **google/embeddinggemma-300m**.

- (a) macro-F1 on the 234 at least 75.0: 87.9 -> met
- (b) macro-F1 on the gold sentences at least 65.0: 75.4 -> met
- ENCODER VERDICT for the selected encoder (point values): ACCEPTED

The gold set has now been looked at for three candidates. Its interval is about plus or minus 14 points, so differences of a few points cannot be told apart, and the gold score of the selected candidate is somewhat optimistic because the same 52 sentences were used to compare candidates. The choice was fixed by the 180-sentence score before any gold score of gte-modernbert was computed and is not revised.
