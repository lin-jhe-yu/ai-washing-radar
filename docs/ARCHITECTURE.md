# Architecture

Status tags: [built], [partly built], [planned]. Numbers and their status are in docs/FACTS.md.

## Pipeline
Status as of 2026-11-26 (facts and dates: docs/FACTS.md, docs/decisions.md).

    SEC (index, bulk submissions, documents, XBRL company facts)
      -> download on a small VM, 5 requests per second            [built, done for 2022 to 2026]
      -> Cloud Storage: raw/10-K objects, raw8k Parquet shards    [built]
      -> Spark on GKE: parse, sections, AI sentences              [built: 33,895 10-Ks and 327,796 8-Ks parsed]
         cross-year passage diff (MinHash LSH)                    [not built]
      -> Parquet (sentences, per-file stats)                      [built]
      -> labeling and student classifier (concrete, vague, risk)  [built: Gemini teacher labels, embedding student, routing]
      -> company-year table with XBRL R&D over revenue and the claim-gap score  [built: 29,900 rows; DuckDB re-implementation checked]
      -> MongoDB Atlas: 145,414 sentences with a text index, company-year table  [built; no vector index for the full corpus]
      -> Claude over the MongoDB MCP server: Q&A (read-only user)  [built and evaluated on 25 questions]
      -> validation: outcome events and the registered main test   [built, one run]
      -> EDA figures, slides, Streamlit dashboard                  [figures built; dashboard built, slides not built]
    A minimal Streamlit dashboard (app/streamlit_app.py) reads only the CSV files in docs/figures/data and needs no credentials.
    Airflow, Pub/Sub and Neo4j were not used.

Diagram (the same as docs/figures/23_architecture.png, drawn by src/analysis/arch_diagram.py; README.md has the same block):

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

## Tools and their jobs
| Tool | Job | Why | Status |
|---|---|---|---|
| Cloud Storage | raw documents, shards, Spark output | cheap, durable, readable in parallel by many workers; raw HTML does not belong in a database | used |
| Spark on GKE | batch parse of the whole corpus (33,895 10-Ks, 327,796 8-Ks), compared with the single-machine parser | the main proof of scale; the cluster size is capped by the 12 vCPU quota | used; the cluster was slower than one machine at equal task slots (docs/FACTS.md) |
| Parquet and DuckDB | the Gate 2 slice query; the company-year and event steps re-implemented in SQL and checked against pandas | columnar files and SQL on one machine for aggregates | used for checks; the main table is built in pandas |
| MongoDB Atlas (free tier, 512 MB) | 145,414 sentences with text and a text Search index, company_year (29,900 documents), MCP queries | flexible documents, Atlas Search, access by Claude through MCP; the sentences fit as text (data size 67.12 MB), the full corpus does not fit with vectors | used |
| Claude over MCP | cited question answering | the access layer; 25 fixed questions with expected answers computed in DuckDB: run 2 correct 23 of 25 | used |
| Spark SQL (local mode) | the ask-it-twice check against a MongoDB aggregation | two class tools, one number | used once (docs/results/ask_it_twice.md) |
| Streamlit, run locally (app/streamlit_app.py) | dashboard | shows the findings | not deployed to Cloud Run |
| Airflow, Pub/Sub, Neo4j | minimal DAG, replay demo, graph | listed in the plan as lower priority | not used |

