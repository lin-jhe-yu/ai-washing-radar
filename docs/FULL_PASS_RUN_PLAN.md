# Plan: full Spark pass over the corpus floor (Gate 3)

Status: plan written 2026-11-18; nothing run yet. A new file, because docs/CLUSTER_RUN_PLAN.md documents the finished cluster half (one year, image v2) and would become unwieldy. The owner runs every cloud command by hand; an assistant in the repo does not run gcloud.
Tags: M measured, E estimated or arithmetic, A assumed (not checked).
Decision behind this plan (docs/decisions.md 2026-11-18): Gate 3 is met by a Spark pass over the whole floor (33,895 10-Ks and 327,796 8-Ks), with the single-machine results as the reference; no LLM at full scale.
Where to run: SHELL = Cloud Shell (check the prompt contains "cloudshell"), MAC = laptop. Placeholders: `$PROJECT`, `$BUCKET`, region us-central1, zone us-central1-a. Do not paste a line with a trailing "# comment" into a shell (LESSONS 7). If Cloud Shell is already inside tmux, do not start another one (LESSONS 24); otherwise run the long steps in `tmux new -s fullpass`.
Image: spark-parse:v3 (built 2026-11-18, digest sha256:7079c23b317bfa6adf5a4245a3a8f45ab48e2b76162731b3a2a4c3e26829fcd3; lxml 6.1.3, libxml2 2.14.6; checked with docker run on the 17 differing accessions, M, not yet on a cluster).

## 0. Teardown (do this the moment the last result is saved, and after any abandoned attempt)
SHELL:

    pkill -f "kubectl proxy"
    gcloud container clusters delete aiwr-spark --zone us-central1-a --quiet

Console fallback (no gcloud login needed): Kubernetes Engine, Clusters, select aiwr-spark, Delete. Then verify (SHELL):

    gcloud container clusters list
    gcloud compute forwarding-rules list
    gcloud compute addresses list
    gcloud composer environments list --locations us-central1
    gcloud compute instances list
    gcloud compute disks list

Expected: "Listed 0 items." for clusters, forwarding rules, addresses and Composer; instances shows only aiwr-dl as TERMINATED; disks shows only the aiwr-dl disk (no gke-... disks; if one remains, `gcloud compute disks delete NAME --zone us-central1-a`). Deleting takes a few minutes; list again after 5 minutes if a node still shows. The cluster bills from creation until deleted.

## 1. Pre-checks (SHELL, free)
1.1 Account (LESSONS 36, 37): run `gcloud auth list`. The active account must be the project-owner account. If not: `gcloud config set account <owner-account>`; if it has expired: `gcloud auth login` and check again. Do this now, not at the end. Fallback for any gcloud failure: the Console Stop and Delete buttons.

1.2 Nothing else is running (global limit 12 vCPU; the 3-node cluster uses all 12, so aiwr-dl must be TERMINATED):

    gcloud compute instances list
    gcloud container clusters list
    gcloud compute disks list
    gcloud composer environments list --locations us-central1
    gcloud storage ls gs://$BUCKET/out/

Expected: aiwr-dl TERMINATED and no other instance; 0 clusters; 0 Composer environments (the project is shared, LESSONS 28: anything you did not start is a reason to stop and ask). `out/` must contain parse10k/ and must NOT contain spark_full/ (never overwrite; pick another prefix otherwise).

1.3 Image and inputs:

    gcloud artifacts docker images list us-central1-docker.pkg.dev/$PROJECT/aiwr --include-tags
    gcloud storage ls gs://$BUCKET/raw8k/v1-s1000/phase2/ | wc -l
    gcloud storage ls gs://$BUCKET/raw8k/v1-s1000/phase3/ | wc -l
    gcloud storage ls gs://$BUCKET/2025/ | wc -l

Expected: a row spark-parse with tags v2 and v3 (v3 digest as above); 87 and 242 shard lines (E: can be off by one for a folder line); 57 dev files in 2025/ (A: this is the path the RUNBOOK section 7 test used; if the count differs, tell the assistant before check A).

