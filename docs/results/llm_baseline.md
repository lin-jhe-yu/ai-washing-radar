# LLM baseline (Gemini) on the labels (single run per sentence, no tuning)

All numbers are measured (M). Values are percentages. One run per sentence, so there is no spread over seeds; the uncertainty is the cluster bootstrap over ciks (2,000 resamples, seed 0). Same 234 evaluation sentences as the other baselines.

## Fixed settings

- Models: primary gemini-3.5-flash-lite (used for the decision), secondary gemini-3.8-flash (reported only). Free tier. Date of this report: 2026-11-16.
- The primary model was replaced for availability: gemini-3.5-flash-lite became primary after gemini-3.8-flash was unavailable on 2026-11-16, and the owner decided this after the result of gemini-3.5-flash-lite was known (decisions.md, Amendment 4); gemini-3.8-flash is an extra report if it becomes available. The verdict is therefore post-hoc, not a clean pre-registered pass.
- Prompt: src/classify/prompts/llm_v1.txt, sha256 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711. Input: the sentence only (no section). Frozen. The examples and the instruction wording were developed on ids 1 to 20 only; the guideline text is the project's labeling standard and was refined by adjudicating labeled sentences (decisions.md, Clarification and Amendment 2).
- Request: temperature 0 (may be silently ignored by these models), thinking level gemini-3.5-flash-lite: minimal (thinking cannot be turned off and counts as output tokens), max output tokens 2048, JSON response restricted to the three labels.
- An invalid output is retried once; if still invalid it counts as wrong (never as a correct label).
- Models run for this report: gemini-3.5-flash-lite (the other model was not run).

## Decision rule (fixed before any call)

- IMPROVED if the primary model's macro-F1 on the 234 sentences is at least 70.8 (model B median 67.8 plus 3.0 points). Otherwise NOT IMPROVED.
- This is a decision rule, not a significance test.

## Three classes, n = 234

| metric | gemini-3.5-flash-lite | B TF-IDF + LR (median over seeds) |
|---|---|---|
| accuracy | 91.0 | 73.1 |
| macro_f1 | 88.9 | 67.8 |
| precision_concrete | 92.3 | 66.4 |
| recall_concrete | 80.0 | 60.8 |
| f1_concrete | 85.7 | 64.3 |
| precision_vague | 78.8 | 52.6 |
| recall_vague | 88.1 | 52.5 |
| f1_vague | 83.2 | 52.6 |
| precision_risk | 97.4 | 87.3 |
| recall_risk | 98.3 | 90.9 |
| f1_risk | 97.8 | 89.1 |

| model | accuracy [95% interval] | macro-F1 [95% interval] |
|---|---|---|
| gemini-3.5-flash-lite | 91.0 [87.1 to 94.4] | 88.9 [84.1 to 93.1] |

Invalid outputs (counted as wrong): gemini-3.5-flash-lite 0. In the bootstrap an invalid output is replaced by a wrong class.

## Hard question: Business and MD&A rows, concrete versus vague (report only), n = 102

Accuracy counts a risk prediction as an error; macro-F1 averages concrete and vague, as for model D. Floor (training majority, docs/results/baselines.md): accuracy 56.9.

| model | accuracy [95% interval] | macro-F1 (two classes) [95% interval] |
|---|---|---|
| gemini-3.5-flash-lite | 82.4 [74.3 to 89.4] | 83.0 [73.7 to 89.3] |

## Bias check by label provenance (report only)

Cells show accuracy / macro-F1 over the classes present in the group. Rows without a source tag (for example ids 21 to 50, labeled blind) are listed separately; their labeler is not recorded in the source field.

| provenance | rows | classes | gemini-3.5-flash-lite |
|---|---|---|---|
| human_adjudicated | 16 | concrete 11, vague 2, risk 3 | 56.2 / 53.2 |
| two_ai_agree | 56 | concrete 17, vague 19, risk 20 | 85.7 / 85.1 |
| claude_only | 133 | concrete 25, vague 30, risk 78 | 97.7 / 96.8 |
| no_source_tag | 29 | concrete 7, vague 8, risk 14 | 89.7 / 85.6 |

Small groups give unstable numbers; read them as a check for a gap, not as results.

## Sensitivity: excluding exposed ids (report only, not part of the decision rule)

Evaluation ids [44, 46, 147, 230] are paraphrased in the prompt's guideline text (decisions.md, Amendment 2) and are removed here; n = 230 sentences. The decision below still uses all 234.

| model | accuracy | macro-F1 |
|---|---|---|
| gemini-3.5-flash-lite | 90.9 | 88.6 |
| B TF-IDF + LR (median over seeds, trained on all training folds) | 73.5 | 68.3 |

## Tokens and equivalent cost

Prices in USD per 1M tokens (Google pricing page, read by the owner on 2026-11-16); thinking tokens are billed as output. The free tier cost 0; the paid-tier equivalent is shown.

| model | input tokens | output tokens | thinking tokens | equivalent cost through 2026-12-31 | from 2027-01-01 |
|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 539048 | 2415 | 0 | $0.1678 | $0.1678 |

## Decision

Primary model gemini-3.5-flash-lite: macro-F1 88.9 against the threshold 70.8.

LLM DECISION: IMPROVED
(post-hoc: the primary model was replaced after its result was known, decisions.md Amendment 4)

## What this says and does not say

About 190 of the 256 labels come from AI labelers (Claude and a second AI), so an LLM score measures agreement with AI labels, not with an independent truth. One run per sentence with a temperature setting that may be ignored, so the outputs may vary between runs. n = 234 sentences from 97 companies. Free-tier content may be used by Google to improve its products; the data are public SEC sentences and the guideline.
