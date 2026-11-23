# Facts (verified numbers and open assumptions)

Status codes: M = measured by our own scripts, E = estimated (arithmetic or a small sample), A = assumed.
If docs/decisions.md and this file disagree, this file is current. Last updated: 2026-11-22.

## Corpus (SEC EDGAR)
| Fact | Value | Status | Source |
|---|---|---|---|
| Distinct 10-K filings, filing years 2020 to 2026 | 47,336 (by year 6,508; 6,933; 7,538; 7,118; 6,631; 6,431; 6,177 partial) | M | bulk submissions file dated 2026-11-07 |
| Distinct 8-K filings | 471,169 (by year 70,501; 72,872; 68,222; 70,584; 67,098; 66,110; 55,782 partial) | M | same |
| Index rows beyond distinct filings (joint filings) | 12,342 rows; 3.6% of 10-K rows, 2.2% of 8-K rows | M | full-index versus bulk file |
| Corpus floor (2022 to 2026) | 361,691 filings: 33,895 10-K and 327,796 8-K | M | manifest |
| Corpus target (2020 to 2026) | 518,505 filings | M | manifest |
| Asset-backed issuers (SIC 6189) among 10-Ks | 5,444 (11.5%); 10.9% in 2020 rising to 14.1% in 2026 | M | entities table |
| Blank-check companies among 10-Ks | 1,697 (3.6%); peak 7.2% in 2022 | M | entities table |
| Operating-company 10-Ks, 2020 to 2026 | about 41,900 (blank checks included) | E | 47,336 minus 5,444 |
| 8-K filings that list Item 2.02 (earnings release) | 121,879 (25.9%); 86,168 in 2022 to 2026 | M | bulk file |
| 8-K Item 4.02 (non-reliance), by year 2020 to 2026 | 96; 840; 288; 240; 237; 132; 93 (total 1,926) | M | bulk file |
| 2021 spike of Item 4.02 | probably SPAC warrant restatements | A | not checked against SIC 6770 |
| NT 10-K and 10-K/A, 2022 to 2026 | 4,209 and 3,905 | M | bulk file |
| 10-K filing year minus fiscal year | 0 for 16.3%, 1 for 82.9%, 2 or more for 0.8% | M | reportDate |
| Inline XBRL share of 10-Ks, 2020 to 2026 | 39%, 54%, 86%, 88%, 87%, 86%, 85% | M | bulk file |
| Main document size | mean 2.9 MB for 10-K, 40 KB for 8-K | M | 5,000-filing benchmark and shards |
| Raw main documents | about 112 GB for the floor, about 158 GB for the target | E | counts times mean size |
| Whole filing packages (with exhibits, images, XBRL) | about 1,063 GB for 2022 to 2026; 10-K mean 15.4 MB, 8-K mean 1.5 MB (median 0.28 MB) | M | size field of the bulk file |
| primaryDocument equals the main document found through the index page | 4,998 of 4,998 sampled filings | M | benchmark log |
| Main documents that are .txt instead of HTML | 220 of 518,505 | M | manifest |
| Bulk submissions file | 1,573,588,144 bytes, 997,524 members, parsed in 59 s | M | |

