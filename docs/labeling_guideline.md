# Labeling Guideline: AI claims in SEC filings (v0.4 draft)

Project: AI-Washing Radar (ADSP 32030). Status: v0.4. Revised after calibration on candidate ids 1 to 20 and a blind-labeling check on ids 21 to 50 (see Changelog).

## What you are labeling

Each row of the candidates CSV is one sentence from a 10-K that mentions AI. You label **how specific the sentence is**, not whether it is true, good, or positive.

- You are NOT judging whether the company is honest.
- You are NOT judging sentiment (positive or negative tone).
- You cannot verify claims from the sentence alone. Label only what the text itself commits to.
- A vague sentence is not a false sentence. Companies have legal reasons to write generally, so `vague` says nothing about whether the company really does AI.

## Labels (four values)

| value | meaning |
|---|---|
| `concrete` | The sentence points to something **actual**: a named existing product or system, a date, a quantity, a described task in a process, or a named partner. |
| `vague` | Only general or aspirational talk about AI, with no actual product, system, number, date, or action behind it. |
| `risk` | A **risk, uncertainty, legal or regulatory exposure, or the regulatory environment** the company faces. |
| `not_ai` | A keyword false match: the sentence is not really about AI. |

Use `notes` for anything uncertain (write `unsure` plus one short reason). Never leave `label` blank.

## Decision order (apply top to bottom, stop at the first match)

1. Is the sentence actually about artificial intelligence or machine learning? If it is only a keyword false match, `not_ai`. This includes a sentence where AI appears only inside a company or product name and the sentence says nothing about AI itself.
2. Is the sentence mainly about a risk, a threat, an uncertainty, or the legal or regulatory environment? If yes, `risk`. This includes AI appearing as one item in a long list of risks.
3. Does it contain something actual about the company's own AI use (rules below)? If yes, `concrete`.
4. Otherwise, `vague`.

Ignore the `section` column when deciding. A strategy sentence found inside Risk Factors is labeled as a strategy sentence, and a risk sentence found inside Business is labeled `risk`.

## Rules for `concrete` (the sentence must be about the company's OWN AI)

Any one of these is enough.

1. **A named product, feature, model, or system that is AI or contains AI, presented as existing or in use** (launched, supported, used by customers, used internally). A name that only appears in a plan or wish list does not count.
   - If the sentence gives only the name plus an adjective such as "AI-driven", or says AI is part of the system without saying what the AI does, label it `concrete` and add `weak_specific` to `notes`. This lets a stricter score be computed later without relabeling.
2. **A date or period** tied to an action.
3. **A quantity**: dollars, headcount, percentages, number of customers or deployments.
4. **A specific task in a specific process.** The sentence must say both what the AI does and where, for example "machine learning models used in credit underwriting". "Analyze data to derive insights" is NOT specific enough, because it fits any company and names no process.
5. **A named partner, acquisition, or contract** involving AI.

A specific about the industry or the world, not the company, does not count.

## What stays `vague`

- Generic aspiration: "We intend to leverage AI to enhance our offerings."
- Buzzword framing with no mechanism: "AI is transforming the way we do business."
- Market or industry statements, including AI listed among other technologies driving change (for example "IoT, 5G and AI are driving digital transformation").
- "We currently use / are investing in / are focused on AI" with no product, object, amount, or date.
- A list of product categories or target customers presented as plans, without saying the product exists.
- Generic data-analysis purposes: "use machine learning to synthesize data sets and derive actionable insights".
- Descriptions of a person's role or background (for example an executive biography that mentions leading AI programs).
- A sentence about technology change in general that lists AI among many technologies and is not framed as a threat.
- Marketing tone ("virtuous cycle", "differentiated") never turns a sentence into `concrete` by itself, and never turns a concrete sentence into `vague`. Look at the checkable content only.

## What is `risk`

- Legal and regulatory exposure, including sentences that only describe a regulator's rule, bulletin, or law about AI.
- Security, privacy, confidentiality, accuracy, bias, reputation, or liability risks.
- Disclaimers such as "there is no assurance our AI will detect every issue".
- AI as one item inside a long list of threats (for example a list of cyberattack types). Do not use `not_ai` here.
- Competitors or third parties using AI when framed as a threat.
- A risk sentence stays `risk` even if it mentions a named product.

## Other boundary cases

1. **Mixed sentence**: label `concrete` if the actual part is about the company's own AI. Otherwise `vague`. If the main point is a risk, `risk` wins (step 2 before step 3).
2. **Future plan with a specific** ("we will launch X in 2027"): `concrete`. A plan without a specific stays `vague`.
3. **Defined term only** ("Artificial Intelligence ('AI')"): `vague`.
4. **An AI company describing its core product**: apply the same test. A named, existing product or a measurable detail makes it `concrete`. Marketing language without either is `vague`.
5. **Product name that you cannot recognize**: if the sentence presents it as an existing offering, count it as named. Do not search the web.
6. **Truncated or unreadable sentence** (the extraction cut it): label what is readable and write `fragment` in `notes`. If the missing part would change your label, also write `context would change it`.
7. **Undecidable after the rules**: pick the less committal label (`vague`) and write `unsure`. Do not skip rows.

