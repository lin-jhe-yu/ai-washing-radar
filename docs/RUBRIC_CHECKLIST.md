# Rubric checklist (200 points)

Written 2026-11-25 from the repository as it is on that date. Every path below was checked to exist; every entry of docs/decisions.md is cited by its title. Where nothing was found the text says "not found". The levels in the summary table are the assistant's reading (A), not a grade. The top-band lines come from the owner's summary of the rubric, not from the official text (see "Not yet known"). Updated 2026-12-07: statuses of criteria 3 to 6 re-read against the repository; slides and recording stay open.

Key dates (docs/STATUS.md): feature freeze Fri 2026-12-04; GCP work finished by 2026-12-09; final submission Fri 2026-12-11 23:59 CT (GitHub link, README, zip, recording of about 10 minutes). If time is short, cut in this order: Neo4j, dashboard polish, diff sophistication; never cut the corpus below the floor and never skip classifier evaluation or gap validation (CLAUDE.md).

## Summary

| # | Criterion | Points | Evidence in the repo (A) | Biggest gap |
|---|---|---|---|---|
| 1 | Business problem | 20 | partial | README has one sentence and placeholders; "what a good answer changes" is not written |
| 2 | Data sources and their challenges | 20 | strong in docs, thin in README | the big-data argument rests on volume, not on a measured speed-up; no streaming source |
| 3 | EDA | 40 | partial | the 13 early figures (dev corpus) plus figures 14 to 22 and 24 on the full results (docs/figures/, docs/figures/data/); the visual glyph check of the PNG files is still open |
| 4 | Queries and technical work | 40 | covered (A) | DuckDB check of the score on 29,900 rows with 0 differences (docs/results/duckdb_check.md), Spark SQL against a MongoDB aggregation with 15 of 15 cells equal (docs/results/ask_it_twice.md), Atlas Search `$search` counts in the Q&A; limits are in decisions.md |
| 5 | Architecture and pipeline | 40 | covered (A) | Spark on GKE, Cloud Storage, DuckDB, Atlas, the MongoDB MCP server and the Streamlit dashboard exist; diagram docs/figures/23_architecture.png; no streaming source and no Airflow DAG |
| 6 | Findings and presentation | 40 | partial | the Streamlit dashboard (app/streamlit_app.py) shows the findings; the slides and the recording are open (owner) |

## 1. Business problem (20)

Top band: a specific sound problem with a named audience, why it matters, what a good answer changes.

Evidence in the repo
- docs/PROJECT_BRIEF.md, section "Problem and readers": names the readers (equity-research, credit and compliance analysts), says why it matters (disclosure text is "never analyzed systematically", and readers "cannot tell which AI statements are substantive"), and gives a pilot indication (AI language in 10-Ks from a few percent in 2019 to about half in 2025, a lower bound).
- CLAUDE.md, "Framing rules": the project quantifies a gap between what companies say and what their financials show, never claims fraud, and the classifier measures specificity, not truth.
- README.md: the first paragraph and a "Framing" list; "Status", "Architecture" and "Data sources and rights" are placeholders.
- What a good answer changes: not found as an explicit statement.

Gap
- The README does not carry the problem statement beyond one sentence.
- The statement of what a good answer changes for the named readers is missing. The main result is a null ("no association detected", decisions.md "Main test result"), so the text must say honestly what the deliverable gives readers (the specificity measure, the gap table, the validation and its limits).

Action
- Assistant: draft the README problem section and a short "what a good answer changes" paragraph from docs/PROJECT_BRIEF.md and decisions.md, without any claim beyond the results.
- Owner: approve the wording.

## 2. Data sources and their challenges (20)

Top band: every source named with size or rate and how obtained, meets the big-data rule (bigger than one computer, or streaming), challenges named and handled.

