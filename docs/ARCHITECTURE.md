# Architecture

Status tags: [built], [partly built], [planned]. Numbers and their status are in docs/FACTS.md.

## Pipeline
    SEC (index, bulk submissions, documents)
      -> download on a small VM, 5 requests per second            [built]
      -> Cloud Storage: raw/10-K objects, raw8k Parquet shards    [built, 8-K in progress]
      -> Spark on GKE: parse, sections, AI sentences              [partly built]
         later: cross-year passage diff (MinHash LSH), XBRL join  [planned]
      -> Parquet -> DuckDB features and the company-year table    [planned]
      -> sentence classifier (concrete, vague, risk, not_ai)      [planned]
      -> MongoDB Atlas: sentences, Atlas Search, vector search    [planned]
      -> Streamlit dashboard and Claude over the MongoDB MCP server [planned]
    Airflow (a minimal DAG for downloads and runs) and a Pub/Sub replay demo show that the pipeline stays current [planned, lowest priority].

## Tools and their jobs
| Tool | Job | Why |
|---|---|---|
| Cloud Storage | raw documents, shards, Spark output | cheap, durable, readable in parallel by many workers; raw HTML does not belong in a database |
| Spark on GKE | batch parse of the whole corpus, passage diff, joins | the main proof of scale; the cluster size is capped by the 12 vCPU quota |
| Parquet and DuckDB | features, company-year table, analysis SQL | columnar files and SQL on one machine for aggregates |
| MongoDB Atlas (free tier, 512 MB) | sentences with text, search and vectors, MCP queries | flexible documents, Atlas Search and Vector Search, access by Claude through MCP; only a subset fits |
| Claude over MCP | cited question answering, possibly sentence classification | the access layer; its answers are checked on 20 to 30 questions |
| Streamlit on Cloud Run | dashboard | shows the findings |

## Data model (grain and key)
| Table | Grain | Key | Status |
|---|---|---|---|
| filings | one distinct filing | accession | built (download manifest, bulk table) |
| filing_registrants | one filing and one registrant (joint filings repeat) | accession, cik | built (rows of filings.parquet) |
| entities | one registrant with SIC and fiscal year end | cik | built |
| sections | one 10-K and one item (1, 1A, 7) | accession, item | partly built (length and AI count per section) |
| ai_sentences | one AI sentence in one section | accession, section, sentence number | partly built (dev sample and Spark output) |
| sentence_labels | one labeled sentence | sentence id | built (256 rows) |
| company_year | one operating company and one fiscal year (by reportDate) | cik, fiscal period | planned |
| xbrl_facts | one concept, one period, one company | cik, concept, period | planned (companyfacts, 1.41 GB) |
| passage_diff | one added or removed passage between consecutive years | cik, fiscal period, passage hash | planned |
| outcome_events | one later event (Item 4.02, NT 10-K, 10-K/A) | accession | source built, table planned |
Rules: asset-backed issuers (SIC 6189) are excluded from company_year and blank-check companies are flagged; a joint filing is assigned to its lowest CIK and the others stay in filing_registrants.

## Planned analysis
- Classifier: a rule baseline, sentence embeddings with logistic regression, and an LLM with the labeling guideline. Evaluate on the 256 labels with groups by filing or company, per section.
  Run strict and loose versions for the 17 rows tagged generic_capability. Measure the API cost per sentence before any full run.
- Gap: claim intensity (for example the share of concrete sentences in Business and MD&A, kept apart from Risk Factors) against XBRL proxies such as R&D and capex. R&D alone is not enough.
- Validation: later outcomes (Item 4.02 for operating companies, NT 10-K, 10-K/A) with time-based splits. A null result is acceptable if its limits are reported.
- Ask it twice: one key number computed with Spark SQL and with a MongoDB aggregation, and the two must agree.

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
