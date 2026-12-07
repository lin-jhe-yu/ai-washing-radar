<img src="assets/logo.svg" alt="AI-Washing Radar logo" width="72">

# AI-Washing Radar

AI-Washing Radar is the final project for UChicago ADSP 32030 (Scalable Data Systems and AI Pipelines). It is a scalable pipeline over SEC 10-K and 8-K filings (2020 to Oct 2026; the full-scale run covers filing years 2022 to 2026) plus XBRL company facts. The pipeline finds AI-related sentences in 10-Ks, tags the section they appear in, classifies each as concrete, vague or risk, builds a company-year "claim gap" score against XBRL financials, checks the score against later outcomes, and serves the results through Claude over the MongoDB MCP server.

Final slide deck: `docs/slides/ai_washing_radar_slides.pptx`. The recorded presentation is submitted in Canvas.

## Who this is for and why it matters

Readers: analysts and reviewers who read 10-K filings and want to know which AI statements are worth reading first. Why it matters: the share of operating-company 10-Ks with AI sentences rose from 19.3 percent (2022) to 72.3 percent (2026, partial year) (measured; docs/decisions.md entry "XBRL download, outcome event counts, coverage census and join check", 2026-11-24, commit 0a59f89, and docs/FACTS.md row "Operating-company 10-Ks 2022 to 2026"), which is more than a person can read. What a good answer changes: if the claim gap predicted later reliability events, it would be a screening signal. The registered test found no association with low power, so this evidence does not support the gap as a screening tool. What the project delivers instead: a reproducible way to measure claim specificity at filing scale, an honest statement of what 61 events can and cannot show, and a read-only question-and-answer layer over the data with an evaluation. The project does not judge whether any company's claim is true.

## Framing

- The project quantifies a gap between what companies say and what their financials show.
- It never claims fraud.
- It is not sentiment analysis.
- The classifier measures claim specificity, not truth.

## What the project measures

For each 10-K of an operating company, the classifier labels the AI sentences in Business, MD&A and Risk Factors as concrete (an actual action, product, capability or result), vague (intent, aspiration, buzzwords) or risk. The specificity of a 10-K is the share of concrete sentences among its concrete and vague ones in Business and MD&A, shrunk towards the pooled share of the same filing year ((c + 2 p0) / (n + 2)). The claim gap is the within-year percentile rank of specificity minus the within-year percentile rank of R&D expense divided by revenue (R&D and revenue from XBRL), so it lies between -1 and +1 and is centred on zero by construction. A positive gap means that the claims rank higher than the R&D intensity; it says nothing about whether any claim is true. The main population is 3,622 10-Ks of operating companies that have at least one concrete or vague sentence in Business or MD&A, a reported R&D value that is not negative and a positive revenue. The classifier measures how specific a claim is, not whether it is true.

## Main finding (one registered test)

The pre-registered main test asks whether a higher gap goes with a later 8-K Item 4.02 filing (non-reliance on previously issued financial statements) within 12 months. On 2,700 10-Ks with a complete window and a gap score, there are 61 events from 54 companies. The logistic regression also has filing-year dummies and log revenue. The odds ratio per 0.1 of gap is 1.05 with a 95% company-level bootstrap interval of 0.96 to 1.15 (measured, one run; docs/results/gap_main_test.md). The interval includes 1, so no association was detected. With only 54 companies with an event the test has low power: only large associations could have been detected, and a null result is not evidence that there is no relation. Secondary analyses were registered in docs/decisions.md as reported-but-not-main and have not been run. 8-K filings enter the analysis only as outcome events (Item 4.02) taken from the items column of the filings table (data/bulk/filings.parquet, built from the SEC bulk submissions file; src/analysis/event_counts.py); their text was parsed but not classified, and the 8-K sentences were not sampled.

