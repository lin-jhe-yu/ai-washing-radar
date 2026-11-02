# Labeling Guideline: AI claims in SEC filings (v0.1 draft)

Project: AI-Washing Radar (ADSP 32030). Status: draft, to be revised after the first 50 labels.

## What you are labeling

Each row of `label_candidates.csv` is one sentence from a 10-K that mentions AI. You label **how specific the sentence is**, not whether it is true, good, or positive.

- You are NOT judging whether the company is honest.
- You are NOT judging sentiment (positive or negative tone).
- You cannot verify claims from the sentence alone. Label only what the text itself commits to.

## Labels

Fill the `label` column with exactly one of these values:

| value | meaning |
|---|---|
| `concrete` | The sentence makes a **checkable commitment** about the company's own AI activity. |
| `vague` | The sentence talks about AI in **general or aspirational terms** with nothing checkable. |
| `risk` | The sentence describes an **uncertainty, threat, regulation, or exposure** related to AI, rather than a claim about what the company does. |
| `not_ai` | The sentence matched a keyword but is **not really about AI** (for example "AI" as another abbreviation, or a boilerplate list where AI is incidental). |

Use `notes` for anything you were unsure about. Do not leave `label` blank.

## Decision order (apply top to bottom, stop at the first match)

1. Is the sentence actually about artificial intelligence or machine learning? If no, `not_ai`.
2. Does the sentence mainly describe a risk, uncertainty, legal or regulatory exposure, or possible harm? If yes, `risk`.
3. Does the sentence contain at least one **checkable specific** about the company's own AI use (list below)? If yes, `concrete`.
4. Otherwise, `vague`.

## Checkable specifics (any one is enough for `concrete`)

- A **named** product, feature, model, or system (for example "our AI support assistant").
- A **date or period** tied to an action ("launched in the second quarter").
- A **quantity**: dollars, headcount, percentages, number of customers or deployments.
- A **described deployment**: what the AI does, for whom, in which process ("uses machine learning to flag fraudulent transactions in our payments flow").
- A **named partner, acquisition, or contract** involving AI.

A specific that only describes the **industry or the world** (not the company) does not count.

## What makes a sentence `vague`

- Generic aspiration: "We intend to leverage AI to enhance our offerings."
- Buzzword framing with no mechanism: "AI is transforming the way we do business."
- Statements about the market: "AI is expected to drive growth in our industry."
- "We are exploring / investing in / focused on AI" with no object, amount, or date.

## Boundary cases (rules to keep labels consistent)

1. **Mixed sentence** (a concrete part and a vague part): label `concrete` if the checkable part is about the company's own AI. Otherwise `vague`.
2. **Future plan with a specific** ("we will launch X in 2027"): `concrete`. A plan is still checkable. Plans without a specific stay `vague`.
3. **Risk sentence containing a specific** ("our AI tool, launched in 2025, may produce errors"): `risk`. Step 2 comes before step 3.
4. **Use of AI by competitors or third parties**: not the company's own claim. `risk` if framed as a threat, otherwise `vague`.
5. **Generic compliance or legal text** ("laws governing AI are evolving"): `risk`.
6. **Defined term only** ("Artificial Intelligence ('AI')"): `vague` unless it carries a specific.
7. **Company sells AI as its core product** (an AI company describing its product): still apply the same test. A named product or measurable detail makes it `concrete`; marketing language without either is `vague`.
8. **Truncated or unreadable sentence** (broken by extraction): label by what is readable, and write `fragment` in `notes`.

When truly undecidable after applying the rules, pick the **less committal** label (`vague`) and write `unsure` in `notes`. Do not skip rows.

## Examples (invented for illustration, not from real filings)

| sentence | label | why |
|---|---|---|
| "AI is transforming the way we do business." | `vague` | Buzzword, nothing checkable. |
| "We launched an AI support assistant for enterprise customers in the second quarter of 2025." | `concrete` | Named feature, date, audience. |
| "New AI regulation may raise our compliance costs." | `risk` | Regulatory exposure. |
| "We plan to invest in machine learning capabilities." | `vague` | No object, amount, or date. |
| "We spent $12 million on machine learning infrastructure in fiscal 2025." | `concrete` | Quantity and period. |
| "Our AI features may produce inaccurate results that harm our reputation." | `risk` | Exposure framing. |
| "AI Inc. announced a distribution agreement." (AI is part of a company name) | `not_ai` | Not about artificial intelligence. |

## Process

1. Label in a spreadsheet or CSV editor, working through `label_candidates.csv` in order. The rows are already shuffled.
2. Label by **sentence content**. Ignore the `section` column when deciding (it is there only for context), so that labels do not just mirror section.
3. Label ids 1 to 50 **twice**: once now, once again at least two days later without looking at your first answers (self-agreement).
4. A second person labels ids 1 to 50 using only this guideline (cross-agreement).
5. Compute Cohen's kappa for self-agreement and cross-agreement, on the full label set and on the concrete-vs-vague split alone.
6. Revise this guideline from the disagreements, then label the remaining rows.

## Gate 1 (proposed criteria, to be confirmed by the project owner)

- If kappa on the concrete-vs-vague split is acceptable, proceed with the labels as defined.
- If agreement is low mainly because of `risk`, collapse to two labels: `concrete` and `vague`, with `risk` handled by section tag instead.
- If agreement is low even for concrete vs vague, tighten the "checkable specifics" list and re-label before building any classifier.
- Whatever happens, report the agreement numbers honestly in the final report.