## Downloads
| Fact | Value | Status | Source |
|---|---|---|---|
| SEC limit and our rate | limit 10 requests per second; we use 5; achieved 4.99 | M | benchmark and runs |
| Throttling | no HTTP 429 or 403 in the 5,000-filing benchmark, in phase 1 or in the 8-K test | M | logs |
| Phase 1 (10-K 2022 to 2026) | 33,895 filings, 0 failures; main run 33,511 files, 95.84 GB, 6,723 s | M | phase1.log |
| 8-K shards | 1,000 filings = 39.8 MB raw, 8.0 MB written (about 5x compression) | M | first shard |
| 8-K phases 2 and 3 | 329 shards, about 2.6 GB, about 18.2 h at 5 requests per second | E, superseded by the measured rows below | one shard plus arithmetic |
| 8-K phases 2 and 3 downloaded | 327,796 filings ok, 0 failed; 329 shards (87 in phase2, 242 in phase3); 65,978 s (about 18.3 h, E by arithmetic); finished about 2026-11-11 10:46 on the VM clock (E, arithmetic: start 2026-11-10 about 16:27 plus 65,978 s); 4.97 requests per second; HTTP 200: 327,796 and 503: 115 (retried, none failed) | M | DONE line of phase23.log; shard count checked separately in the bucket |
| Size of raw8k/v1-s1000/ | 2,649,969,372 bytes; raw content reported by the script 13.25 GB, so Parquet compression about 5x (E, arithmetic); about 8.05 MB per shard (E, arithmetic) | M (size), E (ratios) | bucket listing, script report |
| Corpus floor in Cloud Storage | 33,895 10-K + 327,796 8-K = 361,691 filings, complete. Parsed at scale (2026-11-17): the 10-K part only (33,895 filings); the 8-K part (327,796 filings) was parsed by the Spark pass of 2026-11-18 too; Gate 3 passed on 2026-11-18 (owner decision, limits in decisions.md 2026-11-18) | M | phase1.log, phase23.log, decisions.md 2026-11-17 |
| VM session for the 10-K floor parse | aiwr-dl changed to n2-standard-8 at 21:08:41 UTC, started 21:11:58, stopped 21:59:04 on 2026-11-17: 47 min 6 s = 0.785 h (E, arithmetic); the machine type stays n2-standard-8; code version commit 5acb244; 8 processes per year | M, E | decisions.md 2026-11-17 |
| 10-K floor parse, filing years 2022 to 2026, single machine (n2-standard-8, 8 procs, one call per year) | files 7,538 / 7,118 / 6,631 / 6,431 / 6,177 (2022 to 2026), errors 0 each; sentences 8,120 / 9,945 / 23,413 / 39,818 / 64,118; elapsed_s 351.3 / 337.8 / 304.0 / 311.0 / 299.3 | M | out/parse10k/<year>/result.txt in the bucket |
| 10-K floor parse, totals | files 33,895 (M, equals the bucket counts); sentences 145,414 (Business 52,213, MD&A 12,238, Risk Factors 80,963); total_chars 12,072,969,307; elapsed_s sum 1,603.4 (about 26.7 min); about 21.1 files per second | E (arithmetic from the M rows) | decisions.md 2026-11-17 |
| Reproduction of 2025 on the VM | identical to the earlier single-machine run except elapsed_s: 311.0 s versus 296.9 s (about 5 percent slower, E); total_chars 2,330,371,992 (the cluster gave 2,330,372,477) | M, E | |
| Sentences per filing, 2022 to 2026 | 1.08, 1.40, 3.53, 6.19, 10.38; Risk Factors share 17, 25, 52, 60, 64 percent; 2026 is a partial year. Observation only; causes unknown (assumptions: real growth, keyword-rule effects); needs a manual sample of 2022 sentences | E, A | decisions.md 2026-11-17 |
| Outputs of the 10-K floor parse | bucket out/parse10k/<year>/ (result.txt, stats.parquet with per-file rows, sentences.parquet), 15 files, 16.5 MiB, plus run10k.log and results10k.txt | M | |
| Cost of the VM session | about 0.31 USD plus the 20 GB disk (0.785 h x about 0.39 USD per hour, list price not re-checked); Billing does not split Compute Engine by VM, so this stays an estimate | E | |
| Storage cost of the bucket | about 100 GB at $0.020 per GB-month, about $2 per month | E | list price |