1.4 Compare script and Python packages (free): upload src/analysis/compare_stats.py to Cloud Shell (three-dot menu, Upload), then:

    python3 -m pip install --user pandas pyarrow
    python3 compare_stats.py --help | head -3

Expected: the usage line. (A: Cloud Shell has python3 and pip; if pip fails, run the comparisons on the MAC after downloading the files from the Console.)

1.5 Spark client: `echo $SPARK_HOME` (empty in a new session, LESSONS 33: `export SPARK_HOME=$HOME/spark-3.5.9-bin-hadoop3`), then `$SPARK_HOME/bin/spark-submit --version` must print 3.5.9. If the folder is gone, repeat the two download lines of RUNBOOK section 7.

Stop rule for section 1: any unexpected item above: stop, nothing was created, paste the output.

## 2. Cluster creation (SHELL, costs money from here)
Same machine type, disk, scopes and zone as the cluster half (RUNBOOK section 7), but 3 nodes at once. Takes 5 to 8 minutes. Write down the creation time (`date`): the 3-hour stop rule counts from here.

    gcloud container clusters create aiwr-spark --zone us-central1-a --num-nodes 3 --machine-type n2-standard-4 --disk-type pd-standard --disk-size 100 --scopes cloud-platform
    gcloud container clusters get-credentials aiwr-spark --zone us-central1-a
    kubectl get nodes
    kubectl create serviceaccount spark
    kubectl create clusterrolebinding spark-role --clusterrole=edit --serviceaccount=default:spark --namespace=default
    pkill -f "kubectl proxy"
    kubectl proxy --port=8001 > /tmp/proxy.log 2>&1 &
    curl -s localhost:8001/version | head -3

Expected: 3 nodes Ready; serviceaccount and clusterrolebinding created; the curl prints version JSON. A stale proxy on port 8001 makes spark-submit fail, hence the pkill (LESSONS 5). The creation can print an authentication error even though the cluster exists (LESSONS 1): check `gcloud container clusters list` before retrying.
Cost (E, list prices): 3 x n2-standard-4 = 3 x 0.194 = about 0.58 USD per hour, plus a management fee of up to 0.10 USD per hour (FACTS: not verified on the trial), so about 0.5 to 0.7 USD per hour in the earlier cluster half (E).

## 3. Submit settings
All submits use the 8-slot configuration of the cluster half (8 executors, 1 core, 1500m; driver 1 core, 2g; 9 CPU requested, A: fits on 3 nodes, it did on 2026-11-17, M). `parse_job.py` does not need another one. The driver pod gets a fixed name, so its log is read by name and never mixed up with an earlier driver. Delete the finished driver pod only after its log is saved (`kubectl delete pod <name>`), because a name cannot be reused while the pod exists. Set once per shell:

    export IMG=us-central1-docker.pkg.dev/$PROJECT/aiwr/spark-parse:v3
    export OUT=gs://$BUCKET/out/spark_full

Common options (repeated in each command below, spelled out so each can be pasted alone):
`--master k8s://http://127.0.0.1:8001 --deploy-mode cluster`, the executor and driver sizes above, the image, `spark.kubernetes.authenticate.driver.serviceAccountName=spark`, the three `spark.hadoop.fs.gs.*` settings of the RUNBOOK, and `spark.kubernetes.driver.pod.name`.

## 4. Check A: the 57 dev files (SHELL, about 2 minutes, about 0.02 USD, E)

    date
    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-a57 \
      --conf spark.kubernetes.driver.pod.name=drv-a57 \
      --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=$IMG \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_job.py "gs://$BUCKET/2025/*.html" "$OUT/checks/a57" > /tmp/submit_a57.log 2>&1
    date
    kubectl logs drv-a57 > /tmp/driver_a57.log
    grep -E "^(ENV|RESULT)" /tmp/driver_a57.log

