# AI-Washing Radar

AI-Washing Radar is the final project for UChicago ADSP 32030. It is a scalable pipeline over SEC 10-K and 8-K filings (2020 to Oct 2026) plus XBRL company facts. The pipeline finds AI-related sentences, tags the sections they appear in, classifies them as concrete or vague, builds a company-year "gap" score against XBRL financials, and serves the results through Streamlit and Claude over MongoDB MCP. The planned stack is Airflow, Spark on GKE, MongoDB Atlas, Pub/Sub, Parquet with DuckDB, and Streamlit on Cloud Run.

## Framing

- The project quantifies a gap between what companies say and what their financials show.
- It never claims fraud.
- It is not sentiment analysis.
- The classifier measures claim specificity, not truth.

## Status

### Week B (Nov 2 to 8)

- [ ] 

## Architecture

_Placeholder._

## Measured scale-out results

| stage | documents | GB in | GB out | single-machine time | cluster time | cost |
|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |

## Data sources and rights

_Placeholder._