Evidence in the repo
- Sources named: docs/PROJECT_BRIEF.md, section "Data and rights" (SEC full-index, bulk submissions file, 10-K and 8-K main documents, XBRL companyfacts, fair-access rules).
- Sizes and rates: docs/FACTS.md, tables "Corpus (SEC EDGAR)" (518,505 filings in the manifest; the 2022 to 2026 floor is 361,691 filings and about 112 GB; bulk submissions file 1,573,588,144 bytes) and "Downloads" (4.97 requests per second; 329 8-K shards); the companyfacts file is 1,429,204,054 bytes (decisions.md "XBRL download, outcome event counts, coverage census and join check").
- How obtained: src/ingest/ (manifest and downloader scripts), docs/RUNBOOK.md sections 2 to 5 and 10, scripts/pilot/run_light.py for the companyfacts URL.
- Challenges named and handled: docs/LESSONS.md (42 numbered lessons), CLAUDE.md "Top gotchas", and decisions.md entries such as "Co-registrant duplicates in the SEC full-index (measured)", "Missing sections in the dev sample: asset-backed issuers are the main cause (measured)", "Cause of the 485-character difference" and "XBRL download, outcome event counts, coverage census and join check".
- Big-data rule: docs/PROJECT_BRIEF.md "Scale argument (be honest)" (about 112 GB of main documents against a 16 GB laptop, E). Measured scale-out (docs/FACTS.md, decisions.md "Full Spark pass over the corpus floor" and "Correction: Spark time of 10-K 2023 and the ratio to the single machine"): one n2-standard-8 VM parsed all 33,895 10-Ks of the floor in about 26.7 minutes; the Spark pass took about 1.49 times as long as the single machine at equal slots (E).
- Streaming: not found (no Pub/Sub or replay code in the repository).

Gap
- README "Data sources and rights" is a placeholder; the content exists only in docs/.
- The big-data claim must be worded as measured: the data are larger than a laptop's memory and the 8-K files needed packing into shards, but a single VM did the 10-K parse and the cluster was not faster. There is no streaming source.

Action
- Assistant: write the README data-sources table from docs/FACTS.md (source, size or rate, how obtained, challenge, handling).
- Owner: decide how to present the big-data argument (volume and the measured comparison) and whether to build the replay demo (lowest priority in docs/PROJECT_BRIEF.md); ask the teaching staff whether Airflow and Pub/Sub count (open question in docs/STATUS.md).

## 3. EDA (40)

Top band: shape, distributions, missing values and outliers profiled, findings that shaped the design, clear visuals.

Evidence in the repo
- Figures: docs/figures/ has 13 PNG files (01_filings_per_year.png to 13_extraction_before_after.png) and docs/figures/eda_numbers.txt; generated by src/analysis/eda_figures.py and src/analysis/eda_operating_companies.py.
- Shape and distributions: figures 01 (filings per year), 02 (8-K items), 04 (filing year against fiscal year), 05 (inline XBRL share), 06 (package size), 07 (AI share by year), 10 (sentence length), 11 (labels by section), 12 (registrant types).
- Missing values: figure 08 (section extraction), the FACTS section "Parsing and data quality", and docs/results/xbrl_coverage.md (share of 10-Ks with an R&D, capex, revenue or Assets value, by group and year).
- Outliers: figure 09 (AI sentence outliers); the maximum of 537 AI sentences in one 10-K and the heavy tail of R&D over revenue in docs/results/gap_score.md.
- Findings that shaped the design: decisions.md "Sentence splitting loses part of some sentences (measured on dev sample)", "Missing sections in the dev sample: asset-backed issuers are the main cause (measured)", "Co-registrant duplicates in the SEC full-index (measured)", the 2026-11-25 entries on the XBRL join and proxies, and docs/results/gap_score.md.
- Outcome events profile: figure 03_outcome_events.png and the event tables in docs/results/xbrl_coverage.md.

Gap
- src/analysis/eda_figures.py reads the dev corpus (469 filings) and the filings tables; the figures do not show the full 145,414-sentence results.
- No figure covers the student labels, the XBRL coverage, the gap score or the outcome counts of the company-year design; those exist only as tables.
- The visual check of the PNG files for stray non-English glyphs is open (docs/STATUS.md, Submission checklist). I did not review the figures for clarity.

