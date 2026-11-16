# Check-in deck plan (slides due Mon 2026-11-16 23:59 CT; present Tue 2026-11-17)

The check-in is graded on a data model that is proper and sufficient for the problem, and on real progress that can be shown, not on plans. Upload PDF or PPTX. Four things to cover:
the data model, what is built so far, what the data has shown, and what is not working yet with the plan for the rest.

Suggested slides (about 8 plus an appendix)
1. Problem and readers: AI claims versus what the financials show; never an accusation; why it matters.
2. Sources and scale: 47,336 distinct 10-Ks and 471,169 8-Ks (2020 to 2026), about 112 GB of main documents for the 2022 to 2026 floor; rights and the SEC rate limit; figure 01.
3. Data model: tables, grain and key (docs/ARCHITECTURE.md); the accession to registrants bridge for joint filings; the fiscal-period join. This slide is the center of the grading.
4. Pipeline as built: SEC lists, VM downloader, Cloud Storage, Spark on GKE, Parquet. The 8-K download is finished, not running: 327,796 filings in 329 shards, 0 failed, about 18.3 h (E, arithmetic), 4.97 requests per second (M). With the 10-Ks the corpus floor is 361,691 filings in Cloud Storage (M).
   Single-machine baseline on the 6,431 10-Ks of 2025 (n2-standard-8, same parser): 4 procs 449.3 s, 8 procs 296.9 s, identical results (M, one run each). The cluster half is not measured yet.
   (Superseded 2026-11-12, kept for the record: 4. Pipeline as built: SEC lists, VM downloader, Cloud Storage, Spark on GKE, Parquet; what runs now (the 8-K download) and what was measured.)
5. Data surprises that shaped the design: asset-backed issuers 11.5% of 10-Ks (figure 12), 83% of 10-Ks cover the previous fiscal year (figure 04), joint filings repeat an accession.
6. A data-quality find and fix: source line wraps hid headings; extraction 88/83/87% to 97/90/97% on operating companies (figure 13); regression tests.
7. First results: (a) share of operating-company 10-Ks with AI language 15, 4, 19, 18, 31, 62, 76% (2020 to 2026) with wide intervals (figure 07); labels and agreement (figure 11). Figure 07 counts mentions of AI, not how specific the claims are, and it is a lower bound.
   (b) Classifier results, grouped by company: n = 234 labeled sentences from 97 companies (M), 5-fold grouped cross-validation, median over 10 seeds, bootstrap by company (2,000 resamples, seed 0). Nothing is tuned; all models are baselines (source: docs/results/floors.md and baselines.md).

   | model | accuracy % | macro-F1 % | macro-F1 95% bootstrap interval | label |
   |---|---|---|---|---|
   | majority class (floor) | 49.1 | 22.0 | 19.8 to 24.2 | M |
   | section rule (floor) | 68.8 | 51.4 | 47.5 to 55.0 | M |
   | A rule, unfitted | 66.2 | 62.1 | 54.4 to 68.9 | M |
   | B TF-IDF + logistic regression, text | 73.1 | 67.8 | 62.1 to 77.1 | M |
   | C B plus section | 70.5 | 62.9 | 56.9 to 70.4 | M |

   Paired macro-F1 difference to the section rule, median over seeds: B +16.4 points, C +11.4 points (M). Model C (with section) is not better than B (macro-F1 62.9% against 67.8%); this is a description, no cause is claimed. The intervals are wide and overlap, so the order of B and C is not established.
   (Superseded 2026-11-12, kept for the record: 7. First results: share of operating-company 10-Ks with AI language 15, 4, 19, 18, 31, 62, 76% (2020 to 2026) with wide intervals (figure 07); labels and agreement (figure 11).)
8. What is not working yet, risks and the plan to Dec 11 (updated 2026-11-12):
   - Hard question D (concrete versus vague inside Business and MD&A, n = 102, 51 companies, M): median accuracy 52.9% against 56.9% for the training-majority floor; median macro-F1 52.2% against 36.2% for that floor. Too small to conclude.
   - The Spark job reads whole files only (binaryFiles) and cannot read the 8-K Parquet shards yet (checked in spark/parse_job.py, M).
   - Cluster versus single machine: the single-machine half is measured (slide 4); the cluster half on the same 6,431 filings is not yet measured.
   - Atlas Search and Vector indexes and the 512 MB free-tier capacity are unverified.
   - Gate 2 (minimal end-to-end flow) was planned for 2026-11-15 and is not reached. Fallback: cut to filing years 2022 and later with a simple poller instead of streaming.
   - Gap score, XBRL join and validation have not been started. Validation events are few (figure 03).
   - Embeddings and LLM classifier baselines and the Claude API cost per sentence are not measured yet. Airflow and Pub/Sub have the lowest priority.
   (Superseded 2026-11-12, kept for the record: 8. What is not working yet, risks and the plan to Dec 11: classifier baselines and API cost, single machine versus cluster, XBRL join and gap, validation events (figure 03), Atlas Search limits, Airflow and Pub/Sub priority.)
Appendix: figures 02, 05, 06, 09, 10; the labeling guideline; the gates and their status.

Rules for the slides: no keys, passwords, tokens or connection strings; no personal e-mail; say measured, estimated or assumed; the share in figure 07 counts mentions of AI, not how specific the claims are, and it is a lower bound.
Before the deck: re-check docs/FACTS.md numbers and the Billing report, and add the single-machine versus cluster result if it exists by then.

Numbers that must still be re-checked before upload
- The Billing figure for the benchmark VM and the download VM: the owner will supply it; every cost in FACTS.md is still E (list prices).
- Everything labeled E: the 8-K download duration (about 18.3 h, arithmetic), the roughly 112 GB and 158 GB of raw main documents, the core-seconds per 10-K, and any extrapolation from the single-machine runs.
- The single-machine times are one run each (n = 1); say so on the slide.
- The classifier numbers come from n = 234 sentences and a hand-balanced label set, not corpus shares; say that the intervals are wide.