## Data model (grain and key)
| Table | Grain | Key | Status |
|---|---|---|---|
| filings | one distinct filing | accession | built (download manifest, bulk table) |
| filing_registrants | one filing and one registrant (joint filings repeat) | accession, cik | built (rows of filings.parquet) |
| entities | one registrant with SIC and fiscal year end | cik | built |
| sections | one 10-K and one item (1, 1A, 7) | accession, item | built (length and AI count per section in the per-file stats of the parse output) |
| ai_sentences | one AI sentence in one section | accession, section, sentence number | built (145,414 sentences of 10-Ks 2022 to 2026 in the parse output and in Atlas; the 7,932 8-K sentences are counted but not sampled) |
| sentence_labels | one labeled sentence | sentence id | built (256 hand-labeled rows; student and teacher labels for all 145,414 sentences in the routed file) |
| company_year | one operating-company 10-K | accession | built (29,900 rows, join (a) by accession, with the claim-gap score for the main population of 3,622 10-Ks; the registered design joins the 10-K's own reported values, not a join on the filing year) |
| xbrl_facts | one concept, one period, one company | cik, concept, period | not stored as a table: values are read from companyfacts.zip (1.43 GB, never unzipped) into company_year columns |
| passage_diff | one added or removed passage between consecutive years | cik, fiscal period, passage hash | not built |
| outcome_events | one later event (Item 4.02, NT 10-K, 10-K/A) | accession | computed from the filings table by src/analysis/event_counts.py and the main-test script; no stored table |
Rules: asset-backed issuers (SIC 6189) are excluded from company_year and blank-check companies are flagged; a joint filing is assigned to its lowest CIK and the others stay in filing_registrants.

## Analysis (status 2026-11-26)
- Classifier: a rule baseline, sentence embeddings with logistic regression, and an LLM with the labeling guideline. Evaluate on the 256 labels with groups by filing or company, per section.
  Run strict and loose versions for the 17 rows tagged generic_capability. Measure the API cost per sentence before any full run.
- Gap: claim intensity (for example the share of concrete sentences in Business and MD&A, kept apart from Risk Factors) against XBRL proxies such as R&D and capex. R&D alone is not enough.
- Validation: later outcomes (Item 4.02 for operating companies, NT 10-K, 10-K/A) with time-based splits. A null result is acceptable if its limits are reported.
- Ask it twice: one key number computed with Spark SQL and with a MongoDB aggregation, and the two must agree. [done 2026-11-26: all 15 year-by-section cells and the total agree; decisions.md "Ask it twice: Spark SQL and MongoDB aggregation"]
- The classifier, the gap, the validation and the Q&A evaluation described above are built and measured; see docs/STATUS.md for results and docs/results/ for the reports.

## Scale argument and what is measured
- Ingest is limited by the SEC rate, not by compute: 4.99 requests per second achieved; one request per filing gives about 20 hours for the 361,691 filings of the floor (estimate).
- Parsing alone is cheap: about 0.075 s per 10-K, about 1.3 core-hours for all 10-Ks (estimate). One machine can parse them. Do not claim otherwise unless it is measured. [superseded, see decisions.md 2026-11-10: measured about 0.28 core-seconds per 10-K, about 2.6 core-hours for 33,895 10-Ks]
- Data volume: about 112 GB of main documents for the floor against 16 GB of laptop memory (estimate). Workers read from Cloud Storage in parallel.
- The 8-K documents are packed in shards of 1,000 filings (about 8 MB each) to avoid the small-file problem of 330,000 files.
- Cluster limits: 12 vCPU in total; two n2-standard-4 nodes give 4 task slots next to the driver and system pods. The cluster may not beat one machine at equal slots; a fair comparison on the
  6,431 filings of 2025 is planned and whatever is measured gets reported. The heavier stages (passage diff, joins) carry the argument for Spark.
- Spark on GKE ran on 57 filings (80 s end to end, 31 s in the job, with the old parser). Fixed costs dominate at that size.

## Known limitations
- Keyword matching finds AI sentences; it misses other wording, so shares are lower bounds.
- Section extraction: 97% for Items 1 and 7 and 90% for Item 1A on operating companies in the dev sample; smaller reporting companies often omit risk factors.
- 220 main documents are plain text and are not parsed yet. Some filings point to exhibits for Item 7.
- The labeled set is hand-balanced and small (111 sentences decide concrete versus vague in Business and MD&A); labelers other than the owner are AIs.
- Dev-sample shares have wide intervals (about 50 filings per year).