Action
- Owner: look at all 13 PNG files (clarity and the glyph check).
- Assistant: propose an EDA figure script for the full results (label shares by year and section, XBRL coverage, n per 10-K, gap and rank distributions, event counts), with tests on synthetic data; descriptive only.

## 4. Queries and technical work (40)

Top band: complex correct queries (multi-source joins, windows, aggregations, search or pipeline stages), results checked against the source, performance considered.

Evidence in the repo
- SQL: src/analysis/gate2_query.py (DuckDB over the Parquet outputs of 57 filings, compared with reference values; decisions.md "Gate 2 re-judged: passed (slice test)").
- Multi-source joins and windows (pandas, not SQL): src/analysis/event_counts.py (filings, entities and the routed labels; 12 and 24 month windows after the filing date, with co-registrant rules), src/analysis/xbrl_coverage.py (companyfacts members read from the zip and joined to filings, entities and the AI flag), src/analysis/xbrl_restatement.py, src/analysis/panel_check.py, src/analysis/subsample_counts.py, src/analysis/threshold_counts.py, src/gap/build_company_year.py.
- Results checked against the source: src/analysis/compare_stats.py (per-file comparison of the single machine and Spark; every year identical, decisions.md "Full Spark pass over the corpus floor"); the regression test in tests/test_gap_main_test.py that reproduces the recorded event counts (8,342 complete windows; 174, 553 and 905 10-Ks with Item 4.02, NT 10-K and 10-K/A events); sentence samples checked by the owner (decisions.md "Sample check, fixed-company panel and trend check"); tests/ has 31 Python test files and a stub test for the run script (tests/test_fullpass_stubs.sh).
- DuckDB SQL over the company-year joins and event windows (2026-11-25, commit 486153d): src/gap/gap_duckdb.py re-implements c and n, p0, specificity, average-rank percentiles (window functions), the gap and the 12-month Item 4.02 indicator; checked against company_year.parquet (29,900 rows, maximum absolute difference 0) and the registered counts (2,700 10-Ks, 61 events, 54 companies); docs/results/duckdb_check.md.
- Q&A evaluation (2026-11-26, decisions.md "Q&A evaluation set frozen" and "Q&A evaluation run (25 questions, Claude Desktop with MongoDB MCP)"): 25 fixed questions with expected answers computed in DuckDB (src/qa/build_expected.py, frozen in 83092c5), asked through the MongoDB MCP server and graded by src/qa/grade.py: 18 of 25 correct, and every answer with a database tool call was correct or passed; the quoted example sentences were checked verbatim. Limits: 25 mostly simple questions, one run each, no statistics.
- Q&A run 2 (2026-11-26, decisions.md "Q&A run 2 result (25 questions)"; protocol 84964db, code 961623e): the same 25 frozen questions asked once each in a new conversation of a project with fixed instructions, memory off and tools loaded: 23 of 25 correct (count 10 of 10, search_count 4 of 4, search_examples 1 of 2, company_year 4 of 4, refusal 4 of 5), all 25 answers called the database tool; run 2 is the main result and run 1 (18 of 25) the deviating run. Limits: 25 mostly simple questions, the refusal ruler was written by the assistant after the answers, web search was not controlled, no inference.
- Ask it twice (2026-11-26, script fe9b08f, decisions.md "Ask it twice: Spark SQL and MongoDB aggregation", report docs/results/ask_it_twice.md): the count of AI sentences by filing year and section computed by Spark SQL (local mode) and by a MongoDB aggregation on the Atlas collection; all 15 cells and the total (145,414) agree and equal the recorded counts (M). Timings 4.66 s and 0.41 s, n = 1, descriptions only.
- Performance considered: docs/FACTS.md timing rows (single machine, cluster half, full pass, student apply 3,203 s); 8-K files packed in shards of 1,000 filings (docs/ARCHITECTURE.md "Scale argument and what is measured").
- Search or pipeline stages: the Spark jobs (spark/parse_job.py, spark/parse_shards_job.py, ops/fullpass.sh). Atlas Search or vector search: not found.