## Parsing and data quality
| Fact | Value | Status | Source |
|---|---|---|---|
| Parse time | about 0.075 s per 10-K on the laptop (old estimate, 57 x 0.075 = 4.3 s; superseded by the measured 6.6 s for 57 filings with 1 process, M; re-run 2026-11-16: 6.9 s, M, n=1) | E | 57 filings in 4.3 s (estimate) |
| Reference numbers, 57 10-Ks of 2025, fixed parser | files 57, errors 0, sentences 391 (Business 109, Risk Factors 264, MD&A 18), total_chars 21,386,857 | M | local run; the cluster must match |
| Same filings, old parser | 380 sentences (109, 253, 18) | M | |
| total_chars on the cluster versus the laptop with the old image (v1) | 23,027,532 versus 21,386,857 (+7.7%); cause confirmed: ix:header was not dropped in the container; fixed by a regular expression, image v2 | M | decisions.md 2026-11-10 |
| Extraction success, dev operating companies (349) | Item 1 97.4%, Item 1A 90.3%, Item 7 97.4% (old parser 88.3, 83.1, 87.4) | M | compare_parsers.py |
| Extraction success with asset-backed filings included (399) | 85.2%, 78.9%, 85.2% | M | |
| Remaining Item 1A gaps | mostly smaller reporting companies that omit risk factors (about 5%) | E | |
| Dev sample | 399 10-Ks, 70 8-Ks, 1,587 AI sentences; one 10-K (C3.ai FY2026) holds 494 (31%) | M | |
| Share of dev operating-company 10-Ks with AI language, 2020 to 2026 | 15%, 4%, 19%, 18%, 31%, 62%, 76% (about 50 filings per year, 95% intervals about plus or minus 13 points) | M, small sample | eda_figures.py |
| Earlier pilot | 4% (2019) to 51% (2025), Items 1A and 7 only, a lower bound | M | pilot |
| 8-K shard phase2 shard-00000 (7,967,793 bytes), local wrapper src/parse/shard_parse.py | 1,000 rows, all http_status 200; filings 1,000, skipped 0, errors 0; ai_sentences 2 (one filing, Item 2.02); total_chars 4,702,704 (mean 4,703, median 3,684, max 58,249); elapsed 1.8 s (n=1). Extrapolation to 329 shards about 10 to 14 minutes in one process (E). Observation (E, one shard of 2022): 8-K main documents hold very little AI text; extracted text is much smaller than the raw document (mean 4,703 characters against about 40 KB raw); exhibits not downloaded (assumption A) | M (shard numbers), E (extrapolation, observation) | local run 2026-11-16; decisions.md 2026-11-16 |
| 8-K shard phase3 shard-00049 (8,684,033 bytes), local wrapper src/parse/shard_parse.py | filing_date 2022-12-27 to 2023-01-05 (year 2022: 529, 2023: 471); 1,000 rows, all http_status 200; filings 1,000, skipped 0, errors 0; ai_sentences 4 from 4 filings (items 5.02 three times, 9.01 three times, 8.01 twice, 5.03, 5.07, 1.02 once each; three biographies, one licensing agreement, one law-degree false positive); total_chars 6,629,063 (mean 6,629, median 4,776, max 253,717); elapsed 2.1 s (n=1). Side by side with shard 00000: 2 versus 4 AI sentences per 1,000 filings, mean total_chars 4,703 versus 6,629. Estimate (E): about 650 to 1,300 AI sentences in the 8-K floor if every shard looked like these two (Poisson interval about 360 to 2,100); single process for 329 shards about 11 to 15 minutes (E) | M (shard numbers), E (estimates) | local run 2026-11-16; decisions.md 2026-11-16 |