Other measured results: the concrete share among concrete and vague sentences in Business and MD&A falls from 57.0% (2022) to 48.4% (2026, a partial year) after routing (routing: sentences where the student classifier's highest class probability is below 0.5 (7,546 sentences, 5.2 percent) were labeled again by the Gemini teacher), also in a fixed panel of 654 companies, and the cause is not separated (real change, classifier bias or sampling); the selected student classifier (EmbeddingGemma 300M embeddings with logistic regression, trained on 1,500 Gemini teacher labels) scores a macro-F1 of 75.4 on the gold sentences (95% interval 60.9 to 86.2, small sample; 54 gold rows, of which 52 are three-class sentences; the scores use the 52. The other 2 rows are labeled not_ai by the owner, docs/decisions.md 2026-11-19); the Q&A over the MongoDB MCP server answered 23 of 25 fixed questions correctly in the registered second run (18 of 25 in the first, deviating run).

## What is in the repository

| Path | Content |
|---|---|
| `src/ingest/` | SEC index and bulk submissions tables, download manifest, downloaders (10-K one object per file, 8-K Parquet shards) |
| `src/parse/` | `parse_lib.py` (the one shared parser), extraction and sampling scripts, `local_parse.py` (single-machine baseline), `shard_parse.py` (8-K shard reader) |
| `src/classify/` | grouped evaluation harness, floors and baselines, LLM baseline, teacher sampling and labeling, student classifier, routing |
| `src/gap/` | company-year table and claim-gap score, the registered main test, DuckDB re-implementation, face-validity check |
| `src/analysis/` | EDA figures, event counts, XBRL coverage, the Gate 2 query, the ask-it-twice check, the architecture diagram |
| `src/qa/` | the frozen Q&A question set, expected answers computed in DuckDB, grader |
| `src/serve/` | Atlas probe and Atlas loader |
| `spark/`, `ops/` | Spark parse jobs and Dockerfile for GKE; the full-pass script |
| `tests/` | regression tests (synthetic data only; no network) |
| `sample/gate2/` | two small Parquet files (about 54 KB, public SEC text) of the Gate 2 slice for the level 2 query below |
| `docs/` | STATUS, FACTS (verified numbers), decisions (dated entries), RUNBOOK, ARCHITECTURE, LESSONS, labeling guideline and labels |
| `docs/WORKFLOW.md` | how the owner, an AI chat assistant and Claude Code shared the work |
| `CLAUDE.md` | the standing instructions that Claude Code read at the start of every session (framing rules, hard rules, gotchas) |
| `docs/slides/` | the final slide deck (`ai_washing_radar_slides.pptx`); the recording is submitted in Canvas and is not in the repository |
| `docs/mockups/` | a static design reference for the Ask page; it is not part of the application |
| `assets/` | the project logo (SVG and a small PNG) |
| `docs/results/` | result files (floors, baselines, gap score, main test, ask it twice, Q&A and more) |
| `docs/figures/` | figures 01 to 24 and `data/` with the CSV behind each of figures 14 to 22 and 24 |
| `data/` | git-ignored local data; not in the repository |

`dags/`, `infra/` and `notebooks/` are empty placeholders (a `.gitkeep` file only); the analysis is in scripts under `src/` and `spark/` (there are no notebooks). `app/` holds the Streamlit dashboard (the entry file `streamlit_app.py` and its helper modules).

## Data sources

All sources are public SEC EDGAR data, fetched at no more than 5 requests per second (the SEC limit is 10) with a User-Agent from the environment.

| Source | Size and scope | How obtained |
|---|---|---|
| Full-index and bulk submissions file | 1,573,588,144 bytes, 997,524 members; 47,336 distinct 10-Ks and 471,169 distinct 8-Ks for 2020 to 2026 (docs/FACTS.md, "Bulk submissions file") | one request for the bulk file; parsed into a filings table |
| 10-K main documents, filing years 2022 to 2026 | 33,895 filings, about 97 GB | one request per filing from a download VM into Cloud Storage; main run 6,723 s for 33,511 files (docs/FACTS.md, Downloads), about 1.9 hours for all (docs/RUNBOOK.md section 4) |
| 8-K main documents, filing years 2022 to 2026 | 327,796 filings in 329 Parquet shards of 1,000 filings, about 2.65 GB | same VM, 65,978 s, about 18.3 hours (docs/FACTS.md; the hours are arithmetic, E) |
| XBRL company facts | `companyfacts.zip`, 1,429,204,054 bytes, 20,613 member files | one request, read from the zip without unzipping |
| Labels | 256 labeled sentences (guideline v0.5; about 190 from AI labelers, the rest human or adjudicated, docs/decisions.md 2026-11-16), 54 gold rows of the owner (52 three-class sentences; the scores use the 52), 1,500 Gemini teacher labels | docs/labels, docs/labeling_guideline.md; the teacher run used the Gemini API |

The raw data are not in the repository.

## Data challenges and how they were handled

The floor of 361,691 filings and about 112 GB of main documents is about 7 times the memory of a 16 GB laptop (docs/PROJECT_BRIEF.md; an estimate, E). Honestly, one 8-vCPU VM parsed the 10-K part (33,895 filings) in about 27 minutes of parsing (1,603.4 s, E, docs/decisions.md 2026-11-17), so parsing alone is not what makes the data big; the volume, the download rate and the 8-K shards are.

| Challenge | What happened | Handling | Evidence |
|---|---|---|---|
| SEC rate limit | limit of 10 requests per second; the 8-K download saw HTTP 503 x 115 | 5 requests per second, retries; none failed (327,796 ok, 0 failed); on HTTP 403 stop and wait | docs/FACTS.md (Downloads), docs/decisions.md 2026-11-11 |
| `ix:header` in inline XBRL | the container image counted it as text: total_chars +7.7% against the laptop (23,027,532 against 21,386,857) | removed with a regular expression (image v2) | docs/FACTS.md, docs/decisions.md 2026-11-10 |
| Cluster against single machine, +485 characters | 17 files differed because the lxml and libxml2 versions decode entities differently | lxml pinned (6.1.3, image v3); per-file results identical afterwards | docs/decisions.md 2026-11-17 and 2026-11-18 |
| Joint filings | one accession repeats once per registrant (12,342 index rows beyond distinct filings, 3.6% of 10-K rows and 2.2% of 8-K rows; this is not the 12,342 10-Ks with AI sentences, a different quantity with the same value) | work with distinct accessions; the cik of a 10-K is the smallest cik of its accession | docs/decisions.md entry "XBRL download, outcome event counts, coverage census and join check" (2026-11-24, commit 0a59f89) for the smallest-cik rule; docs/FACTS.md for the 12,342 rows |
| Asset-backed issuers | SIC 6189 are not operating companies | excluded from the company-year panel (3,995 10-Ks removed from 33,895) | docs/FACTS.md |
| Plain-text main documents | 220 of 518,505 main documents are .txt, not HTML | not handled by the parser (open) | docs/FACTS.md, docs/STATUS.md |
| R&D missing | 46.8% of the AI-sentence 10-Ks have an R&D value under the counted tags; a missing value is not a zero and is not imputed | main population is a selected one; stated as a limit | docs/decisions.md entry "XBRL download, outcome event counts, coverage census and join check" (2026-11-24, commit 0a59f89) and docs/results/xbrl_coverage.md for the 46.8% (against 31.4% for non-AI 10-Ks); docs/decisions.md "Owner decisions on the XBRL join and proxies" (2026-11-25) for no imputation |
| 2026 is a partial year | the latest filing date in the filings table is 2026-11-06 | marked partial in the figures; only complete 12-month windows enter the main test | docs/decisions.md 2026-11-24 |

## Tools and what each does

| Tool | Job in this project |
|---|---|
| Cloud Storage | raw 10-K files, 8-K Parquet shards and the parse outputs |
| Spark on GKE | the parse of 33,895 10-Ks and 327,796 8-Ks (sections and AI sentences), compared with the single-machine parser file by file |
| DuckDB | the Gate 2 slice query, and an independent SQL re-implementation of the gap score checked against the pandas table |
| MongoDB Atlas with Atlas Search | 145,414 AI sentences with a text index and the company-year table (29,900 documents) on the free tier |
| Claude with the MongoDB MCP server | the question-answering access layer (read-only database user) and its evaluation on 25 fixed questions |
| Spark SQL (local mode) | the ask-it-twice check: the same count by year and section as the MongoDB aggregation |

Not used: Airflow, Pub/Sub and Neo4j. The dashboard is a minimal local Streamlit app (`app/streamlit_app.py`) that reads only the CSV files in `docs/figures/data`; it is not deployed.

## Queries

Every query in the project is listed here. The line numbers are the lines where the statement or pipeline is written.

| File | Engine | What it does | What it joins or aggregates | How the result is checked |
|---|---|---|---|---|
| `src/analysis/gate2_query.py` (lines 26 to 32) | DuckDB SQL | counts files, characters, sentences and sentences by section in the two Gate 2 Parquet files | COUNT DISTINCT, SUM, COUNT and one GROUP BY section; no join | compared with the fixed values in `EXPECTED` (line 11); the run prints GATE2 QUERY PASS or fails |
| `src/gap/gap_duckdb.py` (lines 55 to 147) | DuckDB SQL | re-implements the company-year table and the claim-gap score (c and n, p0, specificity, percentile ranks, gap) and the 12-month Item 4.02 indicator of the main test | filings, entities, routed labels and the company-year table with LEFT JOIN and JOIN USING (lines 66, 86 to 88, 96, 101 to 108); GROUP BY; window functions `rank() OVER` and `count(*) OVER (PARTITION BY ...)` for the tie-averaged ranks (lines 50 to 52); an EXISTS subquery for the event (line 125) | row by row against `data/gap/company_year.parquet` within 1e-9 (`compare`, line 141) and against the registered counts (`REGISTERED`, line 30); result file `docs/results/duckdb_check.md` (29,900 rows, 0 differences) |
| `src/analysis/ask_twice.py` (lines 38 and 108) | Spark SQL (local mode) | counts AI sentences by filing year and section from the five parse folders | one GROUP BY year, section over a temporary view; the five folders are combined with `unionByName` (line 106); no join | `compare` (line 160): cell by cell against the MongoDB side, and each side against the recorded totals (lines 35 to 37); 15 of 15 cells agree |
| `src/analysis/ask_twice.py` (lines 39 and 143) | MongoDB aggregation | the same count on the Atlas collection `sentences` | one `$group` stage on year and section; no join | same `compare` as the Spark SQL side |
| `src/qa/build_expected.py` (lines 56 to 110, 145 to 149) | DuckDB SQL | computes the expected answers of the 25 fixed questions (counts, distinct counts, whole-word counts with `regexp_matches`, shares with CASE, company-year counts) | in-memory copies of the two Atlas collections (`sentences`, `company_year`, lines 129 and 130); each query reads one table; no join | the expected answers are graded against the Claude answers by `src/qa/grade.py` (run 1 18 of 25, run 2 23 of 25) |
| `app/ask_engine.py` (`build_call`, lines 201 to 227) | MongoDB aggregation and Atlas Search | builds the pipelines of the six fixed read-only functions that the Ask page can call (count, group, distinct, examples, company-year count and statistics) | `$search` (line 172), `$match`, `$group`, `$sort`, `$count`, `$limit`, `$project`, `$cond` and `$divide`; no `$lookup`, so no join | Verify (`app/ask_verify.py`, lines 81 to 94) recomputes the number of a fact card through the same functions and compares it with the card; tests with a fake MCP call in `tests/test_ask_engine.py`; no separate check on the real database |
| `app/atlas_search.py` (lines 67 to 101) | Atlas Search | the search of the Sentences page: one `$search` stage on the index `text_idx` (field `text`), then `$match` on year, section and label, then `$count` or `$limit` and `$project`; without a word, `count_documents` and `find` | no join; at most 5 rows of 5 allowed fields | tests with fake clients in `tests/test_atlas_search.py`; no separate check on the real index |
| `src/serve/atlas_probe.py` (lines 340 and 414) | Atlas Search | timing probes: a `$search` on `text_idx` and a `$vectorSearch` on an embedding index, each with `$limit` 10 | no join | no separate check (one call each, n = 1) |
| `src/serve/mcp_probe.py` (line 54) | MongoDB aggregation | one read-only `$match` and `$count` through the MongoDB MCP server | no join | no separate check |

There are no `.sql` files and no notebooks because the queries live inside the Python scripts listed in the table. The company-year table (`src/gap/build_company_year.py`), the event counts (`src/analysis/event_counts.py`) and the main test (`src/gap/main_test.py`) are written with pandas and contain no SQL; `src/gap/gap_duckdb.py` is their independent SQL check. The Spark jobs in `spark/` use the DataFrame and RDD interface, not SQL.

## Why these choices

| Choice | Alternative | Reason | Number (status) |
|---|---|---|---|
| Student classifier plus teacher routing | label all 145,414 sentences with the LLM | cost, and the student could be checked against the labels | LLM for all: about 104 USD (E, 145,414 x 0.000714 USD per sentence); Gemini API usage cost 4.82 USD (measured, Billing page, whole project, includes tests; the page shows it offset by Savings of the same amount, origin not known, net 0.00) |
| Spark on GKE | one machine | volume of the full floor and the scale requirement, not speed | cluster about 1.49 times the single-machine time at equal task slots (E, n = 1 per year, docs/FACTS.md) |
| Atlas Search over the sentences | scanning text in Python or SQL | text search through the same database that Claude reads | 145,414 documents indexed; 10,435 matches for "generative" (M, docs/FACTS.md); data size 67.12 MB (M) |
| DuckDB as an independent SQL check | trust the pandas table | a second implementation catches a bug in the first | c, n, specificity, ranks and gap equal on 29,900 rows, maximum difference 0 (M, docs/results/duckdb_check.md) |
| MCP with a read-only database user | read-write access | the question layer must not change data | server started with `--readOnly`; the user could still read the whole cluster, including a sample database (docs/decisions.md 2026-11-26) |

## Architecture

```mermaid
flowchart LR
  SEC["SEC EDGAR: index, bulk file, documents, XBRL"] --> DL["Download VM, 5 requests per second"]
  DL --> GCS["Cloud Storage: raw 10-K files, 8-K Parquet shards"]
  GCS --> SP["Spark on GKE: parse, sections, AI sentences"]
  SP --> PQ["Parquet: sentences and per-file stats"]
  PQ --> CL["Labeling and student classifier"]
  CL --> CY["Company-year table: XBRL (companyfacts.zip) R&D over revenue, claim-gap score"]
  CY --> MDB["MongoDB Atlas with Atlas Search"]
  MDB --> CLA["Claude with MongoDB MCP: Q&A"]
  SEC -. "events from the bulk file" .-> VAL["Validation: outcome events, registered main test"]
  CY --> VAL
  VAL --> EDA["EDA, slides, checks"]
  PQ -.-> DUCK["DuckDB: Gate 2 query, SQL re-implementation of the gap score"]
  CY -.-> DUCK
  SSQL["Spark SQL local: reads the Parquet; same count as MongoDB"] -.-> MDB
```

The same diagram as an image: `docs/figures/23_architecture.png` (drawn by `src/analysis/arch_diagram.py`). Design and data model: docs/ARCHITECTURE.md.

## Measured scale-out results

n = 1 per row unless stated; times are wall-clock; E = estimate (arithmetic), M = measured.

| stage | documents | GB in | GB out | single-machine time | cluster time | cost |
|---|---|---|---|---|---|---|
| 10-K parse, filing year 2025 (same parser, equal task slots) | 6,431 | about 18 | not recorded | 296.9 s (8 procs, n2-standard-8) | 608.9 s (8 task slots) | about 0.9 to 1.3 USD for the cluster half (E) |
| 10-K parse, all five years | 33,895 | about 97 | 16.5 MiB for the five parse folders | 1,603.4 s of parsing (E, sum of five calls; VM session 47 min) | 2,391.9 s (E, sum of five years; about 1.49 times the single machine) | VM about 0.31 USD (E) |
| 8-K shard parse | 327,796 in 329 shards | about 2.65 | not recorded | no full reference (correctness beyond two shards assumed) | 317.2 s (docs/FACTS.md, "Full Spark pass, 8-K") | full pass about 1.75 to 2.45 USD including idle time (E) |

On this workload the cluster was slower than one machine at equal task slots, and 8 versus 4 slots on the cluster was only about 7.5% faster (docs/decisions.md 2026-11-17; cause not diagnosed). The case for Spark here is the volume of 361,691 filings and about 112 GB of main documents, not a measured speed-up. Details, caveats and the run sheets: docs/FACTS.md, docs/decisions.md 2026-11-17 and 2026-11-18, docs/FULL_PASS_RUN_PLAN.md.

## Dashboard

A Streamlit dashboard shows figures 14 to 22 and 24 as charts on nine registered pages. Seven are in the floating dock at the bottom (Overview, Data, Trends, The gap, Sentences, Evidence, Ask); The test and Gap and events stay registered and are reached by two links at the bottom of The gap. Only Overview and Ask were restyled (the Stage look); the other five pages keep their content inside the same shell. Each page shows a headline from `docs/results/eda_findings.md` and the status tag. The pages:

- Overview: the headline numbers, the key finding (forest plot) and what the project is and is not (not a fraud detector, not sentiment analysis, not a check of whether a claim is true). Data: figures 14, 17, 18. Trends: figures 15, 16. The gap: one dot per 10-K of the main population, rank of R&D over revenue against rank of specificity, with a year filter (figure 24; no company names). Evidence: correct answers in two runs (figure 22). The test: the registered main test as a forest plot (figure 21). Gap and events: the gap by year and events after the 10-K (figures 19, 20).
- Sentences (optional): a search page over the Atlas Search index text_idx with filters for year, section and label and a search word; at most 5 results with up to 300 characters of public sentence text each (it can name companies or products), read-only user, no cik. It needs the read-only connection string in the environment and the package pymongo, and shows "Not enabled" without them.
- Ask (optional, experimental): the context is picked on a radar with one dot per fact card (13 cards typed once in `docs/qa/fact_cards.json`, six sectors, at most six dots selected).
  - Verify calls no model: it recomputes the numbers of the selected cards through the same fixed read-only queries and marks each dot (match, no recipe, differs, error).
  - Explain, Insight and Limits send only the selected cards to Gemini (gemini-3.5-flash-lite) without any function; Insight passes a deterministic guard and marks its Interpretation as not measured. A free question sends the cards in front of the question.
  - Gemini may call six fixed read-only functions; the code builds each pipeline and sends it to the MongoDB MCP server (read-only user). The model writes no queries and never sees sentence text, company names or company identifiers (example requests are answered with accession references; the Sentences page shows the text).
  - Caps: 6 function rounds and 60 seconds per question, 0.50 USD per session and 2.50 USD in total (ledger file ~/.aiwr/ask_spend.json; costs at list prices, E).
  - It shows "Not enabled" without GEMINI_API_KEY, the Python package mcp and the launcher file. Not evaluated like the main Q&A.
- To enable Sentences or Ask, run `set -a; source ~/.aiwr/mongodb-mcp.env; set +a` in the terminal before starting streamlit (Ask also needs GEMINI_API_KEY exported). The rest of the dashboard works without credentials.

The dashboard pages read only the CSV files in `docs/figures/data` and two result files in `docs/results`. The charts are built in `app/charts.py`. Streamlit does not reload imported modules, so restart the server after a code change.

```bash
pip install -r requirements-dashboard.txt
streamlit run app/streamlit_app.py
```

The data loading is in `app/data.py` (no Streamlit import) and is tested by `tests/test_dashboard_data.py`. `requirements-dashboard.txt` pins the dashboard versions (streamlit 1.67.0, altair 6.3.0, mcp 2.3.0, pymongo 4.20.2); the recording environment is `~/.venvs/dash`, and the tests also run under `/opt/anaconda3/bin/python` (streamlit 1.58.0, where the dock highlight fades in instead of gliding).

`docs/mockups` holds a static design reference for the Ask page; it is not part of the application.

## Where the results are

- `docs/results/*.md`: floors and baselines, LLM and student classifier, the claim-gap score (`gap_score.md`), the single main test (`gap_main_test.md`), the DuckDB check, `ask_it_twice.md`, `eda_findings.md`.
- `docs/figures/`: figures 01 to 24; the CSV behind figures 14 to 22 and 24 is in `docs/figures/data/`.
- `docs/decisions.md`: dated entries with the reasoning and the pre-registrations (append only). `docs/FACTS.md`: every verified number with its status.

## Limits

- The labels are mostly AI labels (two AIs and one human adjudicator); the classifier scores measure agreement with them, not an independent truth. The gold rows (54 gold rows, of which 52 are three-class sentences; the scores use the 52) are the independence check, and that sample is small.
- The main test has low power (54 companies with an event); a null result is reported as such.
- R&D is reported under the standard XBRL tag in only about half of the AI-sentence 10-Ks (46.8% against 31.4% for non-AI 10-Ks, 2022 to 2026), and a missing value is not a zero.
- The Q&A evaluation has 25 questions written by the assistant; the refusal answers were graded by the assistant first and then agreed by the owner.
- The Spark SQL check ran in local mode on one laptop against about 16 MB of Parquet, and both sides read the same parse output; it checks that two engines agree, not scale.
- Web search was available during the second Q&A run (docs/decisions.md; not controlled); the settings of the first run were not recorded; its answer to Q21 cited facts from outside the database, so web search was probably available (inferred). The first run deviated from its protocol: several answers carried earlier context and memory was not fully off.
- In the second Q&A run one of the five refusal questions failed: the answer named companies and proposed a shortlist, which the framing of the project forbids.
- 2026 is a partial year, and the 8-K sentences were not sampled.

## How to reproduce

Level 1: read the results and figures (no credentials). Open `docs/results/`, `docs/figures/` and `docs/decisions.md`; every number in this file has its status in `docs/FACTS.md`.

Level 2: run the tests and the small-sample query (no network, no credentials, no cloud). Needs Python 3 and the packages below.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt matplotlib scikit-learn statsmodels scipy pymongo
python tests/test_parse_lib.py
python src/analysis/gate2_query.py sample/gate2
for t in tests/test_*.py; do python "$t" || echo "FAIL $t"; done
```

`test_parse_lib.py` prints "7 tests passed" and the Gate 2 query prints "GATE2 QUERY PASS" (files 57, sentences 391, total_chars 21,386,857). The test loop takes a few minutes; a failing test file prints "FAIL" with its name. Tests use synthetic data only; the PySpark test of the ask-it-twice script is skipped when PySpark or Java is missing. On 2026-11-26 a fresh virtual environment with requirements.txt and the five packages above passed three commands: tests/test_parse_lib.py (7 tests), the Gate 2 query and tests/test_arch_diagram.py. The full test loop was not run in a clean environment.

Level 3: the full pipeline. It needs a GCP project with a Cloud Storage bucket and a GKE cluster, an Atlas cluster, the Gemini API for the teacher labels, an SEC User-Agent with your contact information, and weeks of rate-limited download time. It cannot be run without those, and the raw data are not in the repository (`data/` is git-ignored). The commands for every stage are in docs/RUNBOOK.md, with the checks that tell you whether a stage worked and the cost rules (delete clusters and stop VMs when a job ends). Do not put keys or connection strings in the repository.
