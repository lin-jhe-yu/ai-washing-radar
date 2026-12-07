# Status (read this first)

Last updated: 2026-12-07 (Monday, CT date of the work). Project state: ready to submit; the repository on main is final apart from this documentation polish. The slides are in docs/slides/ai_washing_radar_slides.pptx; the recording and the Canvas submission are owner steps and are not recorded here as done. Update this file at the end of every session. Older detail of this file is in git history (before this rewrite: commit 0087be2); every number below is in docs/FACTS.md or docs/decisions.md.

## Key dates (US Central time)
- Fri 2026-12-04: feature freeze (passed). 2026-12-08 to 2026-12-09: rehearsal and recording. By 2026-12-09: GCP cleanup and cost check (owner). 2026-12-10: final scans and git archive.
- Fri 2026-12-11 23:59: final submission (200 pts): GitHub link, README, zip, recording of about 10 minutes.
- The GCP free trial ends 2027-01-01 (credit left $249.82 of $300 on 2026-11-19, M).

## Repository and branches (facts)
- main contains feature/stage-ui (final commit of the cleanup, part 6: 6acd236) and the slide deck commit 13cf992 (checked with `git branch --contains`, M). Tags: ask-before-stage-ui and dashboard-before-ask. feature/more-pages exists on origin.
- The zip is made with `git archive` of main (owner step on 2026-12-10).
- The probe pages (radar and dock probes) were deleted in part 6; they are recoverable from commit aebd9e1.

## Where we are
Core gates passed: Gate 1 (labels) 2026-11-08, Gate 2 (slice test) 2026-11-16, Gate 3 (corpus floor by a Spark pass) 2026-11-18 (decisions.md 2026-11-18, with three limits: no full single-machine 8-K reference, 2026 is a partial year, 8-K and 2022 10-K sentences not sampled).

Results (M, details in docs/FACTS.md and decisions.md)
- Corpus floor: 33,895 10-Ks and 327,796 8-Ks parsed (errors 0); 145,414 AI sentences in the 10-Ks of filing years 2022 to 2026; 7,932 AI sentences in the 8-Ks (not sampled).
- Classifier: gemini-3.5-flash-lite is the teacher; the student (EmbeddingGemma 300M, batch 1 labels) labelled all 145,414 sentences; 7,546 low-confidence sentences were routed to the teacher. The owner gold comparison and the student verdicts are in decisions.md. The classifier measures how specific a claim is, not whether it is true.
- Single machine against Spark on GKE: the cluster was not faster at equal cores (about 1.49 times as long over five years, n = 1 each, E); this is reported as measured.
- Claim-gap score: company-year table with 3,622 10-Ks in the main population. Registered main test (single run): 2,700 10-Ks, 61 events from 54 companies; odds ratio per 0.1 of gap 1.0507 [0.9612, 1.1458]; the interval includes 1: no association detected. Limits: low power, Item 4.02 is mostly accounting errors, registered before the result and run once, groups not adjusted. A null result, reported as such.
- Checks: DuckDB re-implementation equals the pandas table on 29,900 rows (0 differences); Spark SQL and the MongoDB aggregation agree in 15 of 15 cells ("ask it twice").
- Atlas M0 holds 145,414 sentences and 29,900 company-year documents (database aiwr, text index text_idx). The MongoDB MCP server (read-only) is connected to Claude Desktop.
- Q&A evaluation (25 fixed questions, Claude Desktop with the MongoDB MCP server): run 1 18 of 25, run 2 23 of 25 (different setups, not a controlled comparison; 25 questions written by the assistant).

## The dashboard (branch feature/stage-ui)
- Nine registered pages, seven in the dock: Overview, Data, Trends, The gap, Sentences, Evidence, Ask. The test and Gap and events are registered but not in the dock; they are reached by two links at the bottom of The gap.
- Only Overview and Ask are restyled (Stage look). Data, Trends, The gap, Sentences and Evidence keep their content, numbers and caveats inside the new shell. Decision 2026-12-07 (decisions.md "Final week decisions").
- Ask: a radar with 13 context cards (one dot per fact card in docs/qa/fact_cards.json); Explain, Insight and Limits send only the selected cards to Gemini (gemini-3.5-flash-lite); Verify calls no model and recomputes numbers through fixed read-only functions via the MongoDB MCP server. Spending caps: 0.50 USD per session and 2.50 USD cumulative (ledger in ~/.aiwr). The page says it is experimental and not evaluated like the main Q&A; the small Ask evaluation was NOT run (decision 2026-12-07).
- Requirements are pinned in requirements-dashboard.txt (streamlit 1.67.0, altair 6.3.0, mcp 2.3.0, pymongo 4.20.2). Recording environment: ~/.venvs/dash. Tests also run under /opt/anaconda3/bin/python (streamlit 1.58.0).
- Verified (M, Not enabled state, Streamlit test runner and browser preview, decisions.md Stage UI entries): page loads without exceptions; Overview and Ask do not scroll at 640, 720, 809 and 920; synthetic-event checks of the radar (13 of 13 dots, page names, limit of 6). NOT verified by me, to be checked by the owner by hand: hover and spread of the action buttons, the enabled state with a key, a real mouse, live Verify, Insight and Explain answers, how answer cards look with the fade.
- The old pages scroll at 720 px (last measured before part 3d); record at a window of about 1280 x 809.