Expected, exactly (M for the 57-file reference, FACTS and RUNBOOK section 7):
- `ENV driver lxml 6.1.3 libxml2 2.14.6` and `ENV executors lxml 6.1.3 libxml2 2.14.6` (one value only on the executors line);
- `RESULT files=57 errors=0 sentences=391 by_section={'Business': 109, 'MD&A': 18, 'Risk Factors': 264} total_chars=21386857` (key order may differ; compare the numbers; elapsed_s differs).
Stop rule: any difference, or an ENV line with another version or more than one value: STOP, save the driver log, go to section 0, paste the lines. (This is the first run of the ENV code in the Spark job: if the job itself fails before RESULT, paste the last 60 lines of the driver log; the ENV lines are the likely cause, A.)

## 5. Check B: two 8-K shards already parsed locally (SHELL, about 2 minutes, about 0.02 USD, E)
Command read from spark/parse_shards_job.py: `spark-submit ... parse_shards_job.py <shard_glob> <output_dir>`; the job reads the Parquet with Spark's reader, writes `<output_dir>/filings` and `<output_dir>/sentences`, and prints the ENV lines and one RESULT line (shards, filings, skipped_non_200, errors, ai_sentences, total_chars, elapsed_s). It has never run on a cluster (M, STATUS). Copy exactly the two shards of the local check into one folder (about 16 MB, free; A: the object names are shard-00000.parquet in phase2 and shard-00049.parquet in phase3, list them first):

    gcloud storage ls gs://$BUCKET/raw8k/v1-s1000/phase2/ | head -2
    gcloud storage ls gs://$BUCKET/raw8k/v1-s1000/phase3/ | grep 00049
    gcloud storage cp gs://$BUCKET/raw8k/v1-s1000/phase2/shard-00000.parquet gs://$BUCKET/raw8k/v1-s1000/phase3/shard-00049.parquet $OUT/checks/b_in/
    date
    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-b2 \
      --conf spark.kubernetes.driver.pod.name=drv-b2 \
      --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=$IMG \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_shards_job.py "$OUT/checks/b_in/*.parquet" "$OUT/checks/b2" > /tmp/submit_b2.log 2>&1
    date
    kubectl logs drv-b2 > /tmp/driver_b2.log
    grep -E "^(ENV|RESULT)" /tmp/driver_b2.log

Expected (M for the two local results, FACTS rows for shard-00000 and shard-00049): `RESULT shards=2 filings=2000 skipped_non_200=0 errors=0 ai_sentences=6` (2 + 4) and total_chars=11331767 (E, arithmetic: 4,702,704 + 6,629,063); the same two ENV lines as in section 4.
Stop rule: any difference in filings, errors, ai_sentences or total_chars: STOP, go to section 0. Not known (A): whether the local result of the two shards used the same lxml (the laptop has lxml 6.1.0 with libxml2 2.14.6, M, the same libxml2 as v3); a total_chars difference alone would be a new finding to explain before going on. Note: the Spark reader returns the content column as bytes or string depending on the Parquet schema; the shard code accepts both (tests/test_shard_parse.py).

## 6. The full 10-K pass: one spark-submit per year (SHELL)
Input `gs://$BUCKET/raw/10-K/<year>/*`; output `$OUT/10k/<year>/` with `stats/` and `sentences/` (part files). Expected files per year (M, decisions.md 2026-11-17): 2022 7,538; 2023 7,118; 2024 6,631; 2025 6,431; 2026 6,177 (total 33,895). Define once, then run a year with `run_year <year>`:

    run_year() {
      Y=$1
      date
      $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-10k-$Y \
        --conf spark.kubernetes.driver.pod.name=drv-10k-$Y \
        --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m \
        --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
        --conf spark.kubernetes.container.image=$IMG \
        --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
        --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
        --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
        --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
        local:///opt/app/parse_job.py "gs://$BUCKET/raw/10-K/$Y/*" "$OUT/10k/$Y" > /tmp/submit_10k_$Y.log 2>&1
      date
      kubectl logs drv-10k-$Y > /tmp/driver_10k_$Y.log
      grep -E "^(ENV|RESULT)" /tmp/driver_10k_$Y.log | tee /tmp/summary_10k_$Y.txt
      gcloud storage cp /tmp/driver_10k_$Y.log /tmp/submit_10k_$Y.log /tmp/summary_10k_$Y.txt $OUT/logs/
    }

