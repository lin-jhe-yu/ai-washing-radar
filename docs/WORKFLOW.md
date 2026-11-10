# Workflow: who does what

Three actors: the owner, a chat assistant (claude.ai, planning and review) and a coding assistant (Claude Code inside this repo). The repository is the shared memory; a chat or a
session that is not recorded here is lost.

## Division of work
| Task | Who leads | How |
|---|---|---|
| Choices with trade-offs, reading measured results, checking numbers, rubric mapping, deck structure, anything that needs the web | chat assistant | gives options, criteria and evidence; the owner decides |
| Writing code, running local tests and checks, refactors, updating documents, commits | coding assistant | works from a task card, verifies, stops when a number differs |
| Investigating a problem in local data (why did these filings fail, which numbers look odd) | coding assistant | read-only first; reports the evidence before any conclusion and proposes a plan before changing files |
| Anything that bills or changes cloud resources (VMs, clusters, downloads, image builds, deletes) | the owner, by hand | follows docs/RUNBOOK.md; the coding assistant never runs gcloud |

## Task card (what the chat assistant gives the coding assistant)
1. Goal in one sentence.
2. Limits: which files may change, what must not be touched (cloud, .env, data/), what is out of scope.
3. Expected outputs with concrete numbers. This is the acceptance test.
4. Required behaviour: resumable, stop on an error, never write partial results, idempotent edits.
5. Stop condition: if any number differs from the expectation, do not commit; show the full output and stop.
The chat assistant gives complete, tested code only for risky logic (rate limiting, retries, shard writing and resuming), and the card for the rest.

## Verification habits
- Compare against a number computed another way: the laptop reference for the cluster, the index counts for the bulk file, the single machine for the cluster.
- Several numbers together: file count, error count, sentences per section and total_chars. One of them alone can miss a bug (docs/LESSONS.md, items 9 and 22).
- A pasted output is ground truth. Say what was not tested. Mark numbers measured, estimated or assumed (docs/FACTS.md).
- When a finding is confirmed, correct the older entry in docs/decisions.md and docs/FACTS.md in the same session.
- A cold-start test (a new session that reads only the repository and answers questions about framing, status, commands and gates) is the check that this memory works. Repeat it after large documentation changes.

## Session routine
Start: read CLAUDE.md (loaded automatically in Claude Code) and docs/STATUS.md; ask what came in since the last update.
End: say what to add to docs/STATUS.md, docs/FACTS.md and docs/decisions.md; the coding assistant writes and commits it.
A chat assistant cannot read this repository unless the GitHub connector has access to it. If it cannot, paste docs/STATUS.md and docs/FACTS.md at the start and ask it to say what it could not read.
In the claude.ai project the key files are synced into project knowledge (project knowledge, plus, GitHub, select the files). The copy is static and the chat reads fragments of it: click "Sync now" after every push
that changes those files, and make every chat report the "Last updated" date of docs/STATUS.md it read. If that date is older than the last push, sync again. docs/ONBOARDING_PROMPT.md holds the project instructions.