## Open items (in this order)
1. Slides: the deck is in the repository (docs/slides); the owner rehearses with it.
2. Rehearsal and recording 2026-12-08 to 2026-12-09. Plan: slides about 4 minutes, dashboard about 2, Claude Desktop with the MongoDB MCP server about 2 to 3. Never ask Q21 live. Steps in docs/RUNBOOK.md, subsection "Before recording".
3. After the recording: revert the temporary Claude Desktop settings (memory generation, search and reference chats, project account memory, Create and edit files, plugins, tool access, permission mode) and delete ~/.aiwr after submission.
4. Cloud cleanup and cost check by 2026-12-09 (owner). According to the documents nothing is deleted yet: VM aiwr-dl is stopped, not deleted; VM aiwr-bench is unknown (a delete command is at docs/RUNBOOK.md line 131, no deletion is recorded); the Cloud Storage bucket; the Artifact Registry repository aiwr; the default compute service account bindings; the Atlas M0 cluster and users after submission (owner decision). Delete clusters and stop VMs; check with `gcloud container clusters list` and `gcloud compute instances list`; tell the owner a cost estimate before anything that bills. Assistants never run gcloud here.
5. Final scans (Han, e-mail, secrets) and `git archive` of main on 2026-12-10.
6. Optional, only if time remains: Unicode NFKC normalization for ligatures (needs re-baselining); gemini-3.8-flash extra report if it becomes available; restyle of the five old pages.

## After submission (owner)
- Delete ~/.aiwr (ledger and launcher files) and the virtual environments (~/.venvs/dash and any other created for the project).
- Delete the cloud resources that remain (VMs, Cloud Storage bucket, Artifact Registry repository aiwr, service account bindings) and check with `gcloud container clusters list` and `gcloud compute instances list`; a cost estimate comes before anything that bills.
- Delete the Atlas M0 cluster and its users (owner decision); revert the temporary Claude Desktop settings (item 3 above).

## Submission checklist (due 2026-12-11)
- The git history is not rewritten (decisions.md "Git author e-mail: kept in history"); export with `git archive`; the GitHub link shows the history. Whether the submission must include .git is still to be checked.
- Repository language rule: no Han characters in tracked files (scans in part 6). The PNG figures were not checked visually for stray glyphs (open).
- Billing: totals were recorded 2026-11-16 and 2026-11-19; Compute Engine cannot be split by VM, so per-VM costs stay estimates (E, docs/FACTS.md).
- Composer: an environment "adsp-airflow" cost about $15.14 of usage before credits (free trial); none exists now (list returned 0 items, M). Check Composer at the end of every job (LESSONS 28).
- docs/RUBRIC_CHECKLIST.md (updated 2026-12-07) maps the six criteria to files; the recording is the open gap. The README has a Queries section (2026-12-07).

## Open questions and risks
- Concrete share falls about 8 points in Business and MD&A from 2022 to 2026; it persists in a fixed panel and in teacher labels; cause not established.
- Do Airflow and Pub/Sub count toward the three-tool rule or earn extra credit? Ask the teaching staff. The assignment lists Atlas, Spark, GKE, DuckDB and Claude with the MongoDB MCP server.
- Outcome events are few (61) and partly accounting errors; the main test has low power.
- Atlas free tier: all sentences as text with a text index fit; full vectors do not (M0 limit of 3 indexes, 512 MB assumed, A).
- 220 main documents are plain text (.txt); the parser does not handle them yet.
- The shared keyword pattern \bLLMs?\b also matches the law degree "LLM in Taxation" (an 8-K false positive); do not change it without re-baselining.
- Role of the 8-K in the project: used as outcome events (items column) more than as AI text; the 8-K sentences were not sampled.
- Atlas password of the read-write user: a connection string was typed at a shell prompt on 2026-11-26 and appears in a session transcript; the owner reports that the password was changed (owner-reported, not independently verified).