6.1 2025 first, as the reproduction check: `run_year 2025`. Expected RESULT, equal to the single-machine reference in every field except elapsed_s (M, decisions.md 2026-11-17, FACTS): `files=6431 errors=0 sentences=39818 by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992`. Then the per-file check against the single-machine stats (download the reference, free):

    gcloud storage cp gs://$BUCKET/out/parse10k/2025/stats.parquet /tmp/ref_2025.parquet
    gcloud storage cp -r $OUT/10k/2025/stats /tmp/spark_2025_stats
    python3 compare_stats.py /tmp/ref_2025.parquet /tmp/spark_2025_stats --left-name single --right-name spark
    echo $?

Expected: `IDENTICAL` and exit code 0 (the columns key and n_sentences exist only on the single-machine side and are not compared). This also settles whether v3 removed the +485 difference (it explains 17 files; M, decisions.md 2026-11-17). Stop rule: any difference in RESULT or in the compare output: STOP before other years, save the logs, go to section 0, paste the output of both. The expected timing is in section 9.
6.2 If 6.1 passed, the other years: `run_year 2022`, then `run_year 2023`, `run_year 2024`, `run_year 2026`, one at a time, checking `files=` and `errors=0` after each against the expected counts above. A year that prints another file count or errors above 0: stop and paste. Compare the per-year sums with the single-machine table of decisions.md 2026-11-17 (the per-file compare for these years can wait until after teardown, section 8).

## 7. The full 8-K pass (SHELL)
Input: all 329 shards, `gs://$BUCKET/raw8k/v1-s1000/phase*/shard-*.parquet` (the shard size is part of the path; never reuse a prefix with another shard size, CLAUDE.md). Output `$OUT/8k/` with `filings/` and `sentences/`.

    date
    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-8k-full \
      --conf spark.kubernetes.driver.pod.name=drv-8k-full \
      --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=$IMG \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_shards_job.py "gs://$BUCKET/raw8k/v1-s1000/phase*/shard-*.parquet" "$OUT/8k" > /tmp/submit_8k.log 2>&1
    date
    kubectl logs drv-8k-full > /tmp/driver_8k.log
    grep -E "^(ENV|RESULT)" /tmp/driver_8k.log | tee /tmp/summary_8k.txt
    gcloud storage cp /tmp/driver_8k.log /tmp/submit_8k.log /tmp/summary_8k.txt $OUT/logs/

Expected: `RESULT shards=329 filings=327796 skipped_non_200=<n> errors=0` (M for the download: 327,796 filings ok, 0 failed, FACTS; the shard files also hold rows with http_status other than 200 only if a download failed, and none failed, so skipped_non_200=0 is expected, A). ai_sentences is not known in advance (E: about 650 to 1,300 if every shard looked like the two checked; those two are from 2022 to early 2023, so this is a rough guess only, A). There is no full single-machine 8-K reference yet (M: only 2 shards were parsed locally), so the counts above and check B are the evidence for the 8-K part; a single-VM run of src/parse/shard_parse.py on all shards could provide a reference later (E: about 10 to 38 minutes, decisions.md 2026-11-17 memo; not part of this plan).
Stop rule: errors above 0, filings not 327,796, or executors OOMKilled (the shard job holds whole documents in memory; A): stop, save the log, go to section 0, paste `kubectl get pods` and the last 80 lines of the driver log. Do not raise the memory without telling the assistant (it changes the setup).