Gap
- SQL now covers the Gate 2 slice and the score and event steps (gap_duckdb.py); XBRL values are not re-read in SQL (R&D and revenue come from company_year.parquet); the XBRL and parsing joins are pandas.
- "Ask it twice" (one key number computed two ways, planned as Spark SQL against a MongoDB aggregation, docs/PROJECT_BRIEF.md and docs/ARCHITECTURE.md) is not done; no MongoDB query exists. [superseded 2026-11-26: done, see the evidence line above; limits: both sides read the same parse output, Spark ran in local mode on a small file set, so scale is not shown (the scale evidence is the Spark runs on GKE).]
- A search stage exists in the Q&A (Atlas Search `$search`, text index text_idx; the Sentences page runs one fixed search); there is no vector index for the full corpus (M0 limit of 3 indexes).

Action
- Assistant: write DuckDB SQL over data/gap/company_year.parquet and the Parquet outputs for the company-year joins and the event windows (window functions), and check each result against the pandas scripts; this can serve as the "ask it twice" if Atlas is not built.
- Owner: decide whether Atlas (Search and Vector) is still in scope (docs/STATUS.md Next: "Atlas free tier test").

## 5. Architecture and pipeline (40)

Top band: a working end-to-end pipeline with three or more class tools each with a clear job, an architecture diagram, choices justified, runs from the repo.

Evidence in the repo
- Architecture text: docs/ARCHITECTURE.md (an ASCII pipeline, a "Tools and their jobs" table with a "Why" column, the data model and the scale argument).
- Pipeline code: src/ingest/ (manifest and downloaders), src/parse/ (parse_lib.py, local_parse.py, shard_parse.py), spark/ (Dockerfile, parse_job.py, parse_shards_job.py), ops/fullpass.sh, src/classify/, src/gap/, src/analysis/.
- Class tools with evidence: Spark on GKE (decisions.md "Full Spark pass over the corpus floor", docs/FULL_PASS_RUN_PLAN.md, docs/CLUSTER_RUN_PLAN.md); Cloud Storage for raw files (docs/RUNBOOK.md); DuckDB only in the small check src/analysis/gate2_query.py. The brief counts MongoDB Atlas, Spark, Kubernetes on GKE, DuckDB and Claude with the MongoDB MCP server (docs/PROJECT_BRIEF.md, "Tools"; at least three must work end to end).
- Atlas probe (2026-11-25, commit cbec3e7): src/serve/atlas_probe.py with mocked-client tests; the owner's run inserted 5,000 sentences and 5,000 x 768 vectors in database aiwr_probe with 0 errors, built an Atlas Search index and a vector search index, and ran 3 text and 3 nearest-neighbour queries (decisions.md "Atlas free tier probe, 5,000 sentences", docs/FACTS.md). This is a capacity probe, not the loaded corpus.
- MongoDB MCP (2026-11-26, decisions.md "MongoDB MCP connected to Claude Desktop"): the official mongodb-mcp-server runs with --readOnly through Claude Desktop (launcher and credentials outside the repository); the owner's test returned the sentence count, the counts by year and a $search match count that equal the loader verification. The loaded corpus is the Atlas load of src/serve/atlas_load.py (commit 24d91fd, decisions.md "Atlas load of all sentences and the company-year table").
- Q&A through MCP: the evaluation run of 2026-11-26 shows the Atlas collections answer counts, `$search` and company_year questions through the MongoDB MCP server (18 of 25 correct; the 7 wrong answers had no database tool call; decisions.md "Q&A evaluation run (25 questions, Claude Desktop with MongoDB MCP)"). The ask-it-twice query across two engines is not done.
- Q&A through MCP, run 2 (2026-11-26, decisions.md "Q&A run 2 result (25 questions)"): 23 of 25 correct with every answer calling the database tool under the registered protocol (run 1: 18 of 25); the cause of the difference is not established.
- Spark SQL and MongoDB used in one check (2026-11-26, script fe9b08f, report docs/results/ask_it_twice.md): the same number computed by both tools and compared cell by cell (M); this is a correctness check, not scale evidence (the scale evidence stays the Spark runs on GKE).
- Runs from the repo: docs/RUNBOOK.md (commands for each stage), requirements.txt, spark/Dockerfile, the tests.
- Not found now: any Airflow DAG, any Pub/Sub code. Found since 2026-11-25: the MongoDB MCP connection and Q&A runs (decisions.md), the Streamlit app in app/, and the architecture image docs/figures/23_architecture.png (README "Architecture" points to it). dags/, infra/ and notebooks/ hold only a .gitkeep file.

