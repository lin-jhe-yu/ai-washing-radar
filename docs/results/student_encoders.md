# Student encoder comparison

Aggregates only, no sentence text. Values are percentages. M = measured, E = projection. Rule: docs/decisions.md 2026-11-22 "Student encoder comparison: pre-registration". Student: logistic regression with the settings of docs/results/embeddings.md, text only, trained on batch 1 (1500 teacher-labeled sentences). Selection set: 180 evaluation sentences that are not gold sentences, existing labels.

| candidate | status | prompt | parameters | encoding time, 1,000 sentences | projected for 145,414 (E) | macro-F1 on selection set |
|---|---|---|---|---|---|---|
| sentence-transformers/all-MiniLM-L6-v2 | eligible | no prefix | 22713216 | 2.7 s | 0.11 h | 79.6 |
| Alibaba-NLP/gte-modernbert-base | excluded (too slow) | no prefix | 149014272 | 83.4 s | 3.37 h | n/a |
| google/embeddinggemma-300m | eligible | Classification | 307581696 | 24.9 s | 1.01 h | 84.6 |
| Qwen/Qwen3-Embedding-0.6B | excluded (too slow) | no prefix | 595776512 | 426.9 s | 17.24 h | n/a |

Prompts used (from each model's own files, never guessed):

- sentence-transformers/all-MiniLM-L6-v2: no usable classification prompt in the model files: no prefix
- Alibaba-NLP/gte-modernbert-base: no usable classification prompt in the model files: no prefix
- google/embeddinggemma-300m: `Classification` = 'task: classification | query: '
- Qwen/Qwen3-Embedding-0.6B: no usable classification prompt in the model files: no prefix

Speed rule: a projection above 3.0 hours excludes a candidate from the selection.
Selected (highest point value, ties to the smaller model): **google/embeddinggemma-300m**.

## Gold step (selected candidate only, done once)

| evaluation | n | accuracy | macro-F1 [95% cik bootstrap interval] |
|---|---|---|---|
| 234 evaluation sentences, existing labels | 234 | 89.7 | 87.9 [83.4 to 92.0] |
| owner gold labels, three classes | 52 | 76.9 | 75.4 [60.9 to 86.2] |

Reference, MiniLM student with batch 1 (docs/results/student.md): 78.8 on the 234 and 55.3 on the gold sentences.

- (a) macro-F1 on the 234 at least 75.0: 87.9 -> met
- (b) macro-F1 on the gold sentences at least 65.0: 75.4 -> met
- ENCODER VERDICT (point values): ACCEPTED

Limits: n = 52 gold sentences, interval about plus or minus 14 points; one training run per candidate; the selection set is small and its labels are mostly from AI labelers; leaderboard scores were not used; encoding times are projections on this machine (E).