## Labels
| Fact | Value | Status | Source |
|---|---|---|---|
| Labeled sentences | 256: risk 125, vague 63, concrete 66, not_ai 2 (Business 93, MD&A 33, Risk Factors 130); a hand-balanced sample, not corpus shares | M | docs/labels |
| Concrete versus vague pool | Business plus MD&A: 111 sentences (64 concrete, 47 vague) | M | |
| Provenance of ids 51 to 256 | human adjudicated 16, two AIs agree 57, Claude only 133 | M | |
| Blind agreement on ids 21 to 50 | Claude versus owner 23 of 29 (kappa about 0.67); second AI versus owner 22 of 29 (kappa about 0.63) | M, n small, AI labelers | decisions.md |
| Tags | generic_capability 17 rows (strict versus loose sensitivity analysis), financial_link 6 rows (proposal) | M | |
| Evaluation set (ids 1 to 20 and not_ai excluded) | n = 234 sentences, 97 companies (cik), 99 filings; concrete 60, vague 59, risk 115; Risk Factors 120, Business 85, MD&A 29; generic_capability 17 rows inside; excluded not_ai ids 36 and 180 | M | docs/results/floors.md |
| Floor: majority class (grouped CV, 5 folds, 10 seeds) | accuracy 49.1% (range over seeds 49.1 to 49.1; bootstrap 95% interval 42.2 to 57.1); macro-F1 22.0% (22.0 to 22.0; interval 19.8 to 24.2); predicts risk only | M | docs/results/floors.md |
| Floor: section rule (grouped CV, 5 folds, 10 seeds) | accuracy 68.8% (68.8 to 68.8; interval 62.6 to 75.0); macro-F1 51.4% (51.4 to 51.4; interval 47.5 to 55.0); never predicts vague (F1 vague 0); concrete precision 50.9%, recall 96.7% | M | docs/results/floors.md |
| Spread over seeds of the two floors | zero: the training majority never changes between folds, so predictions are identical in all 10 seeds; the uncertainty is in the cluster bootstrap (2,000 resamples over ciks, seed 0) | M | docs/results/floors.md |
| Section rule, no split (not held-out) | 68.4% on all 256 rows (matches the earlier arithmetic estimate of about 68.4%); 68.8% on the 234 evaluation rows | M, in-sample | docs/results/floors.md |
| Rule A (unfitted, fixed pattern list; grouped CV, 10 seeds) | accuracy 66.2% (interval 59.4 to 72.7); macro-F1 62.1% (54.4 to 68.9); range over seeds zero; concrete F1 48.6, vague F1 55.7, risk F1 82.0 | M | docs/results/baselines.md |
| Model B: TF-IDF (1 to 2-grams, min_df=2) + logistic regression, text only | median accuracy 73.1% [70.1 to 75.6 over seeds] (seed 0 interval 68.9 to 81.7); macro-F1 67.8% [64.5 to 70.3] (interval 62.1 to 77.1); F1 concrete 64.3, vague 52.6, risk 89.1; untuned | M | docs/results/baselines.md |
| Model C: model B plus section one-hot | median accuracy 70.5% [69.7 to 73.1] (interval 66.4 to 77.2); macro-F1 62.9% [60.6 to 65.9] (interval 56.9 to 70.4); F1 concrete 64.8, vague 36.9, risk 87.7; untuned | M | docs/results/baselines.md |
| Paired macro-F1 difference per seed, model minus section rule | B: median +16.4 points (range +13.1 to +18.9); C: median +11.4 points (+9.2 to +14.4); n = 234, 97 companies, intervals of the models are wide | M | docs/results/baselines.md |
| Hard question: Business and MD&A, concrete vs vague (model D, own splits) | n = 102 sentences, 51 companies (concrete 58, vague 44); D median accuracy 52.9% [46.1 to 56.9], macro-F1 52.2% [44.5 to 55.5]; section-agnostic floor (training majority) accuracy 56.9%, macro-F1 36.2%; accuracy intervals overlap, macro-F1 intervals do not; too few rows to conclude | M | docs/results/baselines.md |
| Model E: MiniLM (all-MiniLM-L6-v2, frozen, normalized) + logistic regression (settings of B), text only | median macro-F1 70.3 [69.1 to 73.4], accuracy 74.4 [73.5 to 76.9] (seed-0 intervals: macro-F1 64.0 to 76.1, accuracy 68.6 to 80.3); paired macro-F1 difference E minus B median +2.0 [+0.4 to +5.8], positive in 10 of 10 seeds; E minus section rule median +18.9; rule (median at least +3.0 and at least 8 seeds) gives NOT IMPROVED; untuned | M | docs/results/embeddings.md |
| Hard question, model E (report only, own splits) | n = 102 sentences, 51 companies; E median accuracy 65.7 [62.7 to 68.6], macro-F1 65.3 [62.5 to 68.3] against the floor 56.9 and 36.2; not a pre-registered comparison with D (52.9, 52.2); intervals are wide | M | docs/results/embeddings.md |
| LLM gemini-3.5-flash-lite, 234 sentences (one run per sentence, free tier, prompt sha256 0becbdaa05dc..., schema on) | accuracy 91.0 [87.1 to 94.4], macro-F1 88.9 [84.1 to 93.1] (seed-free, cluster bootstrap); model B median 73.1 and 67.8; 0 invalid outputs; tokens: input 539,048, output 2,415, thinking 0; paid-tier equivalent $0.1678 (E) | M | docs/results/llm_baseline.md; gemini-3.5-flash-lite is the primary model since Amendment 4 (post-hoc); note: agreement with AI labels, not independent truth |
| Hard question, gemini-3.5-flash-lite (report only) | n = 102; accuracy 82.4 [74.3 to 89.4], macro-F1 83.0 [73.7 to 89.3] against the floor 56.9 and the E and D results above | M | docs/results/llm_baseline.md; gemini-3.5-flash-lite is the primary model since Amendment 4 (post-hoc); note: agreement with AI labels, not independent truth |
| gemini-3.5-flash-lite by label provenance (accuracy / macro-F1; small groups, unstable) | claude_only (133 rows) 97.7 / 96.8; two_ai_agree (56) 85.7 / 85.1; no_source_tag (29, ids 21 to 50) 89.7 / 85.6; human_adjudicated (16) 56.2 / 53.2 | M | docs/results/llm_baseline.md; gemini-3.5-flash-lite is the primary model since Amendment 4 (post-hoc); note: agreement with AI labels, not independent truth |
| gemini-3.5-flash-lite excluding ids 44, 46, 147, 230 (paraphrased in the prompt guideline) | n = 230; accuracy 90.9, macro-F1 88.6 (model B on the same rows: 73.5 and 68.3, medians over seeds); the removal did not change the score | M | docs/results/llm_baseline.md; gemini-3.5-flash-lite is the primary model since Amendment 4 (post-hoc); note: agreement with AI labels, not independent truth |
| Student on teacher labels, MiniLM, batch 1 (1,500 Gemini 3.5 Flash Lite labels; logistic regression of model E, text only) | macro-F1 78.8 [72.7 to 84.6] on the 234; owner gold (52) 55.3 [40.2 to 68.8]; verdict NOT ACCEPTED (rule (b) at least 65.0 not met); batch 2 not drawn (owner stops early) | M | docs/results/student.md, decisions.md 2026-11-22 |
| Student encoder comparison, macro-F1 on 180 non-gold sentences / 234 / owner gold 52 (gold report only) | MiniLM 79.6 / 78.8 / 55.3; EmbeddingGemma 300M (prompt "Classification") 84.6 / 87.9 [83.4 to 92.0] / 75.4 [60.9 to 86.2]; gte-modernbert-base (no prefix) 84.5 / 87.1 [81.9 to 91.6] / 77.7 [62.3 to 88.2]; Qwen3-Embedding-0.6B excluded by the speed rule, never scored | M | docs/results/student_encoders.md and student_encoders_extension.md |
| Projected time to encode 145,414 sentences (linear from 1,000 sentences, laptop) | MiniLM 0.11 h, EmbeddingGemma 1.01 h, gte-modernbert 3.04 h, Qwen3-Embedding-0.6B 17.24 h | E | same |
| Selected student encoder | google/embeddinggemma-300m (84.6 against 84.5 on the 180 sentences; tied within noise with gte-modernbert); rules (a) at least 75.0 on the 234 and (b) at least 65.0 on gold both met, ENCODER VERDICT: ACCEPTED (point values); lower end of the gold interval 60.9; license: Gemma terms of use | M | decisions.md 2026-11-22 |
| Full student apply (10-K floor, 2022 to 2026) | 145,414 sentences; encoder google/embeddinggemma-300m; 3,203 s (about 0.89 h, E arithmetic; owner-reported time); 1,500 of the sentences are training sentences (in-sample) | M, E | data/student/sentence_labels.parquet, decisions.md 2026-11-22 |
| Student labels before routing | risk 72,852, vague 38,770, concrete 33,792; maximum probability below 0.5: 5.2% (7,546), below 0.6: 16.7%, below 0.7: 29.1% | M | same |
| Routing to the Gemini teacher (threshold strictly below 0.5, registered before the full result) | 7,546 sentences routed (Business 3,531, MD&A 873, Risk Factors 3,142); 5,299 unique texts; 92 reused; 5,207 teacher calls; 0 invalid; 3,746 routed sentences changed label (49.6%, E arithmetic); teacher labels are AI labels, not owner-verified | M, E | docs/results/student_routing.md |
| Final labels after routing | risk 73,132, vague 39,052, concrete 33,230 | M | data/student/sentence_labels_routed.parquet |
| Cost of the routing run | Billing cap 15.00 USD (owner-reported); --max-usd for the routing run 10.00 USD (registered); estimate 3.72 USD (E); Billing cumulative 4.81 USD after the run (M, owner-reported); the cost of this run alone is not yet known (breakdown due the next day) | E, M | decisions.md 2026-11-22 |
| Share of concrete among concrete plus vague, Business and MD&A, by filing year 2022 / 2023 / 2024 / 2025 / 2026 | before routing 57.2 / 57.5 / 54.8 / 52.2 / 49.1 percent; after routing 57.0 / 56.7 / 54.0 / 51.4 / 48.4; routing moves it by 0.2 to 0.8 points; cause not established (new companies, wording change or student drift); Risk Factors is not part of this share, so the section mix does not explain it | M (shares), A (cause) | docs/results/student_routing.md |
| Gemini API Billing, all models, 28 days (2026-10-27 to 2026-11-23), project-wide, all API keys | Cost 4.82 USD, Savings 4.82 USD, Total cost 0.00 USD | M | owner screenshots of the Gemini API Billing page, 2026-11-23 |
| Gemini API Billing, Gemini 3.5 Flash Lite, 7 days (2026-11-17 to 2026-11-23) | Cost 4.80 USD, Savings 4.80 USD, Total cost 0.00 USD | M | same |
| Gemini API monthly spend cap | 4.82 of 15.00 USD used; the cap is a Billing setting, --max-usd 10.0 was the program limit of the routing run | M | same |
| Limits of the Gemini Billing figures | project-wide, not the routing run alone; the page offers no range shorter than 7 days, so the routing run cannot be split out; the origin of "Savings" is unknown and not assumed; about 10 minutes of latency for the cap and hours for cost data; the 4.81 USD of the routing-run row above is an earlier owner-reported reading, the 4.82 USD is the 28-day window of 2026-11-23 | M, A | same |
| Consistency check of the Flash Lite cost | routing estimate 3.72 + batch 1 estimate 1.07 (1,500 x 0.000714) = 4.79 USD against 4.80 USD measured; not proof, other Flash Lite calls are inside the 4.80 | E | arithmetic |