Gap
- A third class tool with a clear job is not demonstrated: Spark and GKE are counted together as one batch stage, and DuckDB has no real job yet.
- docs/ARCHITECTURE.md status tags are older than the repository (for example the classifier and the company-year table are still marked planned).
- [superseded 2026-12-07] README has an "Architecture" section and the diagram image docs/figures/23_architecture.png exists.
- src/serve/atlas_probe.py (cbec3e7) exists and ran a capacity probe on the free tier; the corpus is loaded (24d91fd) and the MCP connection works (decisions.md 2026-11-26), but the Q&A evaluation (a fixed set of about 25 questions with expected answers) and the ask-it-twice query do not exist yet.

Action
- Owner: decide which three tools will be shown (for example Spark, GKE and DuckDB with a real job, or add Atlas and MCP) and the cut order if time is short.
- Assistant: give DuckDB a real job (company-year features and checks as SQL), update the status tags of docs/ARCHITECTURE.md, draw the architecture diagram, and write the README run instructions.

## 6. Findings and presentation (40)

Top band: conclusions that answer the problem shown visually (charts, dashboard, app), a demo (MCP, app, live pipeline), a recording that covers the deck and the demos.

Evidence in the repo
- Conclusions as documents: docs/results/gap_main_test.md (the single registered run; decisions.md "Main test result": no association detected, with limits), docs/results/gap_score.md, docs/results/student_routing.md, docs/results/xbrl_coverage.md, docs/results/gold_compare.md, docs/results/llm_baseline.md, docs/results/student_calibration.md.
- Charts: the 13 early EDA figures and figures 14 to 22 and 24 in docs/figures/ (item 3), shown in the dashboard pages Overview, Data, Trends, The gap, Evidence, The test and Gap and events.
- Deck: docs/CHECKIN_DECK.md is the plan of the check-in deck; the deck file is kept outside the repository (docs/STATUS.md), so it was not checked. A final deck: not found.
- Demo (MCP, app, live pipeline): the MCP connection to Atlas works in Claude Desktop (decisions.md "MongoDB MCP connected to Claude Desktop") and the Streamlit dashboard runs locally (app/streamlit_app.py, docs/RUNBOOK.md section 15); a demo script and a recorded session are not found.
- Recording: not found (planned 2026-12-08 to 2026-12-09, owner).

Gap
- [superseded 2026-12-07] The conclusions are shown in the dashboard (Overview: concrete share and the forest plot of the main test); the written results stay in docs/results/.
- [superseded 2026-12-07] The dashboard now has seven dock pages and two linked pages; the Q&A evaluation ran twice (18 and 23 of 25). Still open: the slides and the recording, and a recorded MCP session.
- The final deck and the recording do not exist.

Action
- Assistant: figure script from the existing result files (for example the interval of the main test, the calibration curve, the label share by year, the panel check), with tests; a demo script outline once the owner picks the demo type.
- Owner: choose the demo (MCP, app or live pipeline), build the final deck, and record the video (about 10 minutes).

## Not yet known

- The longer descriptions of the six criteria (the owner will paste them). The top-band lines above are from the owner's summary and may differ from the official wording.
- The submission type options (the owner will paste them), including whether the type changes the weight of the demo, the recording or the deck.
- Any extra credit rules for Airflow or Pub/Sub (open question in docs/STATUS.md).
- Whether the submission must include the .git folder (docs/STATUS.md, Submission checklist).
