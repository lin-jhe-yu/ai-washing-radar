# Check-in deck plan (slides due Mon 2026-11-16 23:59 CT; present Tue 2026-11-17)

The check-in is graded on a data model that is proper and sufficient for the problem, and on real progress that can be shown, not on plans. Upload PDF or PPTX. Four things to cover:
the data model, what is built so far, what the data has shown, and what is not working yet with the plan for the rest.

Suggested slides (about 8 plus an appendix)
1. Problem and readers: AI claims versus what the financials show; never an accusation; why it matters.
2. Sources and scale: 47,336 distinct 10-Ks and 471,169 8-Ks (2020 to 2026), about 112 GB of main documents for the 2022 to 2026 floor; rights and the SEC rate limit; figure 01.
3. Data model: tables, grain and key (docs/ARCHITECTURE.md); the accession to registrants bridge for joint filings; the fiscal-period join. This slide is the center of the grading.
4. Pipeline as built: SEC lists, VM downloader, Cloud Storage, Spark on GKE, Parquet; what runs now (the 8-K download) and what was measured.
5. Data surprises that shaped the design: asset-backed issuers 11.5% of 10-Ks (figure 12), 83% of 10-Ks cover the previous fiscal year (figure 04), joint filings repeat an accession.
6. A data-quality find and fix: source line wraps hid headings; extraction 88/83/87% to 97/90/97% on operating companies (figure 13); regression tests.
7. First results: share of operating-company 10-Ks with AI language 15, 4, 19, 18, 31, 62, 76% (2020 to 2026) with wide intervals (figure 07); labels and agreement (figure 11).
8. What is not working yet, risks and the plan to Dec 11: classifier baselines and API cost, single machine versus cluster, XBRL join and gap, validation events (figure 03), Atlas Search limits, Airflow and Pub/Sub priority.
Appendix: figures 02, 05, 06, 09, 10; the labeling guideline; the gates and their status.

Rules for the slides: no keys, passwords, tokens or connection strings; no personal e-mail; say measured, estimated or assumed; the share in figure 07 counts mentions of AI, not how specific the claims are, and it is a lower bound.
Before the deck: re-check docs/FACTS.md numbers and the Billing report, and add the single-machine versus cluster result if it exists by then.