## Compute and GCP
| Fact | Value | Status | Source |
|---|---|---|---|
| Free trial credit (superseded 2026-11-16 by the rows below) | about $262 of $300 left on 2026-11-08; ends 2027-01-01; no upgrade | M | billing page |
| Free-trial credits, 2026-11-16 | $253.58 remaining of $300.00 (M); credits used to date $46.42 (E, arithmetic) | M, E | Billing Reports page, read by the owner on 2026-11-16 about 10:20 CT |
| Usage cost 2026-11-01 to 11-16 before credits | Compute Engine $3.90, Cloud Storage $0.43, Networking $0.13, Kubernetes Engine $0.09, Cloud Monitoring $0.00, Pub/Sub $0.00, Cloud Composer $15.14; total $19.68 (the lines add to $19.69 by rounding). Charged to the owner: $0.00, because the credits paid all of it (usage cost equals the credits applied) | M | Billing Reports page |
| Compute Engine cost is not split by VM | $3.90 is the total of all VMs in the shared GCP project; Billing does not split it by VM. The earlier estimates for the benchmark VM (about $1.8) and the download VM stay E | M | Billing Reports page |
| Cloud Composer environment "adsp-airflow" (times in UTC) | first run created about 2026-11-07 20:45 to 21:06, deletion started 2026-11-08 20:05 and finished 20:12 (about 23 h, E); second run created about 2026-11-15 22:18 to 22:38, deletion started 2026-11-16 00:32 and finished 00:40 (about 1.9 h, E); a list of Composer environments in us-central1 returned 0 items | M (audit log read by the owner), E (durations) | audit log |
| Composer cost split | about $14.0 on 2026-11-07 to 08 and about $1.1 on 2026-11-15, read by eye from the daily chart (E). Ownership is owner-stated, not verified: the first run was for this project and the second for another assignment | E | Billing Reports chart |
| Usage cost 2026-11-01 to 11-19 (whole shared project) | total $7.80, Compute Engine $7.15, Kubernetes Engine $0.64 (the printed lines of the screenshot; other lines not recorded). The total is lower than the $19.68 of 2026-11-16 probably because the view has a different date range or filter (A, not checked, for example the Composer line of $15.14 may be absent); do not compare the two totals | M (printed numbers) | Billing Reports page, screenshot read by the owner on 2026-11-19 at 8:39 local time |
| Free-trial credits, 2026-11-19 | $249.82 remaining of $300.00 (M). Against $253.58 on 2026-11-16, about $3.76 used in three days (E, arithmetic). Supersedes the 2026-11-16 row | M, E | Billing Reports page, 2026-11-19 |
| Daily cost read from the bars | about $1.3 on 2026-11-17 and about $2.5 on 2026-11-18 (approximate, read by eye, not printed numbers; billing days use Pacific time, so they do not match UTC run dates exactly) | A | Billing Reports chart, 2026-11-19 |
| Kubernetes Engine cost per cluster hour | $0.64 over about 5.3 cluster hours (cluster half about 1.8 h plus full pass about 3.5 h, E) is about $0.12 per hour (E); it includes the management fee and nothing else is split out | E | arithmetic from the two rows above |
| Billing limit | Billing does not split Compute Engine by VM or by run, so per-run costs (VM session, cluster half, full pass) stay E or A. Exact per-day figures would need the Cost table grouped by day or the CSV export (open, optional) | M | Billing Reports page |
| Cost of this project, 2026-11-01 to 11-16 | about $18.6 (E): $19.68 minus about $1.1. Credits used to date minus the second Composer run: about $45.3 (E). The GCP project is shared with other coursework, so these figures are upper-bound estimates | E | arithmetic |
| Composer and the pipeline | the Composer environment was not used by the pipeline (dags/ is empty; Airflow is a lowest-priority item) | M | repository |
| Quotas | global CPUS_ALL_REGIONS 12 (the binding one, usage 0 on 2026-11-17); regional CPUS 32 and N2_CPUS 32 (usage 0); IN_USE_ADDRESSES 4; earlier read: E2 8, instances 8, SSD 250 GB, disks 2,048 GB, no GPU | M | gcloud; may change, re-check |
| List prices | n2-standard-4 about $0.194 per hour; e2-standard-2 about $0.07 per hour; standard storage $0.020 per GB-month | E | price pages |
| GKE management fee | $0.10 per hour, offset by a monthly free tier for one zonal cluster | E, not verified on the trial | |
| Spark on GKE | SparkPi 61.6 s end to end; parse of 57 filings with the old parser: spark-submit 80.4 s, job 30.6 s (2 executors with 2 cores) | M | decisions.md |
| Image spark-parse:v2 | built in 63 s on 2026-11-10; run on the cluster on 2026-11-17: 57 files an exact match (391 sentences, total_chars 21,386,857); 6,431 files identical to the single machine except total_chars +485 (explained 2026-11-17 by the lxml and libxml2 versions; v3 pins lxml) | M | decisions.md 2026-11-17 |
| Image spark-parse:v3 | built with Cloud Build on 2026-11-18 UTC in 1 min 5 s; digest sha256:7079c23b317bfa6adf5a4245a3a8f45ab48e2b76162731b3a2a4c3e26829fcd3; base apache/spark:3.5.9 (Ubuntu jammy, python3 3.10.6); lxml 6.1.3 from the cp310 manylinux wheel (libxml2 2.14.6 at run time); pins lxml, logs ENV lines, contains the 8-K shard job | M | decisions.md 2026-11-18 |
| Verification of image v3 (docker run in Cloud Shell, no cluster) | on the 17 accessions that differed between the VM and the cluster half, html_to_text length equals the single-machine total_chars in all 17 (ENV: lxml 6.1.3 libxml2 2.14.6); the Spark jobs, their ENV lines and the 8-K shard job are not yet run (A) | M | decisions.md 2026-11-18 |
| Cluster run 1, 6,431 10-Ks of 2025, 4 slots (2 executors x 2 cores, 3g, 2 n2-standard-4 nodes) | elapsed_s 654.5, submit wall 713 s (start-up about 58 s, E); files=6431 errors=0 sentences=39818 by_section={'MD&A': 3039, 'Risk Factors': 23876, 'Business': 12903} total_chars=2330372477 | M, n=1 | single machine 449.3 s (cluster about 1.46x as long, E) |
| Cluster run 2, same input, 8 slots (8 executors x 1 core, 1500m, 3 nodes) | elapsed_s 608.9, submit wall 650 s (start-up about 41 s, E); RESULT identical to run 1 | M, n=1 | single machine 296.9 s (cluster about 2.05x as long); 8 versus 4 slots only about 7.5 percent faster (E) |
| Cluster run on 57 filings (prefix 2025/, 4 slots) | elapsed_s 30.8, wall 50 s; identical to the laptop reference | M, n=1 | |
| total_chars, cluster versus single machine on the 6,431 filings | 2,330,372,477 versus 2,330,371,992: +485 (about 0.00002 percent, E); localized to 17 of 6,431 files (deltas -24 to +210) and explained by the lxml and libxml2 versions and gone with image v3 (2025 per-file IDENTICAL, 2026-11-18) (apt lxml 4.8.0 with libxml2 2.9.12 reproduces the cluster value, pip lxml 6.1.3 with libxml2 2.14.6 the single-machine value, on 8 of the 17 files; the other 9 untested, A); the AI sentence counts are identical in all 6,431 files | M | decisions.md 2026-11-17 (Cause of the 485-character difference) |
| Full Spark pass, 10-K (2026-11-18, image v3, 8 slots) | 33,895 files, errors 0, 145,414 sentences, total_chars 12,072,969,307 (sums E, arithmetic); every year equal to the single machine and per-file IDENTICAL (6,431, 7,538, 7,118, 6,631, 6,177 rows); Spark elapsed_s 2022 493.8, 2024 428.6, 2025 445.6, 2026 434.2, 2023 589.7 (M, added 2026-11-19; pod 2026-11-18T20:56:33Z to 21:06:48Z; the 2023 result equals the single machine: files 7118, errors 0, sentences 9945, total_chars 2,491,659,539) | M | docs/FULL_PASS_RUN_PLAN.md section 10, decisions.md 2026-11-18 |
| Full Spark pass, 8-K | shards 329, filings 327,796, skipped_non_200 0, errors 0, ai_sentences 7,932, total_chars 1,950,957,520, elapsed_s 317.2; no full single-machine reference (2 shards only) | M | same |
| Spark checks A and B | A: 57 files, 391 sentences, total_chars 21,386,857, 37.6 s; B: 2 shards, 2,000 filings, 6 AI sentences, total_chars 11,331,767, 23.8 s; ENV lxml 6.1.3 libxml2 2.14.6 on driver and executors in every step | M | same |
| Spark time against the single machine (10-K, same years) | corrected 2026-11-19: Spark over single machine by year 2022 1.41, 2023 1.75, 2024 1.41, 2025 1.43, 2026 1.45; all five years 2,391.9 s versus 1,603.4 s, about 1.49 (E, arithmetic, n = 1 each). 2023 is the slowest year relative to the single machine, cause unknown (A: slow node or executor, or file-size effect); an observation only. The earlier "1.41 to 1.45" left out 2023. 2025: 445.6 s against 608.9 s of the cluster half (v2), cause not diagnosed | E | decisions.md 2026-11-18, 2026-11-19 |
| Cost of the full pass | cluster existed about 3.5 h (about 1.7 h idle), about 1.75 to 2.45 USD at list prices; the Billing daily bar of 2026-11-18 is about 2.5 USD (A, by eye, includes anything else billed that day), at the top of the estimate; no exact per-run figure exists | E, A | docs/FULL_PASS_RUN_PLAN.md section 10 |
| Cost of the cluster half | about $0.9 to $1.3 at list prices for about 1.8 h (cluster existed 18:06 to 19:54 UTC); the daily bar of 2026-11-17 is about 1.3 USD (A, by eye, also holds the 10-K VM session of that day); no exact per-run figure | E, A | docs/CLUSTER_RUN_PLAN.md section 6 |
| Laptop baseline, 57 filings | local_parse.py 6.6 s with 1 process, 2.5 s with 4, 2.2 s with 8 | M | |
| Gate 2 slice, 57 10-Ks of 2025 | parsed on the laptop (1 process, 6.9 s); stats.parquet 7,711 bytes and sentences.parquet 46,783 bytes uploaded by hand to Cloud Storage; sha256 equal after download; DuckDB query on the downloaded copy: files=57, sentences=391 (Business 109, MD&A 18, Risk Factors 264), total_chars=21,386,857, GATE2 QUERY PASS | M | decisions.md 2026-11-16; src/analysis/gate2_query.py |
| Single-machine parse, 6,431 10-Ks of filing year 2025, n2-standard-8, parser v2, Cloud Storage mode, 4 procs | elapsed 449.3 s (read and parse 448.4 s); files=6431 errors=0 sentences=39818 by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992 | M, one run (n=1) | gs://<bucket>/logs/run4.log |
| Same, 8 procs | elapsed 296.9 s (read and parse 296.0 s); RESULT line identical to the 4-proc run except elapsed_s | M, one run (n=1) | gs://<bucket>/logs/run8.log |
| First Cloud Storage mode check, 57 filings of 2025 | files=57 errors=0 sentences=391 total_chars=21386857, elapsed 5.2 s; matches the reference numbers | M | decisions.md 2026-11-10 |
| Speedup of 8 procs over 4 procs | about 1.51x (449.3 / 296.9) | E (arithmetic) | |
| Core-seconds per 10-K (procs x elapsed / 6,431) | about 0.28 with 4 procs, about 0.37 with 8 procs; cause of the difference unknown, no conclusion drawn | E (arithmetic) | |
| Benchmark VM billing | ran about 4.7 hours; about $1.8 at list price; replace with the Billing Reports figure when known | E | |

