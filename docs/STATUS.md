# Status (read this first)

Last updated: 2026-11-17 (Tuesday, CT). Update this file at the end of every session.

## Key dates (US Central time)
- Mon 2026-11-16 23:59: check-in slides due (10 pts). Present in class on Tue 2026-11-17.
- Thu 2026-11-26: Thanksgiving. Fri 2026-12-04: feature freeze. GCP work finished by 2026-12-09.
- Fri 2026-12-11 23:59: final submission (200 pts): GitHub link, README, zip, recording of about 10 minutes.
- The GCP free trial ends 2027-01-01 (credit left $253.58 of $300 on 2026-11-16, M; earlier about $262 on 2026-11-08).

## Where we are (week C of weeks A to G)
Gate 1 (labels): PASS on 2026-11-08. Gate 2 (one small slice, download to stored and queryable): not reached on 2026-11-15 (M); passed on 2026-11-16 after the slice test (M, decisions.md 2026-11-16). Gate 3 (corpus floor): files for the floor are in the bucket; the owner decides the gate with criteria, evidence and fallback; on 2026-11-18 the owner decided that Gate 3 is met by a Spark pass over the whole floor, not yet run (docs/FULL_PASS_RUN_PLAN.md). The criterion in docs/PROJECT_BRIEF.md is "full-scale run covers at least filing years 2022 to 2026 (361,691 filings, about 112 GB)"; the 10-K part (33,895 filings) was parsed at scale on 2026-11-17 in about 26.7 min of parsing on one machine (M for the times, decisions.md 2026-11-17); the 8-K part (327,796 filings, 329 shards) is not parsed; Gate 3 is not judged.

