# AI-Washing Radar

Individual final project for UChicago ADSP 32030 (Scalable Data Systems and AI Pipelines). Final submission is due Fri 2026-12-11 23:59 CT.
A scalable pipeline over SEC 10-K and 8-K filings (2020 to 2026) that measures how specific companies' AI claims are, compares claim intensity with
what their financials show (the "gap"), and checks the gap against later outcomes.

## Session start (do this first, every time)
1. Read the status below (imported from docs/STATUS.md) and the last 80 lines of docs/decisions.md.
2. Ask the owner which outputs, errors or results came in since STATUS.md was last updated. Treat what the owner pastes as ground truth.
3. Propose the smallest next step. One step at a time.
4. Read the other documents only when they are relevant (table below).

## Framing rules (never violate)
- The project quantifies a gap between what companies say and what their financials show. It never claims that a company is committing fraud or "washing".
  The classifier measures how specific a claim is, not whether it is true.
- It is not sentiment analysis. The labels are concrete, vague, risk and not_ai.
- The classifier is a means. The gap score and its validation are the point. Q&A and the dashboard are the access layer.
- A null result (the gap does not relate to outcomes) is acceptable if it is reported honestly with its limits.

## How to work with the owner
- One step at a time. Give runnable code and a way to check that it worked. Say clearly what you did not test.
- Mark every number as measured, estimated or assumed. Never present an estimate as a fact. Say when a sample is too small to conclude.
- Ask a question only when a decision is needed, at most one at a time.
- At a decision gate, show the criteria, the evidence and the fallback, and let the owner decide.
- Scope: core first (pipeline, classifier, gap, validation, scale-out evidence, Q&A, dashboard). The backlog (Neo4j, CI/CD, MLflow, monitoring) comes only after
  the core gates pass. If time is short, cut in this order: Neo4j, dashboard polish, diff sophistication. Never cut the corpus below the floor (Gate 3) and never
  skip classifier evaluation or gap validation.
- An assistant may run in an environment that cannot reach sec.gov or GCP. Say so, give scripts for the owner to run, and never pretend to have run something.
- Prefer choices that produce honest evaluation evidence and measured scale-out results over optional extras.
- All repository content (documents, code, comments, commit messages) is written in English. The owner chats in Traditional Chinese, but nothing in Chinese goes into the repo.

## Hard rules
- No keys, passwords, tokens, connection strings or GCP project IDs in the repo, the zip, the slides or the recording. File contents, the zip, the slides and the recording
  contain no personal e-mail address; the git author field in the history is a documented exception (see docs/decisions.md "Git author e-mail: kept in history").
  The SEC User-Agent comes from the environment variable SEC_USER_AGENT. The file .env is git-ignored; never print it.
- SEC fair access: at most 10 requests per second; we use 5. Only one downloader per IP at a time. On HTTP 403 stop and wait about 10 minutes.
- Data never goes into git (data/ is ignored). Raw documents live in Cloud Storage, not in MongoDB.
- GCP is a free trial; never upgrade the billing account. Quota: 12 vCPU in total. One region only: us-central1. Delete clusters and stop VMs when a job ends and
  check with `gcloud container clusters list` and `gcloud compute instances list`. Tell the owner a cost estimate before creating anything that bills.
- An assistant running inside the repo (for example Claude Code) must not run gcloud or change cloud resources unless the owner explicitly asks.
- One shared parser: src/parse/parse_lib.py. Never copy its functions into other files. After any change run `python tests/test_parse_lib.py` and recompute the
  reference numbers in docs/FACTS.md.
- Cost estimates use list prices; real costs come from the Billing report.

## Top gotchas (the full list is in docs/LESSONS.md)
- A newline inside the HTML source is a space, not a paragraph break. This bug hid headings and cut sentences until it was fixed (decisions.md, 2026-11-10).
- total_chars cannot detect parser changes. Compare the file count, the error count and the sentences per section.
- The SEC full-index has one row per registrant, so joint filings repeat an accession. Always work with distinct accessions. Asset-backed issuers (SIC 6189) are not
  operating companies and are excluded from the company-year panel.
- Join XBRL on the fiscal period (reportDate), not on the filing year: 83% of 10-Ks filed in year Y cover fiscal year Y-1.
- The shard size is part of the 8-K shard path. Never reuse a prefix with a different shard size.
- Cloud Shell credentials expire often; the fallback is the SSH button in the Cloud Console. A stale `kubectl proxy` on port 8001 makes spark-submit fail: kill it first.
- Never start tmux inside tmux, and check that the prompt shows the VM name before pasting commands meant for the VM.

## Where to read more
| When | Read |
|---|---|
| Always | docs/STATUS.md (imported below) |
| Any number | docs/FACTS.md (verified numbers and open assumptions) |
| Scope, gates, schedule, requirements | docs/PROJECT_BRIEF.md |
| Why a choice was made, dated measurements | docs/decisions.md |
| Commands for any operation | docs/RUNBOOK.md |
| System design, data model, scale argument | docs/ARCHITECTURE.md |
| Mistakes already made | docs/LESSONS.md |
| Who does what, task cards, verification habits | docs/WORKFLOW.md |
| Labeling rules and labels | docs/labeling_guideline.md, docs/labels/ |
| Charts | docs/figures/ |

docs/RUBRIC_CHECKLIST.md is written (commit 7eccb94): the six rubric criteria with the evidence in the repo, the gaps and the actions.

## Repo map
- src/ingest: SEC index and bulk submissions, manifests, downloaders (10-K one object per file, 8-K Parquet shards).
- src/parse: parse_lib.py (shared parser), extraction and sampling scripts, local_parse.py (single-machine baseline).
- src/analysis: EDA figures and data-quality diagnostics. src/classify: grouped evaluation harness, floors, rule and TF-IDF baselines. src/gap, src/serve: not started.
- spark/: Dockerfile and parse_job.py (Spark on GKE). tests/: regression tests for the parser.
- docs/: documentation, labels, figures. data/ (git-ignored): local data. dags/ and infra/: empty so far.

## Session end (do this before the session ends)
1. Update docs/STATUS.md: done, running, next, blockers and the last-updated date.
2. Put new measured numbers in docs/FACTS.md and the story behind them in docs/decisions.md (append only; mark superseded claims).
3. Commit and push. Tell the owner what changed.

## Current status
@docs/STATUS.md