## Cloud Storage layout (bucket aiwr-<project id>)
- raw/10-K/<year>/<accession>.htm or .txt: phase 1 documents. 2025/: the 57 filings used for the first Spark test. out/parse_2025/: output of that test (old parser).
- raw8k/v1-s1000/phase2 and phase3: 8-K shards shard-NNNNN.parquet (columns: accession, cik, form, filing_date, report_date, year, items, primary_document, http_status, n_bytes, content).
- manifest/download_manifest.parquet, code/ (scripts used on the VM), logs/.

## Not verified yet (assumptions)
- Claude API classification accuracy and cost per sentence.
- Whether the Atlas free tier supports Search and Vector indexes, and its capacity for sentences and vectors.
- Whether the gap relates to later outcomes, and how many usable outcome events exist for operating companies.
- Single-machine versus cluster time on the same 6,431 filings: done 2026-11-17 (see the rows above); n = 1 each.
- Volume of 8-K exhibit text (only whole-package size is known). Total AI sentences in the full corpus (about 200,000 is a rough extrapolation) and the cross-year duplicate rate. The 8-K main documents contribute little AI text (E, one shard of 2022: 2 AI sentences in 1,000 filings). Estimate for the 8-K floor (327,796 filings): about 650 to 1,300 AI sentences if every shard looked like the two checked (E); both shards are from 2022 to early 2023, so 2024 to 2026 are not covered and later rates may be higher.
- Whether Airflow and Pub/Sub earn credit.
- Effect of fiscal-year alignment on the XBRL join. XBRL coverage: in a 27-company pilot R&D was reported by 8 and capex by 19.