Done
- Sources and counts verified: the SEC full-index and the bulk submissions file agree on distinct filings (docs/FACTS.md).
- Download manifest for 518,505 distinct 10-K and 8-K filings with one URL each, in five phases.
- Phase 1 downloaded: 33,895 10-K main documents (filing years 2022 to 2026, about 97 GB) in Cloud Storage; every manifest row is present.
- Shared parser fixed (source line wraps) with 7 regression tests. Extraction success on operating companies in the dev sample: about 97% for Items 1 and 7, 90% for Item 1A.
- Dev corpus of 469 filings, 1,587 AI sentences, 256 labeled sentences (guideline v0.5, adjudication log), 13 EDA figures.
- Spark on GKE ran a parse job on 57 filings (with the old parser). Image spark-parse:v2 (fixed parser) is built but not yet run on the cluster.
- Single-machine baseline script src/parse/local_parse.py validated locally on 57 filings.
- Single-machine baseline measured on the 6,431 10-Ks of 2025 (n2-standard-8, parser v2, Cloud Storage mode): 4 procs 449.3 s, 8 procs 296.9 s, identical RESULT lines (M, n=1 each). Details in docs/FACTS.md and decisions.md 2026-11-10.
- 8-K download (phases 2 and 3) finished about 2026-11-11 10:46 on the VM clock (E, arithmetic: start 2026-11-10 about 16:27 plus 65,978 s): 327,796 filings ok, 0 failed, 329 shards (87 in phase2, 242 in phase3), 65,978 s (about 18.3 h, E), 4.97 requests per second, HTTP 200 x 327,796 and 503 x 115 (retried, none failed) (M). The corpus floor (33,895 10-K + 327,796 8-K = 361,691 filings) is complete in Cloud Storage (M). Details in docs/FACTS.md and decisions.md 2026-11-11.
- VM aiwr-dl is stopped (TERMINATED), machine type n2-standard-8 since 2026-11-17, not deleted, because phases 4 and 5 (the 2020 and 2021 filings) still need it; only its disk is billed while it is stopped.
- Grouped evaluation harness and two floors done (src/classify/eval_harness.py, run_floors.py, tests/test_eval_harness.py, results in docs/results/floors.md): n = 234 sentences from 97 companies, majority class accuracy 49.1%, section rule accuracy 68.8% and macro-F1 51.4% (M, grouped 5-fold CV, 10 seeds). Nothing trained yet.
- Rule and TF-IDF baselines done (src/classify/baselines.py, run_baselines.py, tests/test_baselines.py, results in docs/results/baselines.md; untuned, M): rule A macro-F1 62.1%; TF-IDF text only (B) accuracy 73.1%, macro-F1 67.8%; with section (C) 70.5% and 62.9%; section rule 68.8% and 51.4%. Paired median macro-F1 difference to the section rule: B +16.4, C +11.4 points. Hard question (Business and MD&A, n = 102): D macro-F1 52.2%, accuracy 52.9% against a 56.9% floor; too few rows to conclude. Intervals are wide.
- Gate 2 slice test (2026-11-16, M): the 57 dev 10-Ks of 2025 were parsed on the laptop (local_parse.py, 1 process, 6.9 s), the two Parquet files were uploaded to Cloud Storage by hand and downloaded back with equal sha256, and DuckDB SQL (src/analysis/gate2_query.py) reproduced files=57, sentences=391, total_chars=21,386,857 (GATE2 QUERY PASS). Limits and criteria: decisions.md 2026-11-16.
- Model E (MiniLM embeddings + logistic regression, untuned) done: macro-F1 70.3 versus 67.8 for model B, median paired difference +2.0 points (positive in 10 of 10 seeds), below the +3.0 rule, so NOT IMPROVED (M; decisions.md 2026-11-16, docs/results/embeddings.md). Model B stays the reference.
- LLM baseline, first evaluation (2026-11-16, M): gemini-3.5-flash-lite (one run per sentence, free tier) is the primary model (replaced for availability, decisions.md Amendment 4) and scored accuracy 91.0 and macro-F1 88.9 on the 234 sentences against 73.1 and 67.8 for model B; hard question (n = 102) accuracy 82.4, macro-F1 83.0. Macro-F1 88.9 against the threshold 70.8, so the program prints IMPROVED, marked post-hoc and not a clean pre-registered pass (the switch was decided after the result was known). The score mostly measures agreement with AI labels (assumption A: 97.7 accuracy on claude_only rows, 56.2 on the 16 human_adjudicated rows, small groups, selection effects), not an independent truth; the owner gold subset is the independence test. Details: decisions.md 2026-11-16, docs/results/llm_baseline.md.
- 8-K shard reader written and tested on a real shard (2026-11-16, M): src/parse/shard_parse.py and the local wrapper ran on phase2 shard-00000 (1,000 filings, 0 errors, 2 AI sentences in one filing, 1.8 s); the Spark job spark/parse_shards_job.py is only syntax-checked and not yet run on the cluster, and the image must be rebuilt with a new tag first. Details: decisions.md 2026-11-16, docs/FACTS.md. Second real shard (phase3 shard 00049, filing dates 2022-12-27 to 2023-01-05, M): 1,000 filings, 0 errors, 4 AI sentences from 4 filings (three executive biographies, one licensing agreement, one law-degree false positive), 2.1 s; about 650 to 1,300 AI sentences expected in the whole 8-K floor if every shard looked like the two checked (E; both are from 2022 to early 2023).
- Check-in deck uploaded 2026-11-16 (17 slides: 11 main and an appendix; the file is kept outside the repository); slides 2 and 8 stay as they are (say orally: the unit is 10-K filings, about 51 per year). The deck plan is docs/CHECKIN_DECK.md.
- Repo memory documents written (CLAUDE.md, STATUS, FACTS, PROJECT_BRIEF, RUNBOOK, LESSONS, ARCHITECTURE). Cold-start tests in Claude Code passed: CLAUDE.md and STATUS.md load automatically; the framing, status, runbook and architecture questions were answered from the repo alone.
- The claude.ai project "scalable data final project" has the project instructions (docs/ONBOARDING_PROMPT.md) and a synced copy of the key files. A new chat read STATUS.md (last updated 2026-11-10) and answered correctly. The GitHub connector tool of a chat still returns 404 for the private repository; syncing the files into project knowledge replaces it. Click "Sync now" after pushes.
- Cluster half of the single-machine comparison done 2026-11-17 (M, n = 1 each, 6,431 10-Ks of 2025, image v2): 4 slots 654.5 s against 449.3 s on one machine with 4 procs; 8 slots 608.9 s against 296.9 s with 8 procs (the cluster took about 1.46 and 2.05 times as long, E); 8 versus 4 slots on the cluster only about 7.5 percent faster, cause not diagnosed. Caveat: total_chars is 485 higher on the cluster (+0.00002 percent); files, errors, sentences and by_section are identical and a 57-file run matches exactly; the difference was later localized to 17 files and explained by the lxml and libxml2 versions (decisions.md 2026-11-17, Cause of the 485-character difference). Cluster deleted, teardown verified (clusters, forwarding rules, addresses, Composer empty; only aiwr-dl stopped). Cost about $0.9 to $1.3 (E). Details: decisions.md 2026-11-17, docs/CLUSTER_RUN_PLAN.md.
- 10-K floor parse done 2026-11-17 (M, decisions.md 2026-11-17): all 33,895 10-Ks of filing years 2022 to 2026 parsed on aiwr-dl (n2-standard-8, 8 procs, one call per year), errors 0, 145,414 AI sentences (E, arithmetic), about 26.7 min of parsing (E), VM session 47 min, cost about 0.31 USD (E). The 2025 reproduction matches the earlier single-machine result except elapsed_s (311.0 s versus 296.9 s). Outputs in the bucket under out/parse10k/<year>/ (stats, sentences, result.txt). Sentences per filing rise from 1.08 (2022) to 10.38 (2026, partial year): an observation (A), not a finding; a manual sample of 2022 sentences is needed first.
- Image spark-parse:v3 built 2026-11-18 (M, decisions.md 2026-11-18): lxml 6.1.3 pinned with pip, ENV lines in the jobs, 8-K shard job included; verified with docker run in Cloud Shell on the 17 accessions that differed (html_to_text length equals the single-machine total_chars in all 17, so the cause of the +485 difference is fixed there). The Spark jobs and the 8-K shard job have not run on a cluster yet (A). Full-pass decision: Gate 3 is met by a Spark pass over the whole floor (33,895 10-Ks and 327,796 8-Ks) with the single-machine results as the reference; no LLM at full scale. Run sheet docs/FULL_PASS_RUN_PLAN.md and compare script src/analysis/compare_stats.py are written, nothing was run.
- ops/fullpass.sh hardened (commit ece2bae): pod wait limits (Pending 600 s, step 2,700 s), creation-time fallback on `create`, 15 stub checks pass (M, tests/test_fullpass_stubs.sh; stubs only, not yet run against real gcloud, kubectl or Spark, A). Preflight run in Cloud Shell on 2026-11-18 UTC returned OK (M): 87 and 242 8-K shards, 57 dev files, no cluster, aiwr-dl TERMINATED.

