# Decisions

## 2026-11-01

- Batch Spark over the full corpus is the main proof of scale; the stream is a time-boxed demo.
- Corpus floor: full-scale run must cover at least filing years 2022 to 2026.
- All numbers in docs must be labeled measured, estimated, or assumed.

## 2026-11-0X  Sentence splitting loses part of some sentences (measured on dev sample)
- Dev sample, 1,534 AI sentences from 399 10-Ks. Measured: 100 (6.5%) end without terminal punctuation
  (Business 57, Risk Factors 34, MD&A 9); 85 (5.5%) start with a bullet or list marker.
  94 lowercase-start fragments were dropped from label candidates. Overlap between these groups not measured.
- Cause (from 5 inspected cases, not verified more widely): hard line breaks inside a paragraph and
  bullet items are treated as sentence boundaries.
- Not measured: AI keywords split across a line break (those sentences are missing from the table).
- Effect: concrete claims may be under-counted, mostly in Business. Biased, not random.
- Plan: fix in the Spark parse stage (join hard-wrapped lines, keep prev/next sentence, add is_fragment),
  then re-measure before and after.
- Dev labels (ids 1-256) are labeled on the sentence text as extracted, not on the repaired text.

## 2026-11-08  GCP quotas (measured with gcloud, project-level, us-central1)
- CPUS_ALL_REGIONS=12 (binding), CPUS(us-central1)=32, N2_CPUS=32, E2_CPUS=8, INSTANCES=8,
  IN_USE_ADDRESSES=4, SSD_TOTAL_GB=250, DISKS_TOTAL_GB=2048, GPUs=0. Quota increases are not allowed on the trial.
- Consequence (inference, to be tested): cluster compute is at most ~1.5x the laptop (12 vCPU vs 8 threads), so
  wall-clock speedup may be small or negative. Scale argument rests on data size vs RAM, parallel reads from
  Cloud Storage, and the heavy stages; the speedup is reported as measured, whatever it is.
- Cluster plan: one zonal GKE Standard cluster, n2-standard-4 nodes, max 2 for Spark, pd-standard boot disks,
  create per run and delete after each run.
- Prices (list, estimated): n2-standard-4 about $0.194/h; GKE fee $0.10/h, offset by the $74.40 monthly free tier for one zonal cluster (not verified on the trial account).
- Quotas may still change: Google showed a notice that per-family CPU values are being updated over 2-3 weeks. Re-check before the smoke test.