## 8. Stop rules for the whole run, and the teardown
- Not finished 3 hours after cluster creation: go to section 0 and report what finished; partial outputs stay in the bucket.
- Credentials expire ("no active account", 403 on every command): `gcloud auth list`, select the project-owner account, `gcloud auth login` if needed; if gcloud does not work, use the Console (Delete cluster). Never leave the cluster running while you sort out credentials.
- A driver pod Pending or ErrImagePull for more than 10 minutes, nodes not Ready, a run with no progress for 30 minutes: see the table in docs/CLUSTER_RUN_PLAN.md section 7 (same commands), then section 0.
- When all submits are done: save the logs (done inside each step), run section 0, and only then do the per-file comparisons of the other years (free, no cluster needed):

      for Y in 2022 2023 2024 2026; do gcloud storage cp gs://$BUCKET/out/parse10k/$Y/stats.parquet /tmp/ref_$Y.parquet; gcloud storage cp -r $OUT/10k/$Y/stats /tmp/spark_${Y}_stats; python3 compare_stats.py /tmp/ref_$Y.parquet /tmp/spark_${Y}_stats --left-name single --right-name spark | tail -8; done

  (In zsh write `${Y}`, LESSONS 34; Cloud Shell uses bash, where the form above is fine.) A difference is reported as measured, with the list from the script; it is not forced to zero.
- Paste the project ID and bucket name nowhere in the repo; replace them with the placeholders when pasting output to the assistant.

## 9. Expected time and cost (all E; list prices; the real figure comes from the Billing report a day later)
| Part | Basis | Estimate |
|---|---|---|
| Pre-checks and set-up (sections 1, 2) | cluster half: 20 to 30 min including creation | 20 to 30 min |
| Checks A and B | about 1 to 2 min each plus submit start-up of about 50 s (M, cluster half) | about 5 min |
| 10-K pass, 5 submits | 608.9 s for 6,431 files at 8 slots (M, n = 1); linear in files: 33,895 / 6,431 x 608.9 s = about 3,209 s = 53.5 min; plus 5 start-ups of about 50 s | about 53 to 58 min |
| 8-K pass | 2.65 GB in 329 shards; single process 10 to 38 min, cluster about 0.37 x that (cluster was 1.46 x slower per slot but has 8 slots) | 5 to 15 min (A: untested) |
| Teardown and verification | | about 10 min |
| Total | | about 1.7 to 2.2 h |
| Cost | about 0.5 to 0.7 USD per cluster hour (E, from the cluster half: 0.9 to 1.3 USD for about 1.8 h) | about 1.0 to 1.5 USD; at the 3-hour stop rule at most about 2.1 USD |
Remaining credit: 253.58 USD on 2026-11-16 (M). Per-year elapsed times at 8 slots, linear in files (E): 2022 about 714 s, 2023 about 674 s, 2024 about 628 s, 2025 about 609 s (measured on the earlier run), 2026 about 585 s. A year that takes more than twice its estimate is a finding in itself (the cluster half was slower than one machine at equal slots, so a slow cluster is a result, not an error). Write the actual cluster hours in the results so the estimate can be replaced by the Billing figure.

## 10. Results (full pass run on 2026-11-18 UTC)
All M unless marked. Image v3 (lxml 6.1.3, libxml2 2.14.6), 3 x n2-standard-4, 8 slots (8 executors, 1 core, 1500m). Details and interpretation: docs/decisions.md 2026-11-18 "Full Spark pass over the corpus floor". ENV lines: `lxml 6.1.3 libxml2 2.14.6` on the driver and on the executors in every step.