Running now
- Nothing is running. VM aiwr-dl is stopped (see Done).

## Next (in this order, set 2026-11-16)
1. Run the full pass (docs/FULL_PASS_RUN_PLAN.md section 11; needs 2 to 2.5 h, about 1.0 to 1.5 USD (E), cap 2.1 USD at the 3-hour limit (E)). Run it in stages: `create`, `check-a` and `check-b` with KEEP_CLUSTER=1 (so a failed check does not tear down before you have looked at it), then `tenk`, `eightk` and `teardown` (after a stage failure with KEEP_CLUSTER=1, run `teardown` yourself if you stop). Postponed to 2026-11-18 by the owner (decisions.md).
2. Compare Spark and single-machine stats per year (src/analysis/compare_stats.py, per-file; 2025 inside the run, the other years after teardown).
3. Optional: run gemini-3.8-flash as an extra report if it becomes available.
4. Decide a gold subset labeled by the owner (hard question) to measure agreement with an independent labeler. Step 1 (sheet and pre-registration) is built (decisions.md 2026-11-17) and waits for the owner's labels.
5. Atlas free tier test (Search and Vector indexes, capacity).
6. Spark run of the 8-K shard job: covered by item 1 (image v3 contains it; check B compares it with the local wrapper on 2 shards).
7. Check a 2024 to 2026 8-K shard (name prefix filter in the bucket page) if the 8-K role needs it, then decide the 8-K role.
8. Sample-check the 2022 sentences before interpreting the trend.
9. Decide the role of the 8-K sentences (outcome events or AI text). Gate 3 handling for the 8-K is decided: Spark pass over the whole floor (decisions.md 2026-11-18).
10. Replace the cost estimates of the cluster half and of the 10-K VM session with the Billing figure (check the Billing report a day later).
11. Consider Unicode NFKC normalization for ligatures (changes the baselines; needs re-baselining).