## Calibration examples (paraphrased from real candidates; wording shortened)

| gist of the sentence | label | why |
|---|---|---|
| Expansion into adjacent markets with new AI products for knowledge workers (plan, categories only) | `vague` | A plan naming categories, not an existing product. |
| Machine-learning credit models enabling faster deployment and better underwriting | `concrete` | Specific task (credit underwriting) in a specific process. |
| An executive oversees transformation using AI and digital technology | `vague` | A person's role, nothing actual. |
| An internal tool suite used to train and validate AI models | `concrete` | Named, existing tool and what it does. |
| New AI laws may raise compliance costs | `risk` | Regulatory exposure. |
| AI use may expose confidential information to third parties | `risk` | Confidentiality risk. |
| No assurance that our analytics will predict every issue | `risk` | Disclaimer. |
| Expansion driven by customers adopting a named AI agent platform | `concrete` + `weak_specific` | Named existing product; AI's role not stated. |
| Our learning platform, described only as AI-driven | `concrete` + `weak_specific` | Named existing product plus an adjective. |
| A regulator adopted a bulletin on insurers' use of AI | `risk` | Regulatory environment. |
| IoT, 5G, autonomous vehicles and AI are driving digital transformation | `vague` | Market statement. |
| We currently use AI solutions, and AI may become important over time | `vague` | No product, number, date, or action. |
| X Edge AI differs from the competitors above in the following ways: | `not_ai` | AI appears only in a product name; the sentence says nothing about AI. |

## Process

1. Label `labels_<name>.csv` in order. Rows are already shuffled.
2. Ids 1 to 20 were used to calibrate the guideline. They are excluded from agreement statistics.
3. **Agreement set: ids 21 to 50** (30 sentences). The primary labeler labels them blind, then again at least two days later without looking at the first answers (self-agreement).
4. A second labeler labels ids 21 to 50 using only this guideline, without seeing the primary labels (cross-agreement).
5. Compute Cohen's kappa for self-agreement and cross-agreement on all four labels, and on the concrete-vs-vague split restricted to rows where neither labeler chose `risk` or `not_ai`.
6. Any label changed after seeing another labeler's answer gets `revised after review; blind=<old label>` in `notes`.
7. The blind comparison for ids 21 to 50 is saved in `docs/labels/blind_agreement_ids21-50.csv` and never edited.

## Gate 1 (proposed criteria, to be confirmed by the project owner)

- Acceptable agreement on concrete vs vague: proceed with the labels as defined.
- Low agreement mostly caused by `risk`: collapse to `concrete` and `vague` only, and handle risk by section tag instead.
- Low agreement even for concrete vs vague: tighten the rules for `concrete` and relabel before building any classifier.
- In every case, report the agreement numbers honestly in the final report.

## Changelog

- v0.1: first draft.
- v0.2: `risk` widened to include the regulatory environment and AI inside long risk lists; "named product" required to be existing; "specific task in a specific process" defined; marketing tone ignored.
- v0.3 (not adopted): proposed that a named product with no stated AI role be `vague`.
- v0.4: the project owner decided that a named existing AI product counts as `concrete`; products with no stated AI role carry `weak_specific` in notes. `vague` is defined as only general talk with nothing actual behind it. Added: AI only inside a product name is `not_ai`; AI listed among many technologies is `vague`; fragment notes.

## Note on what the labels can and cannot support

The labels measure claim specificity in the text. They do not measure whether a claim is true. The sample is hand-balanced across sections and skewed toward recent years, so label shares in this set must not be read as shares in the full corpus. Sentences were labeled as extracted, including some cut in the wrong place by the sentence splitter (see `docs/decisions.md`).

## v0.5 amendments (override v0.4 where they conflict)

Definition used by the project owner in all adjudications:
- concrete: an actual action, product, capability or result of the company's own AI, at any level of detail (no number or product name required).
- vague: only intent, aspiration, buzzwords, market statements, or a bare "we use AI" with no described use.

Rules settled by adjudication (see docs/labels/adjudications.csv):
1. A financial result (revenue, cost, expense) attributed to the company's AI use or AI-related demand is concrete (tag financial_link, proposed).
2. A described use or capability of the company's own product or platform that involves AI is concrete even without a name or number. If the description is generic ("automate insights", "platform integrates AI capabilities"), add the tag generic_capability.
3. A named acquisition, partner or launch is concrete even when AI appears only in the organization's name. not_ai is for sentences that are not about an action and say nothing about AI itself.
4. Competitors or new entrants using AI: risk.
5. Truncated sentences: label the readable text only.
6. Stay vague: bare "we use or incorporate AI", "we invest in AI" without an object, intents and plans, market statements, lists of technologies.

Known inconsistency (kept on purpose): similar generic-capability sentences received different labels in adjudication (for example ids 45 vs 147, 65 vs 56). These 17 rows carry generic_capability. Analyses will be run twice: strict (tagged rows count as vague) and loose (tagged rows count as concrete).

Label provenance in the notes column: source=human_adjudicated (an AI disagreement settled by the owner), two_ai_agree (Claude and a second AI agreed, no human check), claude_only (Claude only).