| Step | Result | Spark elapsed_s |
|---|---|---|
| Check A (57 dev files) | files 57, sentences 391, total_chars 21,386,857 (as expected) | 37.6 |
| Check B (2 local 8-K shards) | shards 2, filings 2,000, ai_sentences 6, total_chars 11,331,767 (as expected) | 23.8 |
| 10-K 2022 | 7,538 files, 8,120 sentences, total_chars 2,608,884,206; per-file compare IDENTICAL (7,538 rows) | 493.8 |
| 10-K 2023 | 7,118 files, 9,945 sentences, total_chars 2,491,659,539; per-file compare IDENTICAL (7,118 rows) | 589.7 (filled in 2026-11-19 from the bucket log; pod 2026-11-18T20:56:33Z to 21:06:48Z) |
| 10-K 2024 | 6,631 files, 23,413 sentences, total_chars 2,372,819,145; per-file compare IDENTICAL (6,631 rows) | 428.6 |
| 10-K 2025 | 6,431 files, 39,818 sentences, total_chars 2,330,371,992; per-file compare IDENTICAL (6,431 rows) | 445.6 |
| 10-K 2026 (partial year) | 6,177 files, 64,118 sentences, total_chars 2,269,234,425; per-file compare IDENTICAL (6,177 rows) | 434.2 |
| 8-K, all shards | shards 329, filings 327,796, skipped_non_200 0, errors 0, ai_sentences 7,932, total_chars 1,950,957,520 | 317.2 |

The 10-K files, sentences and total_chars per year are equal to the single-machine run of 2026-11-17 (decisions.md 2026-11-17) and all five years are IDENTICAL per file (M), so the +485 total_chars difference of the cluster half is gone with v3 (M for 2025). Errors were 0 in every 10-K year.
Time and cost (E): the cluster existed about 3.5 h in total, of which about 1.7 h idle (E; the exact times are not recorded here). At the list-price rate of about 0.5 to 0.7 USD per cluster hour this is about 1.75 to 2.45 USD (E, arithmetic), above the plan's 1.0 to 1.5 USD (cap 2.1 USD at 3 h) because of the idle time; the Billing report a day later gives the real figure.
Incidents: Cloud Shell credentials expired once before `create` (no resource was created); Cloud Shell was recycled after the 8-K step, and the cluster then stayed up with nothing enforcing the 3-hour limit (LESSONS 42); teardown verified at 23:28 UTC (0 clusters, 0 forwarding rules, 0 addresses, 0 Composer environments, aiwr-dl TERMINATED, only its disk).

## 11. Scripted run and what to do after a disconnect
Why: Cloud Shell may discard its VM after 40 to 60 minutes of inactivity (A: two Google pages differ). Only $HOME persists; tmux, the kubectl proxy, shell variables and /tmp are lost. The Spark jobs and their bucket outputs survive. So the whole plan above is also available as a resumable script, ops/fullpass.sh. The manual steps in sections 0 to 10 stay valid and unchanged; the script does the same things.

**What the script does differently (read before using it)**
- Each submit uses `spark.kubernetes.submission.waitAppCompletion=false` and the script polls the driver pod every 30 s. A submit therefore does not depend on the Cloud Shell session; after a disconnect the script attaches to the running pod instead of submitting again. Pod names are `drv-<step>` (drv-a57, drv-b2, drv-10k-2025, ..., drv-8k).
- A step is done when `summary_<step>.txt` exists in `out/spark_full/logs/` in the bucket. The script writes that file only after the RESULT line and the two ENV lines were verified (it does not exist for a failed step; a failed one leaves `FAILED_<step>.txt` instead). Steps: a57, b2, 10k_2025, compare_2025, 10k_2022, 10k_2023, 10k_2024, 10k_2026, 8k.
- Logs and the cluster creation time are kept in `$HOME/fullpass_logs/` (and copied to the bucket under `logs/session/`); the creation time is also stored in the bucket, so the 3-hour limit survives a recycled Cloud Shell.
- Wait limits per step (hardening 2026-11-18): a driver pod that stays Pending (or without a phase) for more than 600 s, or a wait longer than 2,700 s, ends the step with exit code 2 and the teardown (environment overrides PENDING_LIMIT_S and STEP_LIMIT_S; the 3-hour limit stays). If the cluster already exists when `create` runs and no creation time is stored (locally or in the bucket), the script reads the createTime of the cluster itself; if that fails it stores the current time and prints a warning.
- Output folders: all four writes in spark/parse_job.py (stats, sentences) and spark/parse_shards_job.py (filings, sentences) use `mode("overwrite")` (M, read from the code). If an output folder already exists, Spark replaces that folder (no error, no append); other folders under the same prefix are not touched. How the GCS connector deletes the old folder was not tested (A). A rerun of a failed step therefore overwrites its earlier partial output.
- Nothing is retried automatically. A failed driver pod stays; to rerun that step: `kubectl delete pod drv-<step>` and start the script again.
- Expected numbers are in one block at the top of the script (the values of sections 4 to 7). A mismatch stops the script with code 2, saves the logs and runs the teardown unless `KEEP_CLUSTER=1`.
- Exit codes: 0 ok; 1 usage or preflight problem (nothing was created); 2 a step failed or a RESULT did not match; 3 no usable gcloud account (no teardown is attempted); 4 the 3-hour limit was exceeded (teardown runs).
- The script never edits repo files. Every step prints its expected time and cost (E).