## 2026-11-08  Labeling closed: evidence, provenance, limits
- Label set: 256 sentences, four labels (concrete, vague, risk, not_ai). Hand-balanced across sections and skewed to recent years; label shares are NOT corpus shares.
- Only clean human-vs-AI comparison: ids 21-50 labeled blind by the owner. Claude vs owner: 23/29 agree, kappa about 0.67 (id 50 was blank). Second AI vs owner blind: 22/29, kappa about 0.63 (its prompt carried updated rules). Claude vs second AI: 25/30, kappa about 0.75.
- Review queue (71 sentences): Claude vs second AI 58/71 agree (kappa about 0.73); random 30 unflagged rows 30/30 agree; claude_only sample of 30: 28/30 agree.
- Adjudication of AI disagreements by the owner: in 10 of 10 concrete-vs-vague disputes the owner chose concrete. A later recheck of 11 borderline sentences: the owner kept vague, the second AI said concrete for 8 of them.
- Provenance of ids 51-256: human_adjudicated 16, two_ai_agree 57, claude_only 133. The 133 claude_only rows were not checked by a human; 30 of them were checked by a second AI.
- Not done: self-agreement re-label (contaminated after the owner saw Claude's labels), a second human labeler, second-AI pass on the last 105 claude_only rows.
- Sensitivity plan: strict vs loose version for the 17 generic_capability rows. financial_link (6 rows) is a Claude proposal.
- Gate 1 decision: PASS (owner, 2026-11-08). Proceed with four labels. Default if accepted: proceed with four labels. Fallback: collapse to concrete and vague only.

## 2026-11-08  Spark parse job on GKE, 57 x 2025 10-K (measured)
- Image spark-parse:v1 built with Cloud Build (2m12s). Reads gs:// via the GCS connector, writes Parquet (stats, sentences).
- Cluster result: files=57 errors=0 sentences=380, by_section Business 109 / Risk Factors 253 / MD&A 18 = identical to the local run.
- Mismatch: total_chars 23,027,532 on the cluster vs 21,386,857 locally (+7.7%). Hypothesis (unverified): ix:header block not dropped in the container's older lxml/libxml2. To check and fix, then rebuild as v2.
- Timing: spark-submit 80.4 s end to end; Spark job elapsed_s=30.6; local single process 4.3 s. Fixed costs dominate at this size; no scale conclusion from this run.
- Ops notes: a failed cluster create in Cloud Shell can still leave a running cluster (check the console); a stale kubectl proxy on port 8001 caused a false failure.

## 2026-11-08  Download throughput benchmark (measured, from a home connection)
- 5,000 random 2022-2026 filings (10-K and 8-K in their natural mix), 2 requests per filing, 5 requests/s, 4 threads.
- Result: 5,000 of 5,000 ok; 9,411 requests at 4.99/s; HTTP 200 x 9,400 and 503 x 11 (retried); no 429, no 403.
- Latency p50 0.10 s (index) and 0.12 s (document); p95 0.28 s and 0.49 s. Mean size 8-K 41 KB, 10-K 2,925 KB; 0.81 MB/s.
- Conclusion: the SEC rate limit is the only bottleneck; extra threads do not help.
- Projection with 2 requests per filing: 2022-2026 = 40.9 h at 5/s (25.5 h at 8/s), about 116 GB; 2020-2026 = 58.8 h (36.7 h), about 163 GB.
- 10-K is 10% of requests and 88% of bytes (bandwidth-bound); 8-K is 90% of requests and 12% of bytes (request-bound).
- Plan (not yet tested): use the SEC bulk submissions.zip for primaryDocument, items, reportDate and size, which cuts the requests to 1 per filing
  (about 20.4 h at 5/s for 2022-2026), run from a small GCP VM, and pack 8-Ks into Parquet shards. 10-Ks first.

## 2026-11-08  Co-registrant duplicates in the SEC full-index (measured)
- The index has one row per registrant, so a joint filing appears once per CIK with the same accession number.
- 10-K 2020-2026: 49,099 rows, 47,323 distinct accessions (1,776 duplicates, 3.6%). 8-K: 479,361 rows, 468,852 distinct (10,509, 2.2%).
- Floor 2022-2026: 367,618 rows, 359,359 distinct. Target 2020-2026: 528,460 rows, 516,175 distinct.
- Consistency check: the 5,000-filing benchmark sample contained 2 duplicate accessions; the expected number was about 1.5.
- Consequences: download and parse each accession once; key filings by accession and keep a filing_registrants bridge (accession, cik);
  count sentences per accession; decide in week E which registrant a shared 10-K is assigned to in the company-year table.
- Earlier statements of "49,080 / 49,099 10-Ks" are index rows, not distinct filings.

## 2026-11-08  SEC bulk submissions.zip validated (measured)
- submissions.zip: 1,573,588,144 bytes, 997,524 members (992,106 main, 5,417 shard); parsed in 59 s on the laptop.
- Distinct accessions equal the full-index for 10-K 2020-2025 in every year and for 8-K 2021-2025; 8-K 2020 differs by 2.
  2026 differs (+13 10-K, +2,319 8-K), probably because the cached index is older (not verified).
- primaryDocument equals the main document found through the index page for 4,998 of 4,998 sampled filings. Downloads need 1 request per filing, not 2.
- 8-K: 471,169 distinct filings, items present for all; Item 2.02 = 121,879 (25.9%), 86,168 in 2022-2026.
  Item 4.02 = 1,926 (by year 96, 840, 288, 240, 237, 132, 93); the 2021 spike is probably SPAC warrant restatements (not verified, check SIC 6770).
  NT 10-K 2022-2026 = 4,209; 10-K/A = 3,905.
- 10-K filing year minus report year: 0 for 7,733, 1 for 39,246, 2+ for about 350. Join XBRL on reportDate, not on filing year.
- Inline XBRL share of 10-Ks: 39% (2020), 54% (2021), 85-88% (2022-2026).
- size is the whole filing package: 10-K mean 15.4 MB, 8-K mean 1.5 MB (median 0.28 MB). 2022-2026 packages total about 1,063 GB;
  the text main documents we process are about 112 GB (about 10%).
- Download plan: phase 1 10-K 2022-26 (33,895 files, 1.9 h at 5/s), phase 2 8-K Item 2.02 2022-26 (86,168, 4.8 h), phase 3 other 8-K 2022-26
  (241,628, 13.4 h); floor total 361,691 files, 20.1 h, about 112 GB; target with 2020-21 is 518,505 files, 28.8 h, about 158 GB.

## 2026-11-10  Missing sections in the dev sample: asset-backed issuers are the main cause (measured)
- 399 10-Ks, 1,197 sections: 294 failed (body under 1,000 chars) = 24.6%. 79 filings had all three sections missing.
- 50 of 399 filings (12.5%) are asset-backed issuers (SIC "Asset-Backed Securities"); all 50 miss all three sections ("Omitted").
  They account for 50 of the 79 all-missing filings and 90 of the 109 "not applicable or omitted" sections.
- Failure categories (all filings): not applicable or omitted 109, short or cut off 96, heading format not matched 79,
  incorporated by reference 6, item absent 4, cross-reference index 0.
- Refinement of the ambiguous ones (second pass): other_short 89 (mostly table-of-contents lines), same-document pointer 7,
  exhibit pointer 2, toc_only 4. Examples: Entergy uses a cross-reference table; Carnival points to Exhibit 13.
- Decision: the company-year panel excludes SIC 6189 (asset-backed). Blank-check companies are kept and flagged.
- Extraction success for operating companies is higher than the 73-77% shown on the first chart; exact numbers to be added from eda_operating_companies.py.
- Parser follow-ups (low priority, in the Spark stage): skip table-of-contents lines, fall back to title-only headings, follow same-document pointers.

## 2026-11-10  Effect of the parser fix on the dev sample (measured)
- AI sentences: 1,534 -> 1,587. No terminal punctuation 6.5% -> 1.9%; starts lowercase 6.1% -> 1.3%; median length 194 -> 205 characters.
- Share of operating-company 10-Ks with AI language, old -> new: 2020 13% -> 15%, 2021 4% -> 4%, 2022 19% -> 19%, 2023 16% -> 18%,
  2024 31% -> 31%, 2025 60% -> 62%, 2026 74% -> 76% (about 50 filings per year). The parsing bug changed the estimates by at most 2 points,
  so the rise between 2023 and 2025 is not an artifact of the parser.
- Labeled sentences (256): 234 identical in the new parse, 22 (8.6%) were fragments of longer sentences, 0 lost.
  Plan: replace the 22 by their full sentences and re-confirm labels where the added text could matter.

## 2026-11-10  22 cut labeled sentences replaced by full sentences (measured)
- After the parser fix, 22 of 256 labeled sentences (8.6%) turned out to be fragments of longer sentences. They were replaced by the full text
  (notes: fragment_completed) and re-read. 16 kept their label; 6 changed: 27 concrete->risk, 57 vague->risk, 144 vague->risk,
  94 vague->concrete (generic_capability), 220 vague->concrete (financial_link, proposed), 180 risk->not_ai.
- Labels now: risk 125, vague 63, concrete 66, not_ai 2 (256 in total). The change log is in docs/labels/adjudications.csv (round fragment_completed).
- Lesson: labels made on cut sentences can flip once the full sentence is visible, 6 of 22 here. Labeling should always use the repaired text.

## 2026-11-10  Reference numbers for the 57 10-Ks of 2025 after the parser fix (measured)
- Local parse_lib: files 57, sentences 391 (Business 109, Risk Factors 264, MD&A 18), total_chars 21,386,857.
  Before the fix: 380 sentences (109, 253, 18) and the same total_chars.
- total_chars did not change because replacing a source newline by a space keeps the character count. It cannot detect this bug.
  Cross-checks between laptop and cluster use the file count, the error count and the sentences per section.

## 2026-11-10  Correction: the 7.7% total_chars difference between cluster and laptop is explained (measured)
- The entry of 2026-11-08 called the cause an unverified hypothesis. It is now confirmed. Parsing the 57 filings of 2025 on the laptop without dropping the hidden
  inline-XBRL block (ix:header) gives total_chars 23,027,532, exactly the cluster number. With the block dropped the laptop gives 21,386,857. The container's older lxml and libxml2
  did not drop the block.
- Fix: parse_lib.py removes ix:header from the raw bytes with a regular expression before parsing (commit c0955a8), so the result no longer depends on the library version.
  Image spark-parse:v2 contains this fix, so a v2 run on the 57 filings should give total_chars 21,386,857 and 391 sentences.
- Do not mix this up with the later source line wrap fix: ix:header changes total_chars but not the sentences; the line wraps change the sentences but not total_chars.
- The cold-start test of 2026-11-10 (a new session reading only the repository) answered the framing, status, runbook and architecture questions correctly and found
  this stale statement. CLAUDE.md and docs/STATUS.md are loaded automatically at the start of a Claude Code session.

## 2026-11-10  Single-machine baseline on the 6,431 10-Ks of 2025 (measured)
- The Cloud Storage mode of local_parse.py ran for the first time (n2-standard-8, parser v2) and matched the expected 57-filing numbers: files=57 errors=0 sentences=391 total_chars=21386857 (M).
- The first 4-proc run on the full 6,431 filings lost its output when Cloud Shell disconnected and was discarded. The valid numbers come from the rerun inside tmux.
- Results (M, one run each, n=1): 4 procs 449.3 s; 8 procs 296.9 s. Both RESULT lines are identical except elapsed_s: files=6431 errors=0 sentences=39818
  by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992. Speedup of 8 over 4 procs about 1.51x (E, arithmetic).
- Superseded: the earlier estimate "about 0.075 s per 10-K, about 1.3 core-hours for all 10-Ks". Measured: about 0.28 core-seconds per 10-K with 4 procs (about 0.37 with 8),
  so about 2.6 core-hours for 33,895 10-Ks (E, arithmetic). The cause of the higher cost per file with 8 procs is unknown; no conclusion is drawn.
- Extrapolation, not measured: at about 21.7 files per second (8 procs), one machine would parse 33,895 10-Ks in about 26 minutes (E). This weakens any claim that one machine
  cannot do the work. The scale argument must rest on the heavier stages and the data volume, not on parsing alone.
- The cluster must be compared with the 4-proc time (449.3 s), which matches 4 task slots. The 8-proc time (296.9 s) is the best result of this machine.
  Report both in the comparison table. The cluster half (image spark-parse:v2, same 6,431 filings, 4 task slots) is still open.
- The benchmark VM ran about 4.7 hours, about $1.8 at list price (E); the real figure comes from the Billing Reports.

## 2026-11-11  8-K download of phases 2 and 3 finished (measured)
- The download finished without failures: 327,796 filings ok, 0 failed, 329 shards (87 in phase2, 242 in phase3), 65,978 s, 4.97 requests per second (M).
  115 HTTP 503 responses were retried and none ended as a failure (M). The earlier estimate of about 18.2 h (E) is replaced by the measured 65,978 s (about 18.3 h, E by arithmetic).
- raw8k/v1-s1000/ is 2,649,969,372 bytes against 13.25 GB of raw content reported by the script, so Parquet compression is about 5x (E); about 8.05 MB per shard (E).
- The corpus floor (33,895 10-K + 327,796 8-K = 361,691 filings) is now complete in Cloud Storage. Gate 3 is not decided: its criterion needs a full-scale run over the floor. [Superseded 2026-11-18: Gate 3 passed, see "2026-11-18 Gate 3 decision: passed".]
- VM aiwr-dl was stopped, not deleted, to keep the option of phases 4 and 5 (the 2020 and 2021 filings). While it is stopped only its disk is billed.

## 2026-11-12  Grouped evaluation harness and two floor baselines (measured)
- Built src/classify/eval_harness.py (data loading, splits, metrics, cluster bootstrap), src/classify/run_floors.py and tests/test_eval_harness.py (14 tests, including the leakage assertion for every fold of every seed).
  Results are in docs/results/floors.md. Nothing was trained; no model, no API call.
- Evaluation set: ids 1 to 20 excluded (they calibrated the guideline, so they are not independent test data) and not_ai excluded (n = 2, ids 36 and 180, too few to evaluate or learn a class).
  This gives n = 234 (60 concrete, 59 vague, 115 risk) from 97 companies and 99 filings (M). Labels are used as they stand; generic_capability (17 rows) is only flagged, the strict versus loose comparison is not done yet.
- Splits: StratifiedGroupKFold, 5 folds, shuffled, groups = cik, stratified on label, 10 seeds. Reason for grouping by cik: 99 companies give 256 sentences (up to 6 sentences per filing), so sentences of one company are not independent and a random split would leak company wording into the test part.
  Intervals: cluster bootstrap over ciks (2,000 resamples, seed 0) on the out-of-fold predictions of seed 0, not over sentences, for the same reason.
- Floors (M): majority class accuracy 49.1% [bootstrap 42.2 to 57.1], macro-F1 22.0% [19.8 to 24.2]; section rule accuracy 68.8% [62.6 to 75.0], macro-F1 51.4% [47.5 to 55.0].
  The range over the 10 seeds is zero for both floors because the training majority never changes between folds; the seeds only matter for models that learn more than a majority.
- The section rule never predicts vague (F1 vague 0). It is an in-sample 68.4% on all 256 rows without any split, which confirms the earlier arithmetic estimate; that number is not a held-out result.
- A model is only interesting if it clearly beats the section rule, above all on vague versus concrete inside Business and MD&A, where the section rule has no information. Not tested: any trained model.

## 2026-11-12  Rule and TF-IDF baselines, fixed settings (measured)
- Added src/classify/baselines.py, run_baselines.py and tests/test_baselines.py (7 tests); results are in docs/results/baselines.md. Same harness, 5 grouped folds, 10 seeds, n = 234. Untuned: no hyperparameter search.
- Fixed settings: TF-IDF word 1 to 2-grams, lowercase, min_df=2; logistic regression class_weight="balanced", C=1.0, max_iter=2000, random_state=0. The vectorizer and the section encoder sit inside a pipeline that is rebuilt and fitted on the training part of every fold; a test checks that no word that appears only in the test part enters the vocabulary.
- Rule A (unfitted): a short list of patterns (number, percentage, currency, year, CamelCase or trademark name, five action words) written before any prediction and not tuned on the labels. Reading of the task: the concrete test comes first, so a Risk Factors sentence with a number is concrete; otherwise risk in Risk Factors and vague elsewhere.
- B (text only) against C (text plus section): the section on and off comparison shows how much of the signal is only the section, which the section rule already captures. Measured (M): B macro-F1 67.8%, C 62.9%, section rule 51.4%; paired median difference to the section rule +16.4 points (B) and +11.4 points (C). Adding the section did not help here; C predicts vague less often (recall vague 28.8% against 52.5%). With n = 234 from 97 companies the intervals are wide (B 62.1 to 77.1, C 56.9 to 70.4), so the order of B and C is not established.
- Model D (Business and MD&A, concrete versus vague, n = 102 from 51 companies) has its own splits and its own floor. Median accuracy 52.9% against 56.9% for the training majority; median macro-F1 52.2% against 36.2%. The accuracy intervals overlap and the sample is small: the hard question is not solved by words alone at this size.
- Coefficients of B trained on all rows are descriptive only (words such as platform, powered and customers lean concrete; infrastructure, software and business lean vague). They are not an evaluation result.
- Harness change: metrics() and cluster_bootstrap() got an optional classes argument (default unchanged) so that D is averaged over two classes; existing tests unchanged and passing.
- Pilot scripts (scripts/pilot/run_light.py, sec_bench.py, sec_survey.py): the hard-coded contact address in the User-Agent was replaced by the environment variable SEC_USER_AGENT (the scripts exit with an English message if it is unset) and Chinese comments were translated to English (commit c33e20e). The git history is not rewritten; the old commits still contain the earlier address. The scripts were not run against sec.gov after the change (AST comparison and py_compile only).

## 2026-11-16  Order of classifier improvements
- Order: (1) embeddings with logistic regression, (2) an LLM baseline after measuring the API cost per sentence, (3) more labels in Business and MD&A only if needed.
- Reason: the hard question (concrete versus vague inside Business and MD&A) has only 102 sentences from 51 companies (M, docs/results/baselines.md). Tuning on it risks overfitting to a very small set, so no hyperparameter search yet; the untuned numbers of rule A and models B, C and D stay as the reference that later models must beat. More labels come only if the improved models still cannot be separated from the baselines by the intervals.
- The check-in deck (state 2026-11-16) is kept outside the repository; its plan is docs/CHECKIN_DECK.md.

## 2026-11-16  Billing facts and the Composer episode
- Billing Reports (read by the owner on 2026-11-16, about 10:20 CT, M): $253.58 of $300.00 credits remain; usage cost from 2026-11-01 to 11-16 was $19.68 before credits, of which Cloud Composer $15.14 and Compute Engine $3.90; the owner was charged $0.00 because the credits paid all of it. Details in docs/FACTS.md.
- Composer episode (M, audit log read by the owner, UTC): environment "adsp-airflow" created about 2026-11-07 20:45 and deleted 2026-11-08 20:05 to 20:12 (about 23 h, E); created again about 2026-11-15 22:18 and deleted 2026-11-16 00:32 to 00:40 (about 1.9 h, E). A list of Composer environments in us-central1 returned 0 items (M). Cost split read by eye from the daily chart (E): about $14.0 and about $1.1. The owner states the first run was for this project and the second for another assignment; this is not verified. This pipeline does not use Composer (dags/ is empty).
- Decision: report usage cost, and state that the credits paid for it, instead of reporting a charge of $0. Figures for this project (about $18.6, E) are upper bounds because the GCP project is shared with other coursework.
- Decision: do not split the shared project now, because the data and the images live in it. The end-of-job check now includes Composer (LESSONS 28).
- Superseded: the credit figure of about $262 on 2026-11-08 and the open task "replace the VM estimates with Billing figures": Billing gives only the Compute Engine total, so the per-VM estimates stay E.

## 2026-11-16 Gate 2 re-judged: passed (slice test)
Gate 2 was "not reached" on 2026-11-15 (M). Re-judged after a slice test whose pass criteria were written before the run. Criterion (PROJECT_BRIEF): one small slice flows from download to a stored, queryable result. Definition used: stored = parsed output as Parquet in Cloud Storage (gs://<bucket>/slice/gate2/); queryable = DuckDB SQL on that Parquet. The brief does not require Atlas.
- Slice: the 57 dev 10-Ks of 2025 (data/dev/raw/10-K/2025), parsed on the laptop with src/parse/local_parse.py (1 process, 6.9 s, n=1, M). Output: stats.parquet (7,711 bytes) and sentences.parquet (46,783 bytes), uploaded by hand through the web console.
- Evidence (M): both files were downloaded back and their sha256 equals the originals (sentences 6fd29b5ccbb6ff084a21f540ea536e31c1a12e14a4a43313f0e41323de046c56; stats 6548f102913826d84183209997714cd95cac59955966f728d3714367b9341de9). src/analysis/gate2_query.py, run with the owner's conda Python on the downloaded copies, printed files=57, sentences=391, Business 109, MD&A 18, Risk Factors 264, total_chars=21386857 and GATE2 QUERY PASS. files and total_chars come from stats.parquet; sentence counts from sentences.parquet.
- Limits: the query ran on a downloaded copy, not in place in the cloud (no HMAC key, owner decision). The slice was parsed on the laptop and uploaded by hand: it is not an automatic cloud pipeline. Automated cloud execution is left for the large-scale parse (Gate 3).
- Fallback: unchanged (close to the current state).

## 2026-11-16 Model E (MiniLM embeddings + LR): NOT IMPROVED
Rule fixed before the run: IMPROVED if the median paired macro-F1 difference E minus B is at least +3.0 points and positive in at least 8 of 10 seeds (a decision rule, not a significance test).
- Result (M): median +2.0 points (min +0.4, max +5.8), positive in 10 of 10 seeds, so NOT IMPROVED. Macro-F1 E 70.3 [69.1 to 73.4] versus B 67.8 [64.5 to 70.3] (median over seeds [range]); accuracy 74.4 versus 73.1; the seed-0 bootstrap intervals overlap (E 64.0 to 76.1, B 62.1 to 77.1). E minus section rule: median +18.9 points.
- Observations, not part of the rule: F1 vague 56.7 versus 52.6; F1 concrete 63.9 versus 64.3; F1 risk 90.5 versus 89.1. Hard question (Business and MD&A, n = 102, 51 companies, report only): E accuracy 65.7 and macro-F1 65.3 versus the floor 56.9 and 36.2; the earlier TF-IDF model D had 52.9 and 52.2 with its own splits (not a pre-registered comparison; intervals are wide).
- Limits: same untuned settings as B (C 1.0, class_weight balanced), which may not suit unit-norm vectors; long sentences may be truncated by the encoder (maximum length not verified); n = 234 sentences from 97 companies.
- Decision: keep model B as the reference baseline. Fallback: LLM baseline next; measure the API cost per sentence first and tell the owner before any paid run.
- Files: src/classify/embeddings.py, src/classify/run_embeddings.py, tests/test_embeddings.py, docs/results/embeddings.md.

## 2026-11-16 LLM baseline (Gemini): pre-registration, no API call made yet
Written before any model call. Code: src/classify/llm_gemini.py, src/classify/run_llm_baseline.py, tests/test_llm_baseline.py; prompt: src/classify/prompts/llm_v1.txt (sha256 7139d01353ba0766abb45b852e42538ea48db9ab07d281ff5db56caf8461e95d).
- Models: primary gemini-3.8-flash on the free tier (note: free-tier content may be used by Google to improve its products; the data are public SEC sentences and the guideline). Secondary gemini-3.5-flash-lite, reported only, not used for the decision.
- Prompt: guideline v0.5 plus the instruction plus 2 examples per class (ids 1, 2, 3, 4, 5, 6, the first two per class in id order). It was developed only on ids 1 to 20 and is frozen: it is never edited after seeing results on the 234 evaluation sentences. Input is the sentence text only (no section).
- Rule: the primary model's macro-F1 on the 234 evaluation sentences must be at least 70.8 (model B median 67.8 plus 3.0 points). The program prints "LLM DECISION: IMPROVED" or "LLM DECISION: NOT IMPROVED". This is a decision rule, not a significance test. Model B is recomputed with the existing harness first and the run stops if its median macro-F1 does not round to 67.8.
- Fallback: keep model B as the reference baseline and do not use the LLM for the full corpus (an audit sample is still possible).
- Thinking cannot be turned off (lowest level: low for gemini-3.8-flash, minimal for gemini-3.5-flash-lite) and thinking tokens count as output tokens. Temperature (set to 0) may be ignored, so outputs may vary between runs. The primary result is ONE run per sentence. Run-to-run disagreement is measured on dev ids (--measure sends the same dev sentences twice, the second pass bypassing the cache) and reported; if it is high, the owner decides about majority voting before the evaluation run, using dev ids only.
- The request fields (generateContent body, thinkingConfig, response schema, host) were not fully verified in the documentation and are checked by the first --measure run; the request is built in one function (build_request_body) so that it is easy to correct. A --no-schema option sends no response schema and uses a strict parser.
- Independence caveat: about 190 of the 256 labels come from AI labelers (Claude and a second AI), so an LLM score measures agreement with AI labels, not with an independent truth. A split by label provenance is reported (report only).
- Paid-tier equivalent prices (USD per 1M tokens, Google pricing page, read by the owner on 2026-11-16): gemini-3.8-flash 0.75 input and 3.75 output through 2026-12-31 (1.50 and 7.50 from 2027-01-01); gemini-3.5-flash-lite 0.30 and 2.50. The free tier cost is 0; the equivalent is recorded.
- No API call has been made yet.

## 2026-11-16 LLM baseline: Amendment, before any API call
- Finding (owner, M): evaluation sentence id 230 is a near-duplicate of prompt example id 5 (same text except "AI" versus "artificial intelligence"; similarity ratio 0.961, M). The earlier prefix check found 1 of 234 but cannot find near-duplicates that start differently.
- Example rule changed: per class, the first two ids in id order among ids 1 to 20 whose sentence has no near-duplicate in the evaluation set (difflib SequenceMatcher ratio on lowercased text of at least 0.85; the threshold is an assumption). Example ids are now 1, 2, 3, 4, 6, 7 (before: 1 to 6); id 5 (risk) was replaced by id 7 (risk). --measure now draws from ids 1 to 20 minus these example ids, so id 5 can be used for measuring.
- New prompt hash (sha256): 2e4f39e0813b267bb77992b979261cd0a97f9adf25097374333a9ff116f4fe5d. This supersedes the hash 7139d01353ba0766abb45b852e42538ea48db9ab07d281ff5db56caf8461e95d in the entry above; only the Examples section changed.
- Check on the rebuilt prompt (python src/classify/run_llm_baseline.py --check-prompt, M): 6 examples against 234 evaluation sentences, 0 whole-sentence hits, 0 hits on the 60-character prefix, 0 hits at ratio 0.85. Dev id 18 (concrete) also has a near-duplicate in the evaluation set (ratio 0.923, M), but it is not a prompt example.
- No API call has been made yet.

## 2026-11-16 LLM baseline: Clarification, before any API call
- The statement "developed only on ids 1 to 20" applies to the examples and the instruction wording. The guideline text (v0.5) is the project's labeling standard: its amendments were settled by adjudicating labeled sentences, which may include evaluation ids, and its calibration table paraphrases real candidates. The sentence-overlap checks cover only the "Sentence:" blocks, not paraphrased gists.
- Therefore the LLM score is optimistic compared with a classifier that has not seen the guideline's adjudications, and the labels were themselves produced following this guideline. This is a limit on the comparison with models B and E; it is not a change to the rule (macro-F1 at least 70.8).
- The similarity listing for the calibration table is reported to the owner; if it shows evaluation sentences paraphrased in the table, a further amendment will follow.
- No API call has been made yet.

## 2026-11-16 LLM baseline: Amendment 2, before any API call
- Exposed evaluation ids (owner finding, M), paraphrased in the guideline text inside the prompt: 44 (calibration table row 12), 46 (table row 11 and the quoted example under "Market or industry statements"), 147 (the quoted example under "Generic data-analysis purposes") and 230 (table row 5, the gist of the removed example id 5). Rows 8, 10 and 13 are same-company or same-topic overlaps, not the same sentence, and were left.
- Deleted from src/classify/prompts/llm_v1.txt, nothing else: calibration table rows 5, 11 and 12; the quoted example "IoT, 5G and AI are driving digital transformation"; the quoted example "use machine learning to synthesize data sets and derive actionable insights" (the bullet now reads "Generic data-analysis purposes").
- New prompt hash (sha256): 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711. It supersedes 2e4f39e0813b267bb77992b979261cd0a97f9adf25097374333a9ff116f4fe5d (and the earlier 7139d01353ba...).
- Scan of the rebuilt prompt (one-off script outside the repository, offline cached MiniLM, M): 32 items (quoted strings of 8 or more characters, calibration table gists, example sentences) against the 234 evaluation sentences; 7 items have a best cosine similarity of at least 0.70 (assumed threshold, report only, nothing else deleted): "we use or incorporate AI" 0.842 (id 199), "we use AI" 0.762 (id 199), "Artificial Intelligence ('AI')" 0.751 (id 38), "machine learning models used in credit underwriting" 0.738 (id 232), "AI is transforming the way we do business." 0.737 (id 199), "We intend to leverage AI to enhance our offerings." 0.717 (id 199), and the risk example sentence 0.718 (id 144). These are short generic phrases or topic overlaps; the exact sentences of ids 44, 46, 147 and 230 are no longer present. src/classify/run_llm_baseline.py --check-prompt: 0 hits at whole sentence, 60-character prefix and ratio 0.85.
- Sensitivity report (report only, not part of the decision rule): the --run report gets a block "Sensitivity: excluding exposed ids" with accuracy and macro-F1 of the primary and the secondary model on the remaining 230 sentences, and model B's median accuracy and macro-F1 on the same subset (B is still trained on all training folds). The fixed id list is EXPOSED_IDS = [44, 46, 147, 230]. The decision rule is unchanged: primary macro-F1 on all 234 at least 70.8.
- No API call has been made yet.

## 2026-11-16 LLM baseline: Amendment 3, before any evaluation call
- Measurement results (M, gemini-3.5-flash-lite, dev sentences ids 5 and 8 to 20 = 14 sentences, two passes, schema on, free tier): all 28 outputs were valid. Mean tokens per sentence: input 2298, output 11, thinking 0. Paid-tier equivalent: 0.000716 USD per sentence, 0.1675 USD for 234 sentences, 143.19 USD for 200,000 sentences (E, from 14 sentences). Label differences between the two passes: 1 of 14. Agreement with the labels on these dev sentences (report only): 13 of 14 and 12 of 14.
- Majority-voting rule (proposed by the assistant in the project chat on 2026-11-16, after a first 5-sentence measurement had shown 1 of 5 label differences and before the 14-sentence measurement; it was not recorded in the repository at that time, and the owner ran the measurement without objecting): 3 or more differences in 14 would trigger a majority of 3 runs per sentence. Observed 1, so the evaluation uses ONE run per sentence, as pre-registered. The evaluation set had not been touched at that point.
- Request fields verified for gemini-3.5-flash-lite: generateContent with thinkingLevel minimal and the JSON schema work. For gemini-3.8-flash they are not verified because the model was unavailable.
- Availability: on the evening of 2026-11-16 (Central time) gemini-3.8-flash returned HTTP 503 ("high demand") once and a 60-second timeout once, while gemini-3.5-flash-lite answered HTTP 200 in 0.5 s with the same key. The program stopped with "HTTP 0: network error: TimeoutError" after 6 attempts.
- Availability fallback, fixed before any evaluation call: gemini-3.8-flash is retried on 2026-11-17, -18, -19 and -20. If a full evaluation run of gemini-3.8-flash has not succeeded by the end of 2026-11-20, the primary model becomes gemini-3.5-flash-lite with the same prompt (sha256 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711), the same rule (macro-F1 at least 70.8 on the 234 sentences) and the same sensitivity report, evaluated once. This choice does not depend on any evaluation result. It will be recorded as "primary replaced for availability".
- Full corpus: at about 2,300 input tokens per sentence the LLM costs about 143 USD (gemini-3.5-flash-lite) or more than 350 USD (gemini-3.8-flash) per 200,000 sentences (E), so the LLM is not planned for the full corpus. The default stays a tiered design: a cheap local classifier for all sentences and the LLM for an audit sample. Context caching could lower the input cost but is not verified.
- No evaluation call has been made yet.

## 2026-11-16 LLM baseline: first evaluation, secondary model, report only
- Result (M): gemini-3.5-flash-lite on the 234 sentences, one run per sentence, free tier, prompt sha256 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711: accuracy 91.0 [87.1 to 94.4], macro-F1 88.9 [84.1 to 93.1] (cluster bootstrap); model B median accuracy 73.1, macro-F1 67.8. Hard question (n = 102): accuracy 82.4, macro-F1 83.0. Sensitivity excluding ids 44, 46, 147, 230: 90.9 and 88.6. Tokens: input 539048, output 2415, thinking 0; paid-tier equivalent 0.1678 USD. Source: docs/results/llm_baseline.md.
- By label provenance (accuracy / macro-F1, M): claude_only (133 rows) 97.7 / 96.8; two_ai_agree (56) 85.7 / 85.1; no_source_tag (29, ids 21 to 50) 89.7 / 85.6; human_adjudicated (16) 56.2 / 53.2 (small groups, unstable).
- Interpretation (assumption A): the high score is consistent with the LLM mostly agreeing with AI labelers who followed the same guideline, rather than with an independent truth, but the provenance split cannot prove it. The human_adjudicated rows (16) are the sentences where the AI labelers disagreed, so they are hard by construction, and the claude_only rows (133) are the sentences only one labeler touched; both groups carry a selection effect, and 16 rows give wide intervals. Removing the four exposed ids did not change the score, so they are not the cause. A gold subset labeled by the owner on randomly chosen sentences would test the interpretation.
- The primary model gemini-3.8-flash was not run, so the decision rule was not applied. If the availability fallback of Amendment 3 applies on 2026-11-20 and gemini-3.5-flash-lite becomes primary, this result would exceed 70.8, but that would not show that the LLM is closer to the truth than model B. A gold subset labeled by the owner is proposed (decision pending).
- Code fix: build_report no longer crashes when only one model is run (KeyError for the primary); tests 31 passed.

## 2026-11-16 LLM baseline: Amendment 4, primary model replaced for availability (decided by the owner after the secondary result was known)
- Decision (owner): gemini-3.5-flash-lite becomes the primary model. gemini-3.8-flash is removed from the decision and is run only as an extra report if it becomes available. Reason: gemini-3.8-flash was unavailable on 2026-11-16 (HTTP 503 and a 60-second timeout) and the owner prefers to proceed rather than wait for the 2026-11-20 date fixed in Amendment 3.
- Honest status: this decision was made AFTER the gemini-3.5-flash-lite result (macro-F1 88.9) was known. Amendment 3 fixed the switch by date (2026-11-20) before any evaluation call; switching earlier deviates from that date rule. The verdict that follows is therefore NOT a clean pre-registered pass.
- Rule unchanged: the primary model's macro-F1 on the 234 sentences must be at least 70.8. Result 88.9, so the program will print IMPROVED, marked post-hoc. The value of this verdict is limited: the score mostly measures agreement with AI labels (see the first evaluation entry); the owner gold subset is the test of independence.
- Full corpus: unchanged. The LLM is not planned for all 200,000 sentences (about 143 USD equivalent for gemini-3.5-flash-lite, E); the tiered design stays the default.

## 2026-11-16 8-K shard reader and first real shard
- The reader was written: src/parse/shard_parse.py (pure function plus a local command-line wrapper), spark/parse_shards_job.py, the Dockerfile COPY line and tests/test_shard_parse.py. The Spark job file is only syntax-checked (no pyspark or Java locally) and still needs an image rebuild with a new tag and a first cluster run compared against the local wrapper on the same shards.
- Real shard phase2 shard-00000 (7,967,793 bytes, M): 1,000 rows, all http_status 200, filings 1,000, skipped 0, errors 0, ai_sentences 2 (one filing, Item 2.02), total_chars 4,702,704 (mean 4,703, median 3,684, max 58,249), elapsed 1.8 s (n=1). Extrapolation to 329 shards: about 10 to 14 minutes in one process (E).
- Observation (E, one shard of 2022): the 8-K main documents hold very little AI text; the extracted text is much smaller than the raw main document (mean 4,703 characters against about 40 KB raw); exhibits (where press releases usually sit; assumption A) were not downloaded. The role of the 8-K in the project (outcome events through the items column, or AI text) is not decided; a later shard from phase3 will be checked first.
- Open decision (owner): whether the 8-K text analysis stays in scope, and whether the 8-K run needs the cluster at all given about 10 to 14 minutes single-process.

## 2026-11-16 8-K second real shard (phase3 shard 00049)
- Shard phase3 shard-00049 (8,684,033 bytes, M): filing_date 2022-12-27 to 2023-01-05 (year 2022: 529, 2023: 471); 1,000 rows, all http_status 200; filings 1,000, skipped 0, errors 0; ai_sentences 4 from 4 filings (items 5.02 three times, 9.01 three times, 8.01 twice, 5.03, 5.07 and 1.02 once each); total_chars 6,629,063 (mean 6,629, median 4,776, max 253,717); elapsed 2.1 s (n=1).
- The 4 sentences: three come from executive biographies (Item 5.02) and one from a licensing agreement; one is a keyword false positive (a law degree, "LLM in Taxation", matched by the shared pattern \bLLMs?\b; the keyword list was not changed because it would change the reference numbers; the not_ai label covers this kind of match).
- Side by side: shard 00000 (2022-01) 2 AI sentences per 1,000 filings, mean total_chars 4,703; shard-p3-00049 4 per 1,000, mean 6,629.
- Estimate (E): if every shard looked like these two, the 8-K floor (327,796 filings) holds about 650 to 1,300 AI sentences; a hand-computed Poisson interval on 6 events in 2,000 filings gives about 360 to 2,100. Both shards are from 2022 to early 2023, so 2024 to 2026 are not covered; the share of dev 10-K filings with AI language rose from 18% (2022) to 76% (2026), so later 8-Ks may be higher. 8-K main documents are very unlikely to matter for the AI sentence counts compared with the roughly 200,000 expected from 10-Ks (E). Single-process time for 329 shards: about 11 to 15 minutes (E).
- Open decisions (owner): the role of the 8-K (outcome events through the items column, or AI text); whether the 8-K needs the cluster at all; how Gate 3 counts the 8-K. [The Gate 3 part is superseded 2026-11-18: Gate 3 passed, see "2026-11-18 Gate 3 decision: passed"; the role of the 8-K stays open.]

## 2026-11-17 Cluster half of the single-machine comparison
- Times are UTC, 2026-11-17 (M unless marked). Cluster aiwr-spark created 18:06:03 to 18:12:19, deleted 19:49:06 to 19:54:10 (about 1.8 h in total, E). The third node was added between about 18:56 and 19:24 (exact time not recorded).
  Teardown verified: clusters, forwarding rules, addresses and Composer empty; instances only aiwr-dl (TERMINATED); disks only the disk of aiwr-dl.
- Pre-checks: regional CPUS limit 32 usage 0, N2_CPUS 32 usage 0, IN_USE_ADDRESSES limit 4, global CPUS_ALL_REGIONS limit 12 usage 0 (the binding quota). raw/10-K/2025/ holds 6,431 objects. Images spark-parse v2 (built 2026-11-10) and v1 exist.
- Run 1 (4 slots, 2 executors x 2 cores, 3g, 2 n2-standard-4 nodes), all 6,431 files, started 18:27:30, submit returned 18:39:23 (wall 713 s). RESULT files=6431 errors=0 sentences=39818
  by_section={'MD&A': 3039, 'Risk Factors': 23876, 'Business': 12903} total_chars=2330372477 elapsed_s=654.5.
- Diagnostic run (57 filings under the bucket prefix 2025/, 4 slots), 18:54:46 to 18:55:36 (wall 50 s): files=57 errors=0 sentences=391 by_section={'MD&A': 18, 'Risk Factors': 264, 'Business': 109} total_chars=21386857 elapsed_s=30.8, identical to the laptop reference.
- Run 2 (8 slots, 8 executors x 1 core, 1500m, 3 nodes), 19:24:26 to 19:35:16 (wall 650 s). RESULT identical to run 1 including total_chars=2330372477, elapsed_s=608.9.

Comparison (n = 1 each):

| Setup | Task slots | vCPU | elapsed_s | Submit wall time | RESULT matches the single machine? | Tag |
|---|---|---|---|---|---|---|
| One VM n2-standard-8, local_parse.py, Cloud Storage mode | 4 procs | 8 | 449.3 | n/a | reference | M |
| One VM n2-standard-8 | 8 procs | 8 | 296.9 | n/a | identical to the 4-proc run | M |
| GKE, 2 x n2-standard-4, 2 executors x 2 cores x 3g | 4 | 8 | 654.5 | 713 s | files, errors, sentences, by_section equal; total_chars +485 | M, n = 1 |
| GKE, 3 x n2-standard-4, 8 executors x 1 core x 1500m | 8 | 12 | 608.9 | 650 s | identical to the cluster 4-slot run | M, n = 1 |
| GKE, same 4-slot setup, 57 filings (diagnostic) | 4 | 8 | 30.8 | 50 s | exact match to the laptop reference (391 sentences, total_chars 21,386,857) | M, n = 1 |

- Difference to the single machine: total_chars is 485 higher on the cluster (2330372477 versus 2330371992, about 0.00002 percent, E); files, errors, sentences and by_section are identical. The 57-file run matches exactly, so the cluster image behaves like the laptop; the difference lies in other files and is NOT localized (the single-machine per-file output was lost with the VM). By the plan's rule a difference means the timing does not count strictly; it is reported with this caveat.
- Arithmetic (E): cluster 4 slots 654.5 s versus single 449.3 s is about 1.46 times as long; cluster 8 slots 608.9 s versus single 296.9 s is about 2.05 times as long; cluster 8 versus 4 slots is only about 7.5 percent faster (654.5 / 608.9 = 1.075), while the single machine went about 1.51 times faster from 4 to 8 procs. Start-up (wall minus elapsed_s, E): about 58 s in run 1, about 41 s in run 2, 19 s for the 57 files.
- Causes of the slowness at equal slots and of the weak 4 to 8 gain are not diagnosed. Candidates, all assumptions: only 16 partitions with stragglers, the way Cloud Storage is read, 1-core executors.
- Cost estimate (E): about 0.9 to 1.3 USD at list prices for about 1.8 h (see docs/CLUSTER_RUN_PLAN.md section 6); to be replaced by the Billing figure.
- Incidents: Cloud Shell credentials expired during the run ("no active account"), fixed with gcloud auth login; SPARK_HOME was empty in the new Cloud Shell session and was set to the existing spark-3.5.9-bin-hadoop3 folder; Cloud Shell was already inside tmux. Logs are in the bucket under out/cluster_half/s4_logs/ and s8_logs/; outputs under out/cluster_half/s4, s8 and c57 (placeholders for the bucket, never the real name).
- What the numbers do not show: each cell is one run (n = 1), so there is no spread; the setups differ in more than slots (cluster start-up, network path, partition balance, output location, executor shape, and 12 vCPU against 8 for the 8-slot rows); only one year of 10-Ks was parsed and only the parse step was timed. They do not show how the cluster behaves at the 361,691-filing floor, and they do not support a claim that the cluster is faster; here it was slower at equal slots.
- Open: cause of the 485-character difference (needs per-file stats from a single-machine run; do it when aiwr-dl is started for phases 4 and 5); why 8 slots are only 7.5 percent faster than 4 (not diagnosed).

## 2026-11-17 Gold subset: pre-registration
Written before the owner labeled anything. No model output, no label value and no class count was read to build the sheet.
- Why: about 190 of the 256 labels come from AI labelers (the notes column marks claude_only and two_ai_agree; E, from the provenance tags), so an LLM score mostly measures agreement with AI labels. The gold subset, labeled by the owner alone, is the independence test. n is small (54, M), so the intervals will be wide.
- Selection rule (fixed in src/classify/gold_select.py): pool = the evaluation sentences of src/classify/eval_harness.py whose section is Business or MD&A. Excluded: few-shot example ids 1, 2, 3, 4, 6, 7; exposed ids 44, 46, 147, 230; and every sentence whose current label may come from the owner, meaning source=human_adjudicated in the notes column, plus all ids in the blind round (docs/labels/blind_agreement_ids21-50.csv) and in the adjudication log (docs/labels/adjudications.csv). The last group is a conservative choice: the label file does not say whose label a row finally carries after adjudication.
  Sample n = min(54, pool size) with random.Random(20261117), then shuffled with the same generator; stop if the pool is below 50. No stratification by label or by any model output.
- Counts (M): section pool 114; excluded 0 (few-shot ids), 2 (exposed ids), 37 (owner label possible); pool after exclusions 75; selected 54, which is 72 percent of the pool (E, arithmetic), so the sample is close to the whole pool and is not a random draw from a large population. The section pool of 114 differs from the n = 102 of the hard question in docs/results/baselines.md because that question keeps only concrete and vague rows; this rule uses the section only, so the selection does not depend on label values.
- Presentation: the sheet shows the section and the full sentence exactly as stored in docs/labels/labels_lawrence.csv (the same text the labelers saw, without company name or year), with empty columns label and note. gold_id is a new shuffled index unrelated to the evaluation ids. Files (git-ignored): data/gold/gold_sheet.csv (the owner opens it) and data/gold/gold_key.csv (the owner must not open it). sha256 of the sheet: df7af1dd4ea27fc0c8f772481cbe2157c33fdf2cfc470d5a0b6fdae2b348708a; of the key: 47559c9915efeb829b49e1d30824a1e526568bccd2dadf5f16ef9597a51e29c4. The commit hash of the selection script is recorded here after the owner commits: (pending).
- Labeling protocol: the owner labels by guideline v0.5 only, does not look at existing labels or any model result, and asks no AI. Expected time about 1 hour (A).
- Comparisons after labeling (script to be written in a later step; not tuned afterwards): (1) accuracy and Cohen's kappa between owner labels and existing labels; (2) Gemini (gemini-3.5-flash-lite) macro-F1 against owner labels versus against existing labels on the same sentences, and the same for model B (out-of-fold predictions); (3) cluster bootstrap by cik for intervals.
- Interpretation rule (A, assumed): if Gemini macro-F1 against owner labels is more than 10 points below its macro-F1 against existing labels on the same sentences, the report states that 88.9 mostly reflects agreement with AI labels and is not an independent accuracy. Otherwise the report says there is no clear sign of circularity, with the small-n caveat. The numbers are reported in both cases.
- Fallback: if Gemini drops by more than 10 points, full-scale classification uses model B, or both are reported side by side, and the circularity caveat stays in the report.
- Limits: the owner is the same person who adjudicated other rows and set the guideline, so the gold labels are independent of the AI labelers but not of the owner's own earlier decisions; 54 sentences from one section group cannot support a claim about the Risk Factors rows. Every number above is M unless marked E or A.

## 2026-11-17 10-K floor parse, 2022 to 2026, on one VM
All times UTC, 2026-11-17; M measured unless marked E (estimate or arithmetic) or A (assumed).
- VM aiwr-dl: machine type changed from e2-standard-2 to n2-standard-8 at 21:08:41, started 21:11:58, stopped 21:59:04 (47 min 6 s = 0.785 h, E arithmetic). The type stays n2-standard-8; a stopped VM costs only its 20 GB pd-standard disk. Cost about 0.31 USD plus the disk (E: 0.785 h x about 0.39 USD per hour, list price not re-checked); to be replaced by the Billing figure. The whole session took 47 min against the plan of 60 to 90 min.
- Code reached the VM through the bucket folder code/ (local_parse.py 5,590 bytes, parse_lib.py 2,537 bytes, uploaded 21:10 to 21:11); commit 5acb244 is the code version. Command per year: python local_parse.py --bucket <BUCKET> --year Y --procs 8 (8 vCPU, 8 processes).
- Object counts per year under raw/10-K/ (checked 21:14): 2022 7,538; 2023 7,118; 2024 6,631; 2025 6,431; 2026 6,177; total 33,895.
- Reproduction check, 2025 first: the RESULT line is identical to the earlier single-machine run in every field except elapsed_s (311.0 s versus 296.9 s, about 5 percent slower, E): files=6431 errors=0 sentences=39818 by_section Business 12903, MD&A 3039, Risk Factors 23876, total_chars=2330371992.

Per-year results (errors 0 everywhere, M; the last column group and the total row are arithmetic, E):

| Year | Files | Errors | Sentences | Business | MD&A | Risk Factors | total_chars | elapsed_s | Sentences per filing (E) | Risk Factors share (E) |
|---|---|---|---|---|---|---|---|---|---|---|
| 2022 | 7,538 | 0 | 8,120 | 5,589 | 1,122 | 1,409 | 2,608,884,206 | 351.3 | 1.08 | 17% |
| 2023 | 7,118 | 0 | 9,945 | 6,215 | 1,251 | 2,479 | 2,491,659,539 | 337.8 | 1.40 | 25% |
| 2024 | 6,631 | 0 | 23,413 | 9,036 | 2,151 | 12,226 | 2,372,819,145 | 304.0 | 3.53 | 52% |
| 2025 | 6,431 | 0 | 39,818 | 12,903 | 3,039 | 23,876 | 2,330,371,992 | 311.0 | 6.19 | 60% |
| 2026 (partial year) | 6,177 | 0 | 64,118 | 18,470 | 4,675 | 40,973 | 2,269,234,425 | 299.3 | 10.38 | 64% |
| Total (E, arithmetic) | 33,895 | 0 | 145,414 | 52,213 | 12,238 | 80,963 | 12,072,969,307 | 1,603.4 | | |

- Totals: files 33,895 (M, the grep sum equals the bucket counts); errors 0; sentences 145,414 (E); total_chars 12,072,969,307 (E); elapsed_s sum 1,603.4 (about 26.7 min, E); about 21.1 files per second (E).
- Outputs in the bucket: out/parse10k/<year>/ with result.txt, stats.parquet and sentences.parquet for each of the five years (15 files, 16.5 MiB), plus out/parse10k/run10k.log and results10k.txt; the five result.txt objects were confirmed. Bucket name: <BUCKET>.
- Observation (A, not a finding): sentences per filing rise from 1.08 (2022) to 1.40, 3.53, 6.19 and 10.38 (2026) (E) and the Risk Factors share from 17 to 25, 52, 60 and 64 percent (E), while total characters stay similar. Possible causes (assumptions): real growth of AI mentions, or keyword-rule effects (for example the pattern \bLLMs?\b also matches the law degree). A manual sample of 2022 sentences is needed before any interpretation. 2026 is a partial year (filings so far).
- Gate 3: the 10-K part of the floor (33,895 of 361,691 filings) is now parsed at scale in 26.7 min on one machine (M for the times); the 8-K part (327,796 filings, 329 shards) is NOT parsed. Gate 3 is not judged; the owner decides with criteria, evidence and fallback, and the role of the 8-K is open. [Superseded 2026-11-18: Gate 3 passed, see "2026-11-18 Gate 3 decision: passed".]
- Incidents (no account name is recorded in the repository): (1) the shell on the VM was used to run stop and list commands; they failed with 403 because the VM service account has no such permission (harmless; stopping must be done in Cloud Shell or the Console); (2) Cloud Shell credentials had expired ("no active account"); (3) gcloud auth login with a Google account that does not own the project gave 403 on every command; fixed with gcloud auth list and gcloud config set account to the project-owner account; the VM ran about 7 minutes longer than needed because of this (E).
- Open: sample check of the 2022 sentences before any reading of the trend; cause of the +485 total_chars difference (join the per-file stats of out/parse10k/2025 with the cluster stats on accession); the earlier rough figure of about 200,000 AI sentences for the whole corpus (FACTS.md) is not revised here, since the 8-K part is not parsed.

## 2026-11-17 Cause of the 485-character difference
- Finding (M): the +485 total_chars difference between the single-machine run and the cluster half (6,431 filings of 2025) comes from the lxml and libxml2 versions. Joined on accession, the per-file stats show: the same 6,431 accessions; errors 0 on both sides; ai_1, ai_1a, ai_7 and len_7 identical in all files (so the AI sentence counts are identical in all 6,431 files); len_1 differs in 1 file (-2); len_1a in 2 files (-4 in total); total_chars differs in 17 files (0.26 percent of files; deltas from -24 to +210; 7 negative, 10 positive; sum +485).
- Rerun of parse_lib.html_to_text on 8 of the 17 files in two environments (M): lxml 4.8.0 with libxml2 2.9.12 reproduces the cluster total_chars in all 8; lxml 6.1.3 with libxml2 2.14.6 reproduces the single-machine total_chars in all 8.

| accession | single machine | cluster | lxml 4.8.0 (libxml2 2.9.12) | lxml 6.1.3 (libxml2 2.14.6) |
|---|---|---|---|---|
| 0001104659-25-023407 | 15037 | 15043 | 15043 | 15037 |
| 0001104659-25-023409 | 15022 | 15046 | 15046 | 15022 |
| 0001104659-25-023411 | 15070 | 15094 | 15094 | 15070 |
| 0001104659-25-029616 | 16403 | 16423 | 16423 | 16403 |
| 0001712543-25-000056 | 153367 | 153577 | 153577 | 153367 |
| 0000950170-25-034279 | 272635 | 272633 | 272633 | 272635 |
| 0000950170-25-017122 | 435203 | 435201 | 435201 | 435203 |
| 0001104659-25-025600 | 313911 | 314063 | 314063 | 313911 |

- Mechanism seen in the text (M): the old libxml2 leaves some entities undecoded (for example "&filig;led" and "e&fflig;ectiveness" instead of the ligature characters, and a missing dagger after "10.18"); the new one decodes them.
- Cause in the build (M for the Dockerfile, A for the VM): spark/Dockerfile installed the system package python3-lxml (older), while the VM used pip install lxml (the latest at the time; the exact VM version was not logged, A).
- Decision (owner agreed 2026-11-17): rebuild the image as v3 with lxml pinned by pip (lxml==6.1.3, A: assumed to reproduce the single-machine numbers) and log library versions in every run (ENV line in local_parse.py and shard_parse.py; driver and executor values in the Spark jobs). html_to_text and the RESULT line format are unchanged. The Spark jobs' ENV code is not run locally (pyspark is not installed here), only syntax-checked (M).
- Not known (A): the other 9 differing files were not tested (assumed the same cause); the cluster's libxml2 version was not logged (assumed the apt version of the image); the exact lxml version of the VM; whether v3 reproduces the single-machine numbers on all 6,431 files (to be verified on the 57 dev files and the 17 differing accessions before the full Spark pass).
- Side finding (A, not acted on): ligature characters are not matched by the keyword rules in either version, so a keyword written with a ligature would be missed. Unicode NFKC normalization could help but would change the baselines and needs re-baselining. Listed in STATUS Next.

## 2026-11-18 Image v3 built and verified; full-pass decision
- Image spark-parse:v3 was built with Cloud Build on 2026-11-18 UTC (M): duration 1 min 5 s, digest sha256:7079c23b317bfa6adf5a4245a3a8f45ab48e2b76162731b3a2a4c3e26829fcd3. The base apache/spark:3.5.9 is Ubuntu jammy with python3 3.10.6; pip installed lxml 6.1.3 from the cp310 manylinux wheel (M). Image v2 is kept, not overwritten.
- Verification without a cluster (M): v3 was pulled and run with docker in Cloud Shell on the 17 accessions that differed between the VM and the cluster half. The ENV line printed lxml 6.1.3 libxml2 2.14.6. The length of html_to_text equals the single-machine total_chars for all 17 files (435203, 248238, 600632, 272635, 572361, 797988, 15037, 15022, 15070, 15061, 15032, 15057, 313911, 16403, 323486, 251533, 153367, in the order of the accessions of the entry "2026-11-17 Cause of the 485-character difference" where listed there, otherwise by accession number). So the cause of the 485-character difference is fixed in v3 for these 17 files.
- Not yet done (A): the Spark jobs themselves, the ENV lines inside them and the 8-K shard job have not run on a cluster; v3 has not been run on all 6,431 files of 2025 (the plan does that first, with a per-file comparison against the single machine).
- Instructor feedback on the proposal (2026-11-01, recorded 2026-11-18): make the batch Spark pass over the full corpus the main proof of scale, and use the live stream to show the pipeline staying current. This resolves the open question of the 8-K memo (is a Spark pass required?): yes.
- Decision (owner, 2026-11-18): Gate 3 is met by a Spark pass over the whole floor (33,895 10-Ks and 327,796 8-Ks), with the single-machine results as the reference; no LLM at full scale (classification uses the simple model). Gate 3 is still not judged until the pass has run and been checked. The role of the 8-K sentences (outcome events or AI text) stays open and is independent of this decision. [Superseded 2026-11-18: Gate 3 passed, see "2026-11-18 Gate 3 decision: passed".]
- Reference gap (M): a single-machine reference exists for all 33,895 10-Ks (out/parse10k/<year>/) but only for 2 of the 329 8-K shards; for the 8-K part the evidence will be check B (those 2 shards) plus the counts of the download (327,796 filings, 0 failed).
- Tools prepared (no cloud, nothing run): docs/FULL_PASS_RUN_PLAN.md (step by step run sheet: pre-checks, 3-node cluster, check A on the 57 dev files, check B on the 2 local 8-K shards, one submit per 10-K year with 2025 first, the 8-K pass, teardown, expected time and cost marked E) and src/analysis/compare_stats.py (joins two per-file stats tables on accession; exit code 1 on any difference; tests/test_compare_stats.py, synthetic data).
- Read-only analysis of the jobs (M, code reading): spark/parse_job.py writes stats with the nine STAT_COLS only (no key and no n_sentences; the single-machine files have those two extra columns); the compare script joins on accession and lists columns on one side only without counting them as a difference. Output layout: <output_dir>/stats and <output_dir>/sentences. The job uses 16 partitions (unchanged; the RUNBOOK note to raise it before the full corpus is not acted on, since 16 partitions on 8 slots gave 2 waves in the cluster half and the plan keeps that setting for comparability, A). spark/parse_shards_job.py takes <shard_glob> <output_dir>, writes <output_dir>/filings and <output_dir>/sentences and prints one RESULT line; the partitions follow Spark's file splitting (A: about 30 to 40 partitions for 329 shards at default settings, untested), and memory use of 1500m executors on whole-document rows is unknown (stop rule in the plan). No code was changed.

## 2026-11-18 Scripted, resumable full pass
- Reason: a full pass takes about 1.7 to 2.2 h (E, docs/FULL_PASS_RUN_PLAN.md section 9), and Cloud Shell may discard its VM after 40 to 60 minutes of inactivity (A: two Google pages differ; only $HOME persists, tmux, the kubectl proxy, variables and /tmp are lost). The Spark jobs and their bucket outputs survive such a loss, so the pass is run by a script that can be started again.
- Decision: ops/fullpass.sh (subcommands preflight, create, check-a, check-b, tenk, eightk, compare, teardown, status, all). A step is skipped when summary_<step>.txt exists in the bucket (written only after verification); submits use waitAppCompletion=false and the script polls the driver pod, so a restarted script attaches to a running job; no automatic retry; a mismatch exits 2 and tears the cluster down unless KEEP_CLUSTER=1; lost credentials exit 3 without a teardown attempt; 3 hours from the stored creation time exit 4. Expected numbers sit in one block at the top and equal the plan.
- src/analysis/check_result.py compares a RESULT line with expected numbers (ignores elapsed_s and key order, accepts both quoted forms of by_section; exit 0 or 1); tests/test_check_result.py (synthetic input, 7 tests).
- What was tested (M): bash -n; a reviewed dry run; stub-based runs of the real code path (good run, rerun, mismatch, no account, KEEP_CLUSTER, time limit, failed pod, 2025 gate). shellcheck was not installed. What was not tested (A): any real gcloud, kubectl or Spark call, the behaviour of `waitAppCompletion=false` in this setup, `gcloud storage` copy semantics for directories, the 8-K job.
- The manual plan (sections 0 to 10) is kept as it is; section 11 describes the script, the resume and the credential case.

## 2026-11-18 fullpass.sh hardening
- Added wait limits to ops/fullpass.sh (M, code and stub tests): a driver pod Pending or without a phase for more than 600 s, or one wait longer than 2,700 s, ends the step with exit 2 and the teardown (overridable by environment for tests); `create` on an existing cluster without a stored creation time now reads the cluster's createTime (warning and "now" if unreadable). The stub test suite is now in the repo (tests/test_fullpass_stubs.sh, 15 checks). Output write mode of the Spark jobs: overwrite in all four writes (M, read from the code), so a rerun replaces earlier partial output (A for the GCS connector detail). Still not run against real gcloud, kubectl or Spark (A).

## 2026-11-17 Full pass postponed to 2026-11-18
- The owner postponed the full Spark pass to 2026-11-18. No cloud resources exist, so nothing bills overnight (M: the preflight in Cloud Shell on 2026-11-18 UTC listed 0 clusters and 0 Composer environments, and aiwr-dl was TERMINATED; only the disk of aiwr-dl and the bucket are billed). Plan: run in stages (create, check-a and check-b with KEEP_CLUSTER=1, then tenk, eightk, teardown); about 2 to 2.5 h and 1.0 to 1.5 USD (E), cap 2.1 USD.

## 2026-11-18 Full Spark pass over the corpus floor
All M unless marked E (estimate or arithmetic) or A (assumed). Run on 2026-11-18 UTC with image v3 (lxml 6.1.3, libxml2 2.14.6), 3 x n2-standard-4, 8 slots; steps and numbers: docs/FULL_PASS_RUN_PLAN.md section 10.
- Checks: A (57 dev files) and B (2 local 8-K shards) matched the expected values (files 57, sentences 391, total_chars 21,386,857, 37.6 s; shards 2, filings 2,000, ai_sentences 6, total_chars 11,331,767, 23.8 s). ENV lines were lxml 6.1.3 libxml2 2.14.6 on the driver and on the executors in every step.
- 10-K: all five years (33,895 files, 145,414 sentences, total_chars 12,072,969,307, errors 0) equal the single-machine run of 2026-11-17, and the per-file comparison is IDENTICAL for all five years (6,431, 7,538, 7,118, 6,631 and 6,177 rows). The +485 total_chars difference of the cluster half is gone with v3 (M for 2025, per file IDENTICAL). Spark elapsed_s: 2022 493.8, 2024 428.6, 2025 445.6, 2026 434.2; 2023 was not recorded here (read it from summary_10k_2023.txt in the bucket log folder later).
- Timing observation (E, ratios of single runs, n = 1 each): the Spark elapsed times are about 1.41, 1.41, 1.43 and 1.45 times the single-machine 8-process times of the same years (351.3, 304.0, 311.0, 299.3 s), so the cluster is again slower than one machine on this parse step. The 2025 run (445.6 s) is faster than the cluster half of 2026-11-17 (608.9 s at 8 slots, v2), about 1.37 times (E); the cause is not diagnosed (image v3 against v2, a pip lxml wheel against the apt package, cluster state: all A).
- 8-K: 329 shards, 327,796 filings, skipped_non_200 0, errors 0, ai_sentences 7,932, total_chars 1,950,957,520 (mean about 5,952 characters per filing, E), elapsed_s 317.2 (about 5.3 min, E). Observation, not a finding: 7,932 AI sentences is about 6 to 12 times the earlier rough guess of 650 to 1,300 (E, drawn from two shards of 2022 to early 2023) and about 24 per 1,000 filings against 3 per 1,000 in those two shards (E). The sentences were not sampled, so false positives (the law degree pattern, executive biographies, boilerplate) are not excluded; the role of the 8-K sentences stays open.
- Limits: there is no full single-machine 8-K reference (only 2 of 329 shards were parsed locally), so the 8-K evidence is check B plus the download counts (327,796 filings, 0 failed); 2026 is a partial year; one run per step (n = 1), no spread.
- Cost and operations (E): the cluster existed about 3.5 h in total, about 1.7 h of it idle, about 1.75 to 2.45 USD at list prices (E); the real figure comes from the Billing report a day later. Incidents: Cloud Shell credentials expired once before `create` (nothing was created); Cloud Shell was recycled after the 8-K step, so nothing enforced the 3-hour limit; teardown verified at 23:28 UTC (0 clusters, 0 forwarding rules, 0 addresses, 0 Composer environments, aiwr-dl TERMINATED, only its disk).
- Gate 3: evidence complete at the time of writing; the owner then decided that Gate 3 is passed (next entry).

## 2026-11-18 Gate 3 decision: passed
- Decision (owner, 2026-11-18): Gate 3 (corpus floor) is PASSED, with the three limits below attached.
- Criterion (docs/PROJECT_BRIEF.md, Gate 3): a full-scale run covers at least filing years 2022 to 2026 (361,691 filings, about 112 GB).
- Evidence (M): 33,895 10-Ks and 327,796 8-Ks were processed by Spark with errors 0 (docs/FULL_PASS_RUN_PLAN.md section 10, decisions.md 2026-11-18 "Full Spark pass over the corpus floor"). The 10-K per-file comparison against the single machine is IDENTICAL for all five years. The 8-K filing count equals the download record (327,796), and the two shards checked in check B match the local result.
- Limits to carry into the report: (a) there is no full single-machine 8-K reference, so 8-K correctness beyond the two shards is assumed (A), not proven; (b) 2026 is a partial year; (c) the 8-K AI sentences (7,932) and the 2022 10-K sentences have not been sampled, so passing Gate 3 says nothing about how accurate the sentence selection is (sampling is a Next item).
- Fallback (never to cut below the corpus floor): not needed.

## 2026-11-19 Gold labels frozen
- Mechanical check (M) of the owner's labeled gold sheet (data/gold/gold_sheet.csv, git-ignored) with src/classify/gold_check.py (tests/test_gold_check.py, synthetic data). The script reads only the columns gold_id, label and note, never the sentence text and never the key file, and does not modify the sheet. Result: GOLD CHECK PASS: 54 rows (the pre-registered size), ids unique, no blank labels, no wrong case, no leading or trailing spaces, no value outside concrete, vague, risk, not_ai.
- sha256 of the labeled sheet (M): c2046f6deef2e8a565bcae477e7d2e65c60f53c0b0a982c26c2f485e37bb25f0. The earlier blank-sheet hash df7af1dd... (entry of the gold selection) is superseded as the file's current hash; it remains the hash of the sheet as handed out.
- Label counts (M): concrete 32, vague 13, risk 7, not_ai 2. Notes containing "unsure": 0. Notes starting with "changed from": 0. The not_ai and risk groups are very small, so per-class results on this sheet will be too noisy to conclude anything (observation).
- Frozen before any comparison with other labels; later analysis does not edit these labels.
- Not done (A): no comparison of any kind; the check says nothing about which label is right. The sheet stays untracked, so the hash is the only record of its content in the repository.

## 2026-11-19 Billing report read
- Source (M for the printed numbers): the Billing Reports page, read by the owner on 2026-11-19 at 8:39 local time (screenshot). Cost 2026-11-01 to 2026-11-19 for the whole shared project: total 7.80 USD; Compute Engine 7.15; Kubernetes Engine 0.64. Free-trial credit remaining: 249.82 of 300 USD.
- Credit used since the last read (E, arithmetic): 253.58 (2026-11-16) minus 249.82 is about 3.76 USD in three days.
- Daily bars (A, read by eye, not printed numbers; billing days use Pacific time): about 1.3 USD on 2026-11-17 and about 2.5 USD on 2026-11-18. The full-pass cluster ran about 3.5 h including about 1.7 h idle (E), so about 2.5 USD sits at the top of the earlier estimate of 1.75 to 2.45 USD (E). The estimate was slightly low or the bar includes other charges of that day; this cannot be separated.
- Kubernetes Engine 0.64 USD over about 5.3 cluster hours (about 1.8 h cluster half plus about 3.5 h full pass, E) is about 0.12 USD per hour (E).
- Caution: the total of 7.80 is not comparable with the 19.68 of the 2026-11-16 read; the date range or filter of the view may differ (A, not checked). Only the credit figures are compared across reads.
- Limit: Billing does not split Compute Engine by VM or by run, so per-run costs (10-K VM session, cluster half, full pass) stay E or A. Exact per-day figures would need the Cost table grouped by day or the CSV export (open, optional).
- Docs updated: docs/FACTS.md cost rows, docs/STATUS.md (Next item 2 reduced to the 2023 elapsed_s read; credit figure; last-updated date unchanged at 2026-11-19).

## 2026-11-19 Gold comparison: pre-registration of details
Written before any comparison. It adds details to the pre-registration of 2026-11-17 (commit a309c68, "Comparisons after labeling" and "Interpretation rule") and changes none of its rules. The owner labels are frozen (sha256 in "2026-11-19 Gold labels frozen") and are never edited after this comparison. No API or cloud call is made: Gemini outputs come from the local cache (data/llm_cache) of the single run of gemini-3.5-flash-lite on the 234 evaluation sentences.
- (a) Comparisons. (1) Owner labels against the existing labels: accuracy and Cohen's kappa, on four classes (concrete, vague, risk, not_ai; n = 54) and on three classes (n = 52: the two rows the owner labeled not_ai are removed, because Gemini and model B cannot output not_ai). The evaluation set keeps three classes by construction, so the existing labels contain no not_ai. (2) Macro-F1 (and accuracy) of Gemini and of model B against the owner labels versus against the existing labels, on the same 52 sentences, three classes.
- (b) Predictions. Model B: the out-of-fold predictions of the existing grouped harness (src/classify/eval_harness.py, 5 folds, seeds 0 to 9, settings of docs/results/baselines.md, nothing tuned); each metric is the median over the 10 seeds, and model B must first reproduce its median macro-F1 of 67.8 on the 234 sentences, otherwise the run stops. Gemini: the single cached run (primary model, prompt and request settings of docs/results/llm_baseline.md); a missing cache entry stops the run. An invalid Gemini output counts as wrong (replaced by a wrong class in the bootstrap), as in the LLM baseline report.
- (c) Intervals. Cluster bootstrap by cik (whole companies resampled with replacement), 2000 resamples, seed 0, 95 percent percentile intervals, for accuracy, kappa and macro-F1. For model B the interval comes from the seed 0 predictions only (as in docs/results/baselines.md), so its point value can differ from the median over seeds. For the key quantity of rule (d), the difference "against existing minus against owner" in Gemini macro-F1, the interval comes from the same resamples (report only; the rule itself uses the point values).
- (d) Interpretation rule A as registered on 2026-11-17, applied to the n = 52 numbers: if Gemini macro-F1 against the owner labels is more than 10 points below its macro-F1 against the existing labels on the same 52 sentences, the report states that the 88.9 mostly reflects agreement with AI labels and is not an independent accuracy. Otherwise it says there is no clear sign of circularity, with the small-n caveat. Both sets of numbers are reported either way.
- (e) Limits. With n = 52 from few companies and 7 or fewer risk rows (the owner counts: risk 7, not_ai 2) the intervals will be wide and the results are indicative only. Per-class numbers are shown but not interpreted.
- (f) Appendix, report only: the number of disagreements between the owner and the existing labels by class pair (n = 54), with the gold_ids of the disagreeing rows. No sentence text is printed or written. The sheet is joined to the key by gold_id, then to the evaluation set by eval_id; a key row whose eval_id is not among the 234 evaluation sentences stops the run. The script also stops if the sheet fails the format check or its sha256 differs from the frozen value.

## 2026-11-19 Gold comparison: results
All M unless marked E (arithmetic). Computed exactly as pre-registered (entry above; code src/classify/gold_compare.py, tests/test_gold_compare.py, full tables docs/results/gold_compare.md). n = 54 (32 concrete, 13 vague, 7 risk, 2 not_ai by the owner); three-class comparisons n = 52 from 38 companies. No API call; Gemini from the cache (0 invalid outputs in these rows); model B reproduced its 67.8 first.
- Owner against existing labels: four classes accuracy 77.8 [68.4 to 87.7], kappa 61.9 [45.2 to 77.0]; three classes accuracy 80.8 [70.9 to 90.2], kappa 66.1 [48.4 to 81.7]. 12 of 54 rows differ; the largest pair is existing vague, owner concrete (5 rows).
- Gemini macro-F1 on the 52 sentences: 90.5 against the existing labels, 85.5 against the owner labels; difference +4.9 points (E), bootstrap interval of the difference -9.9 to +19.4. Accuracy 90.4 versus 86.5.
- Model B (median over 10 seeds) on the same 52: macro-F1 58.9 against the existing labels, 46.6 against the owner labels; difference +12.3 (E), interval +1.4 to +28.7 (seed 0 predictions). Model B is far below its 67.8 on all 234 because these rows are Business and MD&A only (the harder question).
- Rule (d): the drop for Gemini is 4.9 points, below the 10-point threshold, so the report states no clear sign of circularity. This is weak evidence: the interval of the drop runs from about -10 to +19 points, so a drop above 10 is not excluded; n is small and the owner is not independent of the guideline (limits of 2026-11-17 apply). Gemini still clearly beats model B against the owner labels (85.5 versus 46.6).
- The owner labels were not edited.

## 2026-11-19 Correction: Spark time of 10-K 2023 and the ratio to the single machine
- Corrects the entry 2026-11-18 "Full Spark pass over the corpus floor", which gave 2022, 2024, 2025 and 2026 only and the ratio "about 1.41 to 1.45 times". That entry is left as written.
- Spark 10-K 2023 (M, from the bucket log): files 7118, errors 0, sentences 9945, total_chars 2491659539, elapsed_s 589.7, pod start 2026-11-18T20:56:33Z, end 21:06:48Z; equal to the single-machine result of 2026-11-17.
- Ratio of Spark elapsed_s to single-machine elapsed_s of the same year (E, arithmetic, n = 1 each): 2022 493.8/351.3 = 1.41; 2023 589.7/337.8 = 1.75; 2024 428.6/304.0 = 1.41; 2025 445.6/311.0 = 1.43; 2026 434.2/299.3 = 1.45. All five years: 2,391.9 s (about 39.9 min) versus 1,603.4 s, about 1.49 (E).
- Observation: 2023 is the slowest year relative to the single machine. Cause unknown (A: a slow node or executor, or a file-size effect). Single runs, so no conclusion about a real difference.
- Docs updated: FACTS.md (10-K pass row, ratio row), FULL_PASS_RUN_PLAN.md section 10 table (2023 time filled in), STATUS.md (ratio sentence, Next item removed and renumbered).

## 2026-11-19 Gold comparison: model E (post-hoc extra)
Added after seeing the results for Gemini and model B; not pre-registered, report only. It changes no pre-registered number, text or decision. Method as for model B: model E (MiniLM embeddings plus logistic regression, settings of docs/results/embeddings.md, cached embeddings, no download, no API call) out-of-fold from the grouped 5-fold CV by cik, median over seeds 0 to 9, on the 52 three-class gold sentences; cik bootstrap from the seed 0 predictions (2000 resamples, seed 0). Model E reproduced its median macro-F1 of 70.3 on the 234 sentences first. Code: src/classify/gold_compare.py --model-e; table in docs/results/gold_compare.md section "Post-hoc: model E".
- Macro-F1 (M): 56.7 against the owner labels, 69.3 against the existing labels; difference +12.6 points (E, arithmetic), interval of the difference +0.7 to +29.0. Accuracy 57.7 against the owner, 66.3 against the existing labels.
- Reading (A, small n of 52): model E sits between model B (46.6 and 58.9) and Gemini (85.5 and 90.5) on both sets of labels, and it loses about as many points as model B when the reference changes from the existing labels to the owner labels. The 10-point rule applies to Gemini only. Intervals are wide, so no ranking beyond "Gemini is well above both simple models" is supported.

## 2026-11-21 Gemma 4 31B teacher validation: pre-registration
Written before any call to this model. Docs only; no code is changed by this entry (the run-time model id argument is a later step), and no API or cloud call was made.
- Purpose: find a free teacher model for pseudo-labeling a subset of sentences (teacher-student plan). Gemini 3.5 Flash Lite on the free tier allows 500 requests per day (A, forum report; the project's Free tier page shows RPM 15, TPM 250K, RPD 500, M), which is too little to label a large subset. The Gemma 4 31B rows on the same page show RPM 30, TPM 16K, RPD 14.4K (M). With about 2,300 input tokens per request (A, from the token counts of the earlier runs), the token limit allows about 7 requests per minute (E, arithmetic: 16,000 / 2,300), so calls must be spaced at least 9 seconds (E, 60 / 7 = 8.6 s, rounded up).
- Model: Gemma 4 31B through the same Gemini API. The exact model id is NOT written here; the owner reads it from the model list in AI Studio and passes it in at run time (no guessing).
- Prompt: src/classify/prompts/llm_v1.txt, frozen, sha256 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711 (Amendment 4; the file was re-hashed on 2026-11-21 and matches, M). The text is not edited. Only its placement may change if the API rejects a system instruction for this model: the same text then goes first in the user message. A JSON response schema is used only if the API accepts it for this model; otherwise the strict one-word parser is used (the existing --no-schema path). Temperature 0 (may be ignored), one run per sentence, an invalid output is retried once and then counts as wrong (as for Gemini).
- Data: the 234 evaluation sentences (src/classify/eval_harness.py), and the 52 three-class gold sentences (the two not_ai rows removed), compared against the frozen owner labels (sha256 in "2026-11-19 Gold labels frozen") with the existing gold_compare procedure (src/classify/gold_compare.py: cik bootstrap, 2000 resamples, seed 0, invalid counted as wrong). The gold sentences are rows of the 234 (M, join check of 2026-11-19), so no extra requests are needed for them: at most 234 requests plus retries (about 35 minutes at 9 s per call, E), and the format check below.
- Order of work: (1) a small format check with --measure on a few dev sentences (ids 1 to 20 minus the prompt examples) to find out whether a system instruction and the JSON schema work for this model; any change of placement or schema use is recorded here before the next step. (2) Only then the 234 sentences. No result on the 234 sentences is looked at before this rule is committed. The dev sentences are not part of the 234 and their results do not enter the rule.
- Rule, fixed before any call. Gemma 4 31B is ACCEPTED as a teacher only if ALL hold: (a) macro-F1 on the 234 sentences is at least 80.0 (Gemini 3.5 Flash Lite: 88.9); (b) invalid outputs are at most 2 percent of the 234, meaning at most 4 (2 percent is 4.68); (c) macro-F1 against the owner's gold labels on the 52 sentences is at least 70.0 (Gemini: 85.5). Otherwise NOT ACCEPTED. This is a decision rule, not a significance test; with n = 52 the interval is wide and is reported next to the point value, and the verdict uses the point values.
- Fallback if NOT ACCEPTED: use Gemini 3.5 Flash Lite on the free tier with one key (about 500 requests per day, A), or the owner decides about a small prepaid amount (to be recorded in decisions.md then, with a cost estimate first).
- Limits: the free tier may use prompts to improve Google products (the data are public SEC sentences and the guideline); Gemma is an open-weight model and may behave differently from Gemini, so the prompt, written and tuned for Gemini on ids 1 to 20, may not suit it; the owner labels come from one annotator, and about 190 of the 256 existing labels come from AI labelers (the 234-sentence score mostly measures agreement with them, which is why rule (c) exists); one run (n = 1) per sentence, so there is no spread over runs; the rate limits above are from the Free tier page as read by the owner and may change.

## 2026-11-21 Teacher-student plan: pre-registration of the sampling rule and the student acceptance rule (before any teacher label)
Written before any teacher label exists for the sampled sentences. Docs only; no code change, no API call, no cloud call.
- Gemma 4 31B validation: stopped unfinished by the owner (supersedes the next steps of the entry "2026-11-21 Gemma 4 31B teacher validation: pre-registration"; that entry is left as written). No Gemma result was evaluated: the rule (a) to (c) of that entry was never applied, and the 40 cached Gemma outputs are not used. The owner decided to use Gemini 3.5 Flash Lite on a paid-tier project as the teacher.
- Teacher: Gemini 3.5 Flash Lite with the frozen prompt src/classify/prompts/llm_v1.txt (sha256 0becbdaa05dce14687895eab6a7be7e9e9a97274beb784a95bc5f870d15e6711), one run per sentence, on the owner's paid-tier project (billing set up by the owner; the key is entered with read -s and never written to any file). Cost per sentence 0.000714 USD (M, --measure on 2026-11-21); about 2.1 USD for 3,000 sentences (E, arithmetic: 3,000 x 0.000714 = 2.14). List prices; real cost comes from the Billing report.
- Population: the 145,414 AI sentences of the 10-K floor (Business, MD&A, Risk Factors; filing years 2022 to 2026) from the Parquet outputs under out/parse10k. The 8-K sentences are not included (their role is undecided).
- Exclusions: (1) the 234 evaluation sentences (they contain the 54 gold sentences); (2) exact duplicate sentence texts; (3) sentences with difflib ratio of at least 0.85 to any evaluation sentence (the rule of the Amendment 2 prompt check).
- Sampling, fixed now: random.Random(20261121); 3,000 sentences in two batches of 1,500, same design; batch 2 is drawn after batch 1 from the remaining rows. Per batch: Business 600, MD&A 400, Risk Factors 500. Within each section, equal numbers per filing year as far as the year has enough sentences (otherwise the rest is spread to the other years). At most 3 sentences per filing and at most 15 per company over both batches.
- Student: model E settings (frozen MiniLM embeddings, logistic regression with the settings of docs/results/embeddings.md, text only, no tuning), trained on the teacher labels only. The 234 evaluation sentences are never in the training set.
- Acceptance rule, fixed now. Proposed by the assistant; the owner may change it before any teacher label exists. The student is ACCEPTED only if both hold: (a) macro-F1 on the 234 sentences, three classes, at least 75.0 (model B 67.8, model E 70.3, Gemini 88.9, all M); (b) macro-F1 against the frozen owner gold labels on the 52 three-class sentences at least 65.0 (model B 46.6, model E 56.7, Gemini 85.5, all M). Both are reported after batch 1 (1,500) and after batch 2 (3,000) as a learning curve. The verdict uses batch 2, or batch 1 if the owner stops early (stated then). This is a decision rule, not a significance test; cik bootstrap intervals are reported next to the point values.
- Fallback if NOT ACCEPTED, the owner decides between: (1) a cascade where the student labels everything and only its least confident Business and MD&A sentences (lowest 10 percent, about 6,400, E) go to Gemini (about 4.6 USD, E); (2) more teacher labels; (3) model B. Gemini on all 64,451 Business and MD&A sentences (about 46 USD, E) is not planned.
- Limits: teacher labels come from an AI and inherit its bias (the owner gold labels are the independent check, n = 52, one annotator); the 8-K sentences are not covered; the thresholds are proposals; costs are estimates (E) until the Billing report; the sentence counts per year depend on a parser whose 2022 output has not been sample-checked (STATUS Next item 2), which may skew the year balance.

## 2026-11-22 Teacher batch 1: result of the labeling run
Recorded from the output the owner pasted (M unless marked). Sampling and labeling followed the entry "2026-11-21 Teacher-student plan" (src/classify/teacher_sample.py, src/classify/teacher_label.py). No student was trained on these labels yet, and nothing was compared with the evaluation or gold sentences.
- Size and cost: 1,500 sentences labeled by Gemini 3.5 Flash Lite on the paid tier, frozen prompt, one run per sentence; invalid 0. Tokens: input 3,455,587, output 15,245. Estimated cost 1.0748 USD (E, list prices; the real cost comes from the Billing report). Id file sha256 d1bd4fb9a8108afc93dd78c917ea0f3f40613d2f298deadde7815327c03d35a1.
- Labels: vague 555, concrete 510, risk 435.
- By section (concrete, risk, vague): Business 281, 53, 266; MD&A 188, 19, 193; Risk Factors 41, 363, 96.
- By filing year (concrete, risk, vague): 2022: 118, 65, 117; 2023: 122, 68, 110; 2024: 102, 92, 106; 2025: 93, 108, 99; 2026: 75, 102, 123. Each year has 300 sentences.
- Observation, not a finding: about a third of the AI sentences of the 10-K floor are exact duplicate texts (48,866 of 145,414, E, arithmetic: 33.6 percent). The sample uses distinct texts only (the first copy of each text), so it does not represent how often a text occurs in filings.
- Observation, not a finding: in this sample the concrete share falls from 39 percent (118 of 300) in 2022 to 25 percent (75 of 300) in 2026, and the risk share rises from 22 percent (65 of 300) to 34 percent (102 of 300) (E, arithmetic). Causes unknown (A: a real change in the text, teacher bias, or the sampling, for example the 2022 parser output that has not been sample-checked, STATUS Next item 2). The labels come from an AI; no owner label covers these sentences.
- Code added in the same step (code and stub tests only, nothing run on the real data): src/classify/student.py, tests/test_student.py. It trains the registered student (frozen MiniLM embeddings, logistic regression with the settings of docs/results/embeddings.md, text only, three classes) on the teacher labels of the chosen batches, asserts that no evaluation sentence is in the training set, and reports the 234 sentences, the 52 gold sentences, the agreement with the cached Gemini labels and a learning curve into docs/results/student.md. The acceptance rule of the registration is unchanged: (a) macro-F1 on the 234 at least 75.0 and (b) macro-F1 on the 52 gold sentences at least 65.0. A run with batch 1 only is informational; the verdict uses batch 2, or batch 1 if the owner stops early (to be stated then).

## 2026-11-22 Student encoder comparison: pre-registration
Written before any candidate encoder is loaded or run. Docs only; no code, no model download, no API call, no result computed.
- Question: does a stronger frozen sentence encoder lift the student (logistic regression with the settings of docs/results/embeddings.md, text only, three classes, trained on the 1,500 batch 1 teacher labels) on the hard question? Reference, MiniLM student (as reported by the owner from the batch 1 run, M): macro-F1 78.8 on the 234 evaluation sentences and 55.3 on the owner gold labels (52 three-class sentences). Registered rule of the entry "2026-11-21 Teacher-student plan": (a) macro-F1 on the 234 at least 75.0 and (b) macro-F1 on the 52 gold sentences at least 65.0. The MiniLM student already meets (a) and misses (b).
- Candidates, fixed now, no others: (1) sentence-transformers/all-MiniLM-L6-v2 (reference); (2) Alibaba-NLP/gte-modernbert-base; (3) google/embeddinggemma-300m; (4) Qwen/Qwen3-Embedding-0.6B. Reserve, used only if one of (2) to (4) cannot be loaded: BAAI/bge-base-en-v1.5. A candidate that cannot be loaded without trust_remote_code=True is not loaded (trust_remote_code is never enabled) and is recorded as unavailable. A gated model that cannot be downloaded is recorded as unavailable. No Hugging Face token is written to any file.
- Prefixes and instructions: nothing is guessed. The prompt is read from the prompts of the sentence-transformers configuration in the model's own files: the entry named "classification" (any case) is used if it exists. If there is no such entry (for example only "query" and "document", which are retrieval prompts), no prefix is used and the candidate is marked "no prefix" in the report. The prompt text used is recorded in the report (it is not sentence text) and is part of the embedding cache key together with the model id.
- Selection rule: for each loadable candidate, train on batch 1 and compute macro-F1 on the evaluation sentences that are NOT gold sentences, against the existing labels; the point value decides; ties go to the smaller model (fewer parameters, or if unknown the shorter measured encoding time). Gold sentences are the 54 rows of the frozen gold sheet (all are among the 234), so the selection set has 180 sentences, not 182: the card of 2026-11-22 said 182 (234 minus the 52 three-class gold sentences), but the 2 gold sentences the owner labeled not_ai are also gold sentences and are excluded here too, so that no gold sentence takes part in the selection (assistant's choice; the owner may change it before any computation). The owner gold labels are not used for selection.
- Speed rule: encoding time is measured on 1,000 sentences of the sampled pool (the batch 1 sentences) and projected linearly to 145,414 sentences (E). A candidate projected above 3 hours is excluded from the selection and reported with its projection.
- Gold step: only the selected candidate is evaluated on the owner gold labels (52 three-class sentences), exactly once. The result is stored in a file; a rerun is refused unless --force is given with a reason, which is recorded in the file. The verdict follows the registered rule (a) and (b) with point values; cik bootstrap intervals (2,000 resamples, seed 0) are reported.
- Fallback: if the selected candidate fails (b), the cascade plan of the entry "2026-11-21 Teacher-student plan" applies (the student labels everything and its least confident Business and MD&A sentences go to Gemini; the owner decides). This comparison does not change the teacher labels.
- Limits: n = 52 gold sentences, so the interval is about plus or minus 14 points (E, from the earlier gold comparison); one training run per candidate (logistic regression is deterministic, but a different training sample could change the order); the selection set of 180 sentences is also small and its labels come mostly from AI labelers; leaderboard scores were not used as evidence; encoding times depend on the machine and are projections (E).
