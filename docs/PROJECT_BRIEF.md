# Project brief

## Problem and readers
Public companies disclose a lot of text in SEC filings and most of it is never analyzed systematically. Language about AI in 10-Ks went from a few percent of filings
in 2019 to about half in 2025 (pilot, lower bound). Readers such as equity-research, credit and compliance analysts cannot tell which AI statements are substantive.
The project quantifies how specific each company's AI claims are and compares that with what the financials show. It reports a gap and its validation. It never
accuses a company of fraud and it is not sentiment analysis. The classifier measures how specific a claim is, not whether it is true.

## What the pipeline does
1. Lists every 10-K and 8-K (2020 to 2026) and downloads the main documents to Cloud Storage.
2. Parses 10-Ks into Item 1 (Business), Item 1A (Risk Factors) and Item 7 (MD&A) and finds AI sentences with a keyword list.
3. Classifies each sentence as concrete, vague or risk (not_ai catches keyword false matches).
4. Aggregates to a company-year score (one row per operating-company 10-K, about 41,900 filings over 2020 to 2026) and joins XBRL facts on the fiscal period.
5. Compares claim intensity with XBRL proxies (R&D, capex) to get a gap score. R&D alone is not enough: R&D and revenue are both reported for 42.3% of AI-sentence 10-Ks (2022 to 2026, join by accession, M, docs/results/xbrl_coverage.md).
6. Finds passages added or removed between years (MinHash LSH).
7. Validates the gap against later outcomes with time-based splits. Candidate outcomes: 8-K Item 4.02 (non-reliance), NT 10-K (late filing), 10-K/A.
8. Serves results through a Streamlit dashboard and Claude over the MongoDB MCP server with cited answers.

Labels (guideline v0.5, docs/labeling_guideline.md):
- concrete: an actual action, product, capability or result of the company's own AI, at any level of detail.
- vague: only intent, aspiration, buzzwords, market statements or a bare "we use AI".
- risk: a risk, an uncertainty, legal or regulatory exposure, or the regulatory environment.
- not_ai: a keyword false match.

## Data and rights
SEC EDGAR is public. Fair access: at most 10 requests per second and a User-Agent with contact information. Sources: the full-index and the bulk submissions file (lists,
form types, items, report dates), main documents of 10-K and 8-K, XBRL companyfacts (1.41 GB compressed; downloaded 2026-11-24, 1,429,204,054 bytes), and the submissions API for a time-boxed
live feed demo. Asset-backed issuers (SIC 6189) are excluded from the company-year panel; blank-check companies are flagged.

## Tools
The assignment counts MongoDB Atlas (including Atlas Search), Spark, Kubernetes on GKE, DuckDB and Claude with the MongoDB MCP server; at least three must work end to end.
Plan: Cloud Storage for raw files, Spark on GKE for the batch parse, passage diff and joins, Parquet and DuckDB for features, Atlas for sentences and search, Claude over MCP
for cited Q&A, Streamlit on Cloud Run for the dashboard. Airflow (minimal DAG) and Pub/Sub (replay demo) are lower priority and not on the assignment's counted list.

## Scale argument (be honest)
The main proof of scale is a batch Spark pass over the whole corpus: the floor is 361,691 filings and about 112 GB of main documents, about 7 times a 16 GB laptop's memory.
Record per stage: documents, GB in and out, wall-clock time and cost, for one machine versus the cluster, in one table. Do not claim that one machine cannot do it unless it was
measured. Downloading is limited by the SEC rate, not by compute. Parsing alone is cheap (about 0.075 s per 10-K; superseded, see decisions.md 2026-11-10), so the heavier stages (cross-year passage diff, XBRL join)
and data volume carry the argument. The stream only shows that the pipeline stays current.

## Gates
| Gate | Criteria | Fallback | Status |
|---|---|---|---|
| 1 Labels (week B) | labels can be applied consistently | collapse to concrete and vague | PASS 2026-11-08 |
| 2 Minimal end-to-end flow (week C) | one small slice flows from download to a stored, queryable result | cut to 2022 and later, simple poller instead of streaming | PASS 2026-11-16 |
| 3 Corpus floor (week E) | full-scale run covers at least filing years 2022 to 2026 (361,691 filings, about 112 GB) | cut other things first (Neo4j, dashboard polish), never the corpus | PASS 2026-11-18 (10-K and 8-K floors processed by Spark, errors 0; limits in decisions.md 2026-11-18) |

## Schedule
A (Oct 26 to Nov 1) setup. B (Nov 2 to 8) labels and agreement. C (Nov 9 to 15) classifier baselines, minimal flow, Spark smoke test, check-in deck.
D (Nov 16 to 22) present, search indexes, first full-scale Spark runs, single machine versus cluster. E (Nov 23 to 29) classify, XBRL features, company-year table, gap v1,
ask-it-twice, EDA, Gate 3. F (Nov 30 to Dec 6) passage diff, validation, MCP Q&A with 20 to 30 evaluation questions, dashboard; feature freeze Dec 4.
G (Dec 7 to 11) replay demo, report, README with architecture diagram, recording, submit. Current dates are in docs/STATUS.md.

## Assignment requirements (what the final project must show)
Business problem; named sources with size and rights; big data; EDA (shape, distributions, missing values, outliers, surprises); complex queries with checked numbers; an end-to-end
pipeline with at least three class tools; visual findings and a demo; a short explanation of why scale-out; the right store for each data type; search or streaming; an AI step whose
output is checked; "ask it twice" (one key number computed two ways that agree, here Spark SQL versus a MongoDB aggregation).
Rubric (200 points): business problem 20, data sources and challenges 20, EDA 40, queries and technical work 40, architecture and pipeline 40, findings and presentation 40.
No keys, passwords, tokens or connection strings in the repo, the zip, the slides or the recording.