**Start (SHELL, once)**
1. Upload three files with the Cloud Shell menu (three dots, Upload): ops/fullpass.sh, src/analysis/check_result.py and src/analysis/compare_stats.py. They land in $HOME and stay there.
2. Check the credentials first (section 1.1): `gcloud auth list` shows the project-owner account as active.
3. Optional dry run, which prints every command and runs nothing:

       chmod +x ~/fullpass.sh
       DRY_RUN=1 ~/fullpass.sh all | less

4. Start it in tmux (if Cloud Shell is already inside tmux, do not start another one, LESSONS 24) and keep a log in $HOME:

       mkdir -p ~/fullpass_logs
       tmux new -s fullpass
       ~/fullpass.sh all 2>&1 | tee -a ~/fullpass_logs/run_all.log

   `all` runs preflight, create, check-a, check-b, tenk (2025 first, then the per-file comparison for 2025, then 2022, 2023, 2024, 2026), eightk and then the teardown. The single steps can be run alone: `preflight`, `create`, `check-a`, `check-b`, `tenk [years]`, `eightk`, `teardown`, `status`.
5. After the teardown, the per-file comparison of the other years (no cluster needed): `~/fullpass.sh compare`.

**After a disconnect or a recycled Cloud Shell**
- Open a new Cloud Shell session and run the same command again: `~/fullpass.sh all 2>&1 | tee -a ~/fullpass_logs/run_all.log`. It skips finished steps, fetches the cluster credentials, restarts the proxy, attaches to a driver pod that is still running, and goes on. `~/fullpass.sh status` shows what is done and the age of the cluster without changing anything.
- If $HOME was lost too (not expected), upload the three files again and run `status`; the bucket still holds the summaries and the creation time.
- Stopping the script (Ctrl+C or a closed window) does not stop the Spark job and does not stop the billing. If you do not restart it, run `~/fullpass.sh teardown` (or the Console Delete) yourself.

**Credentials expired (exit code 3, or gcloud says "no active account")**
Run `gcloud auth login`, then `gcloud auth list` and `gcloud config set account <owner-account>` (LESSONS 36), and start the script again. The script does not try the teardown without a usable account. If gcloud does not work at all, delete the cluster in the Console (Kubernetes Engine, Clusters, aiwr-spark, Delete) and then verify with section 0. Do this early: the cluster bills while it exists.

**Checking the script itself (done 2026-11-18, no cloud):** `bash -n` passes; shellcheck was not installed (not run); a dry run was reviewed; the real-mode logic was exercised against stub gcloud, kubectl and spark-submit programs for: a full good run, a rerun with everything done (no second create), a mismatch (exit 2, teardown), no account (exit 3, no teardown), KEEP_CLUSTER=1, the 3-hour limit (exit 4), a failed pod from an earlier session (exit 2) and the 2025 gate before other years. The script has NOT run against real gcloud, kubectl or Spark (A: expect small problems on the first real use; section 4 and 5 checks are cheap, about 0.02 USD each, E).
