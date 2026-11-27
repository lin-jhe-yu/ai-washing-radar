# Lessons (problems already met and what fixed them)

1. Cloud Shell loses its credentials often ("No credentialed accounts", or an error about a missing email field). Run `gcloud auth login --no-launch-browser`, then
   `gcloud config set project <project id>`. A cluster creation that fails this way can still leave a running cluster: check the console and delete it.
2. "Connection refused" on ssh right after a VM start: the VM was still booting (about 30 seconds). Wait and retry; the console SSH button is the fallback.
3. gcloud compute ssh runs on Cloud Shell, not inside the VM (the VM's service account may not read compute resources). Check that the prompt shows the VM name before pasting VM commands.
4. tmux: "sessions should be nested with care" means you are still in Cloud Shell, which already runs tmux. Connect to the VM first. "duplicate session" means you are already inside tmux.
5. A stale `kubectl proxy` on port 8001 makes spark-submit fail within seconds with "localhost:8080 connection refused". Run `pkill -f "kubectl proxy"` and start a new proxy.
6. archive.apache.org is very slow from Cloud Shell; use dlcdn.apache.org (it only keeps recent versions).
7. zsh does not treat a hash as a comment in an interactive shell, so a pasted line with a trailing comment runs the comment words as arguments.
8. A long pasted block can be cut or end up in the wrong terminal. Let Claude Code write files in the repo, and check which terminal you are in.
9. Source line wraps: some filing agents wrap the HTML source inside text ("ITEM" newline "1A. RISK FACTORS"). The old parser split lines there, so headings were missed and sentences were cut
   (extraction success on operating companies 88/83/87% became 97/90/97%). The fix turns source newlines into spaces (except in files that are mostly pre blocks); tests/test_parse_lib.py guards it.
   My first two diagnoses (unclosed p tags, text dropped) were wrong; the raw bytes showed the real cause. Look at raw bytes before theorizing.
10. total_chars cannot detect that bug: a newline and a space are one character each. Compare the file count, the error count and the sentences per section.
11. Labels made on cut sentences can flip once the full sentence is visible (6 of 22 changed). Label only repaired text.
12. The SEC full-index lists one row per registrant: joint filings repeat an accession (3.6% of 10-K rows). Use distinct accessions; the manifest keeps the lowest CIK.
13. Asset-backed issuers (SIC 6189, 11.5% of 10-Ks) have no business text ("Omitted"); blank-check companies are a separate case. Report coverage for operating companies.
14. 83% of 10-Ks filed in year Y cover fiscal year Y-1. Join XBRL on reportDate.
15. The shard size is part of the 8-K shard path. A test run with another shard size must never share a prefix with the real run, or finished shards would be mistaken for other data.
16. Only one downloader per IP and at most 10 requests per second (we use 5). The script stops on HTTP 403 without writing a partial shard.
17. pandas with pyarrow strings rejects a regex containing the raw escape ” ("invalid escape sequence"). Use the real character in a normal string and pass regex=True.
18. A patch script that asserts every replacement fails when run a second time (the text has already changed). Patches must be idempotent and report each item.
19. In the desktop Claude Code app the text "/memory" started a memory-import skill, not a memory listing. Use plain questions to check what was loaded.
20. The GitHub connector in a normal chat could read a public repo but returned 404 for the private repo; grant the connector access to the repo or make the repo public.
21. My estimates were wrong twice (the size of the 2025 sample: 1.25 GB, not 400 to 500 MB; and I once expected a parser fix to change total_chars). Do the arithmetic and mark estimates.
22. Two different parser problems change different numbers. The hidden inline-XBRL block (ix:header) changes total_chars but not the sentences; source line wraps change the sentences but not total_chars.
    Compare the file count, the error count, the sentences per section and total_chars together. After a finding is confirmed, correct the earlier entry in docs/decisions.md and docs/FACTS.md in the same session,
    otherwise a new session reads a stale claim.
23. In claude.ai the GitHub connector tool of a chat is separate from the GitHub sync of a project. The connector was logged in as the repository owner and still returned 404 for the private repository, so an account mismatch was ruled out.
    The project sync (project knowledge, plus, GitHub) worked. Its copy is static and read in fragments, so click Sync now after pushes and check the Last updated date of docs/STATUS.md in every new chat.
24. tmux starts a new shell without the virtual environment. Run `source ~/venv/bin/activate` inside tmux, and start long jobs in tmux from the beginning
    (the first 4-proc benchmark run lost its output when Cloud Shell disconnected).
25. `gcloud compute instances delete` and `list` fail with 403 inside a VM. Run them only in Cloud Shell.
26. The shell of Claude Code does not have the owner's conda environment. Run tests that need lxml in the owner's terminal, or give Claude Code the interpreter path.
27. Pre-commit checks must scan the whole tracked tree, not only the diff.
28. The GCP project is shared with other coursework, so billing, free-trial credits and quota are shared. The end-of-job check must include Cloud Composer (`gcloud composer environments list --locations us-central1`) as well as VMs, clusters and disks.
    In November 2026 a Composer environment cost about $15 of the credits (usage, covered by the free trial) and was not on the planned list (owner states: the first run, 2026-11-07 to 08, was for this project; the run of 2026-11-15 was for another assignment). Before creating the GKE cluster, check what else is running, because the 12 vCPU quota is shared.
29. Project knowledge in claude.ai is served through a search tool, not as files. A folder listing in a chat shows only syncs.json and metadata.json; this is normal and does not mean the sync failed.
    A chat that has no search tool (for example one opened in another app or account) cannot read it. Fallback: paste docs/STATUS.md and docs/FACTS.md (`cat docs/STATUS.md docs/FACTS.md | pbcopy`).
30. Type the intro sentence of a new chat instead of copying it: copying a second text overwrites the clipboard. Check what is in the clipboard with `pbpaste | wc -c`.
31. The owner has two Claude accounts. Use the one that has the project; a chat opened in the other account or app gives an empty project.
32. After a long spark-submit, check `gcloud config list account` at once; if it is empty (Cloud Shell credentials expired during the 2026-11-17 run), run `gcloud auth login` before the teardown, because the cluster cannot be deleted without credentials.
33. In a new Cloud Shell session SPARK_HOME is empty. Set it explicitly (`export SPARK_HOME=$HOME/spark-3.5.9-bin-hadoop3`) before spark-submit.
34. In zsh write `${m}:text` in a message or command; `$m:text` is read as a variable with a modifier and the output is wrong.
35. A VM cannot stop itself: stop and list commands run inside the VM fail with 403 because its service account lacks the permission (see also lesson 25). Run them in Cloud Shell, or press Stop in the Console, which needs no gcloud login and is the fastest way to stop billing.
36. After Cloud Shell credentials expire, run `gcloud auth list` and select the account that owns the project (`gcloud config set account <account>`), not just any logged-in account: a Google account without access to the project gives 403 on every command. On 2026-11-17 this cost about 7 minutes of extra VM time (E).
37. Run `gcloud auth login` (and check `gcloud auth list`) before a long run, not at the end, so the stop step does not depend on a fresh login.
38. Use the same library version in every environment: the apt package python3-lxml and pip lxml decode HTML entities differently (libxml2 2.9 against 2.14), which changed total_chars in 17 of 6,431 files between the VM and the cluster. Pin versions (requirements.txt, Dockerfile).
39. Print library versions (ENV line) in every run log, so a difference between environments can be explained without a rerun.
40. Verify an image with `docker run` in Cloud Shell on a few known files before spending cluster hours: it takes minutes and no cluster, and it showed that the pinned lxml reproduces the single-machine numbers on the 17 files that had differed.
41. A long Cloud Shell job must be a resumable script kept in $HOME, with its state in the bucket (summary files), not in tmux, /tmp or shell variables: Cloud Shell may be recycled after 40 to 60 minutes of inactivity (A), while the Spark jobs and their outputs survive. Skip finished steps, attach to running ones, never retry on its own.
42. `eightk` does not tear down the cluster: after the last step run `teardown` at once, or use `all`, which ends with the teardown. Cloud Shell can be recycled, and then nothing enforces the 3-hour limit: on 2026-11-18 the cluster stayed up about 1.7 h idle (E) and about 3.5 h in total (E).
43. Read a file completely, close it, then write it; never open it for writing in the same expression that reads it. Before every commit print git diff --numstat and stop if any file lost lines that the task did not name (docs/decisions.md lost 652 lines in commit b592106, decisions.md 2026-11-26).
44. Never type a connection string at the shell prompt: it goes to the shell history and into any pasted transcript. Use hidden prompts (read -s, getpass) and replace a leaked password in the service at once.
