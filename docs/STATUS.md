# Status (read this first)

Last updated: 2026-11-10 (Tuesday). Update this file at the end of every session.

## Key dates (US Central time)
- Mon 2026-11-16 23:59: check-in slides due (10 pts). Present in class on Tue 2026-11-17.
- Thu 2026-11-26: Thanksgiving. Fri 2026-12-04: feature freeze. GCP work finished by 2026-12-09.
- Fri 2026-12-11 23:59: final submission (200 pts): GitHub link, README, zip, recording of about 10 minutes.
- The GCP free trial ends 2027-01-01 (credit left about $262 of $300 on 2026-11-08).

## Where we are (week C of weeks A to G)
Gate 1 (labels): PASS on 2026-11-08. Gate 2 (minimal end-to-end flow, end of week C): not reached yet. Gate 3 (corpus floor): in progress.

Done
- Sources and counts verified: the SEC full-index and the bulk submissions file agree on distinct filings (docs/FACTS.md).
- Download manifest for 518,505 distinct 10-K and 8-K filings with one URL each, in five phases.
- Phase 1 downloaded: 33,895 10-K main documents (filing years 2022 to 2026, about 97 GB) in Cloud Storage; every manifest row is present.
- Shared parser fixed (source line wraps) with 7 regression tests. Extraction success on operating companies in the dev sample: about 97% for Items 1 and 7, 90% for Item 1A.
- Dev corpus of 469 filings, 1,587 AI sentences, 256 labeled sentences (guideline v0.5, adjudication log), 13 EDA figures.
- Spark on GKE ran a parse job on 57 filings (with the old parser). Image spark-parse:v2 (fixed parser) is built but not yet run on the cluster.
- Single-machine baseline script src/parse/local_parse.py validated locally on 57 filings.
- Repo memory documents written (CLAUDE.md, STATUS, FACTS, PROJECT_BRIEF, RUNBOOK, LESSONS, ARCHITECTURE). Cold-start tests in Claude Code passed: CLAUDE.md and STATUS.md load automatically; the framing, status, runbook and architecture questions were answered from the repo alone.
- The claude.ai project "scalable data final project" has the project instructions (docs/ONBOARDING_PROMPT.md) and a synced copy of the key files. A new chat read STATUS.md (last updated 2026-11-10) and answered correctly. The GitHub connector tool of a chat still returns 404 for the private repository; syncing the files into project knowledge replaces it. Click "Sync now" after pushes.

Running now
- 8-K download (phases 2 and 3: 327,796 filings in 329 Parquet shards of 1,000) on VM aiwr-dl (e2-standard-2, zone us-central1-a), tmux session s8k.
  Started 2026-11-10 at about 16:27 (VM clock), expected about 18.2 hours at 5 requests per second.
- Output: gs://<bucket>/raw8k/v1-s1000/phase2 and phase3 (bucket name is aiwr-<project id>). Log on the VM: ~/phase23.log.
- Check progress: `gcloud compute ssh aiwr-dl --zone us-central1-a --command "tail -n 2 phase23.log"`. Fallback: the SSH button in the console, then `tail -n 2 ~/phase23.log`.
  Healthy means about 4.9 to 5.0 filings per second and fail 0.
- Pause: `tmux attach -t s8k`, then Ctrl+C (loses at most the shard in progress). Resume with the same command; finished shards are skipped
  (after `source ~/venv/bin/activate` and exporting SEC_USER_AGENT):
  `python gcs_shard_downloader.py --manifest download_manifest.parquet --bucket $BUCKET --phases 2,3 --rate 5 --threads 6 2>&1 | tee -a phase23.log`
  If it stops with HTTP 403, wait about 10 minutes first.
- When it finishes: check the DONE line and the shard count (329), then stop the VM.

## Next (in this order)
1. Repo documentation: batches 1 and 2 are written (CLAUDE.md, STATUS, FACTS, PROJECT_BRIEF, RUNBOOK, LESSONS, ARCHITECTURE). Batch 3: RUBRIC_CHECKLIST, README, onboarding prompt.
2. Fair single-machine versus cluster comparison on the 6,431 10-Ks of filing year 2025: same parser, same data, equal task slots, and the results must match exactly.
   It needs a second VM (n2-standard-8) and a GKE cluster, run one after the other because of the 12 vCPU quota. Delete both afterwards.
3. Classifier baselines (rules, embeddings plus logistic regression, LLM) evaluated on the 256 labels. Measure the Claude API cost per sentence before any full run.
4. Atlas free tier: test Search and Vector indexes and the capacity. The Anthropic API key and the Atlas connection string go in .env only.
5. Check-in deck: follow docs/CHECKIN_DECK.md (data model, what is built, EDA, what is not working yet, plan).
6. Then: XBRL features, company-year table, gap score v1, validation with time-based splits, ask-it-twice check, MCP Q&A, dashboard, minimal Airflow DAG,
   Pub/Sub replay demo (lowest priority), final README and recording.

## Open questions and risks
- Do Airflow and Pub/Sub count toward the three-tool rule or earn extra credit? The assignment lists Atlas, Spark, GKE, DuckDB and Claude with the MongoDB MCP server.
  Ask the teaching staff.
- The Atlas free tier may not allow Search and Vector indexes; its capacity is 512 MB. Unverified.
- The cluster may not beat one machine at equal cores (12 vCPU quota). Report whatever is measured.
- Outcome events for validation are few and partly SPAC related. Count them for operating companies before promising a validation design.
- 220 main documents are plain text (.txt) rather than HTML; the parser does not handle them yet.
- Claude API accuracy and cost for classification are unknown.