Earlier list (kept for reference; superseded 2026-11-16 by the list above where they overlap):
1. Repo documentation: batches 1 and 2 are written (CLAUDE.md, STATUS, FACTS, PROJECT_BRIEF, RUNBOOK, LESSONS, ARCHITECTURE). Batch 3: RUBRIC_CHECKLIST, README, onboarding prompt.
2. Fair single-machine versus cluster comparison on the 6,431 10-Ks of filing year 2025: same parser, same data, equal task slots, and the results must match exactly.
   It needs a second VM (n2-standard-8) and a GKE cluster, run one after the other because of the 12 vCPU quota. Delete both afterwards.
   Update 2026-11-10: the single-machine half is done. The cluster half (image spark-parse:v2, same 6,431 filings, 4 task slots, compare with 449.3 s) is still open.
   Gate 3 follow-up: the Spark job reads whole files and the 8-K shards are Parquet. Checked in spark/parse_job.py (M): it only has a whole-file reader (binaryFiles) that passes each file's bytes to html_to_text; it has no Parquet reader and no 8-K handling, so it cannot read the 8-K shards yet. A shard reader is needed before a full-scale run.
3. Classifier baselines (rules, embeddings plus logistic regression, LLM) evaluated on the 256 labels. Measure the Claude API cost per sentence before any full run.
   Update 2026-11-12: the harness and the two floors are done. Rule and TF-IDF baselines are done (see Done). Next: embeddings with logistic regression, then the LLM baseline (measure cost per sentence first), all evaluated with src/classify/eval_harness.py and compared with the section rule (68.8% accuracy).
4. Atlas free tier: test Search and Vector indexes and the capacity. The Anthropic API key and the Atlas connection string go in .env only.
5. Check-in deck: follow docs/CHECKIN_DECK.md (data model, what is built, EDA, what is not working yet, plan).
6. Then: XBRL features, company-year table, gap score v1, validation with time-based splits, ask-it-twice check, MCP Q&A, dashboard, minimal Airflow DAG,
   Pub/Sub replay demo (lowest priority), final README and recording.

## Submission checklist (due 2026-12-11)
- Commit author e-mail: all 42 commits (counted 2026-11-11) have a personal address as author (domain gmail.com, M). Default plan: export the submission with `git archive` so .git is not included.
  Rewrite the history only if the assignment requires the repository itself. Check the assignment text before 2026-12-11. Do not write the address in any file.
- After the pilot scripts read SEC_USER_AGENT from the environment, an export of HEAD with `git archive` contains no personal e-mail. The history still contains the Gmail author address (42 commits, M) and the university address in the three pilot scripts. Rewrite the history only if the assignment requires the repository itself.
- Repository language rule: done. Commit c33e20e translated the comments in the three pilot scripts; a Han scan of all tracked text files on 2026-11-16 found no hits (M).
  The 13 PNG figures were not checked: Han glyphs inside image pixels need a visual check (open).
- Billing: look up the actual cost of the benchmark VM and the download VM in the Billing Reports and replace the estimates (E) in docs/FACTS.md with measured values (M). Owner task: done 2026-11-16 for the totals (docs/FACTS.md). Billing does not split Compute Engine ($3.90, all VMs of the shared project) by VM, so the per-VM estimates stay E. The cluster half (2026-11-17) and the 10-K parse VM session (2026-11-17, about 0.31 USD, E) also wait for the Billing figure.
- Composer note: a Cloud Composer environment ("adsp-airflow") cost about $15.14 of usage before credits (covered by the free trial). The owner states the first run was for this project and the second for another assignment; none exists now (list returned 0 items, M). Check Composer at the end of every job (LESSONS 28).

## Open questions and risks
- Do Airflow and Pub/Sub count toward the three-tool rule or earn extra credit? The assignment lists Atlas, Spark, GKE, DuckDB and Claude with the MongoDB MCP server.
  Ask the teaching staff.
- The Atlas free tier may not allow Search and Vector indexes; its capacity is 512 MB. Unverified.
- The cluster may not beat one machine at equal cores (12 vCPU quota). Report whatever is measured.
- Outcome events for validation are few and partly SPAC related. Count them for operating companies before promising a validation design.
- 220 main documents are plain text (.txt) rather than HTML; the parser does not handle them yet.
- Claude API accuracy and cost for classification are unknown.
- Verify the GitHub connector in a fresh chat; narrow its access to one repository.
- Check whether the submission must include .git (see the Submission checklist).
- Role of the 8-K in the project: one shard (phase2, 2022) holds almost no AI text in the main documents (E; exhibits not downloaded), so the 8-K may serve as outcome events (items column) more than as AI text. Undecided; check a phase3 shard first (decisions.md 2026-11-16).
- The shared keyword pattern \bLLMs?\b also matches the law degree "LLM in Taxation" (a false positive found in an 8-K, phase3 shard 00049). Do not change it without re-baselining, because the reference numbers (docs/FACTS.md) depend on it.
