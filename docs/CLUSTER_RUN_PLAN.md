# Plan: cluster half of the single-machine comparison

Status: Run done on 2026-11-17, teardown verified (results in section 4, details in docs/decisions.md 2026-11-17). Plan written 2026-11-17. The owner ran every cloud command by hand; an assistant in the repo does not run gcloud.
Tags: M measured, E estimated or arithmetic, A assumed (not checked in the docs).
Where to run: SHELL = Cloud Shell, MAC = laptop terminal. Check the prompt contains "cloudshell" before pasting. Placeholders: `$PROJECT`, `$BUCKET`, region us-central1, zone us-central1-a.
Do not paste a line with a trailing "# comment" into zsh (LESSONS 7).

## 0. Do this immediately after the run (teardown)
Run on SHELL as soon as the last RESULT line is saved. The cluster bills from creation until deleted.

    pkill -f "kubectl proxy"
    gcloud container clusters delete aiwr-spark --zone us-central1-a --quiet

Costs: this stops the billing. Then confirm that nothing is left (all four must show nothing you did not intend; the VM aiwr-dl may stay stopped):

    gcloud container clusters list
    gcloud compute instances list
    gcloud compute disks list
    gcloud composer environments list --locations us-central1

Also list load balancer leftovers (none are expected; this job creates none):

    gcloud compute forwarding-rules list
    gcloud compute addresses list

Expected: "Listed 0 items." for clusters, forwarding rules, addresses and Composer; instances shows only aiwr-dl as TERMINATED; disks shows only the disk of aiwr-dl (and nothing named gke-...). If a gke-... disk remains after the cluster is gone, delete it with `gcloud compute disks delete NAME --zone us-central1-a`. Deleting the cluster takes a few minutes; list again after 5 minutes if a node still shows.
If Cloud Shell loses its credentials during creation or deletion (LESSONS 1), log in again and check the console: the cluster may exist even if the command printed an error.

## 1. Pre-checks (SHELL, no cost)
    gcloud container clusters list
    gcloud compute instances list
    gcloud compute disks list
    gcloud composer environments list --locations us-central1
    gcloud compute regions describe us-central1 --format="yaml(quotas)" | grep -B1 -A1 -E "metric: (CPUS|N2_CPUS|IN_USE_ADDRESSES)"
    gcloud storage ls gs://$BUCKET/out/
    gcloud storage ls gs://$BUCKET/raw/10-K/2025/ | wc -l

Expected:
- clusters 0 items; instances only aiwr-dl (TERMINATED); Composer 0 items (the project is shared with other coursework, LESSONS 28, so look for anything you did not start).
- CPUS limit 12 with usage 0 (a stopped VM does not count toward the vCPU quota, A; if usage is not 0 something is running: stop here).
- `out/` must not contain `cluster_half/`. If it does, pick another prefix; never overwrite.
- The object count is about 6,431 (it can differ by one because of the folder line); the RESULT line is the real check.
Free: all of the above are list calls.

Check that the image exists (SHELL, free):

    gcloud artifacts docker images list us-central1-docker.pkg.dev/$PROJECT/aiwr --include-tags

Expected: a row `spark-parse` with tag `v2`. In the docs, v2 was built on 2026-11-10 in 63 s (M, FACTS) from the fixed parser; parse_lib.py and spark/parse_job.py have not changed since commit f5cde93 of 2026-11-10 (M, git log). So v2 is the right image and must not be rebuilt or overwritten.
If v2 is missing: do not guess. Tell the assistant. The rebuild steps are in RUNBOOK section 6, with a new tag (v3), because spark/Dockerfile now also copies shard_parse.py and parse_shards_job.py; the parser inside would be identical (parse_lib.py unchanged), and the table below must then name v3.

## 2. Cluster creation (SHELL, costs money from creation)
Sizing (E, arithmetic, with allocatable numbers assumed; confirm in step 2.3):
- Quota: 12 vCPU in total (M, FACTS). The 8 vCPU benchmark VM from the earlier run no longer exists, and aiwr-dl is stopped.
- 4 slots, as in the RUNBOOK: 2 executors with 2 cores and 3g memory, driver 1 core and 2g. That asks for 5 CPU. Two n2-standard-4 nodes have 8 vCPU; a GKE node keeps part of that for itself (about 3.9 allocatable per node, and system pods use some, A), so one 2-core executor per node plus the driver on one node fits. This shape ran before on 2 nodes (M, 57 filings).
- Optional 8 slots: a 2-core executor needs 2 CPU, so 4 such executors do not fit on 3 nodes (one per node, the fourth stays Pending; E). Use 8 executors with 1 core and 1500m memory (same memory per slot as 3g per 2 slots). That asks for 8 + 1 driver = 9 CPU; three n2-standard-4 nodes (12 vCPU, exactly the quota) are about 10 CPU allocatable after system pods (A), so it fits tightly. The cluster can be grown from 2 to 3 nodes after the 4-slot run, so the 4-slot run is billed for 2 nodes only.
- The 12 vCPU quota leaves no spare for a node upgrade or any other VM: nothing else may run during the 8-slot run.

2.1 Create the cluster (same command as RUNBOOK section 7; takes 5 to 8 minutes):

    gcloud container clusters create aiwr-spark --zone us-central1-a --num-nodes 2 --machine-type n2-standard-4 --disk-type pd-standard --disk-size 100 --scopes cloud-platform

Costs: about $0.39 per hour for 2 nodes (E, list price), plus a possible management fee (see section 6).
Expected: a table with STATUS RUNNING.

2.2 Credentials and Spark service account (SHELL):

    gcloud container clusters get-credentials aiwr-spark --zone us-central1-a
    kubectl get nodes
    kubectl create serviceaccount spark
    kubectl create clusterrolebinding spark-role --clusterrole=edit --serviceaccount=default:spark --namespace=default
    pkill -f "kubectl proxy"; kubectl proxy --port=8001 > /tmp/proxy.log 2>&1 &
    curl -s localhost:8001/version | head -3

Expected: 2 nodes with STATUS Ready; the serviceaccount and clusterrolebinding are created (a new cluster has neither); the curl prints a version JSON. A stale proxy on port 8001 makes spark-submit fail (LESSONS 5), hence the pkill.
The Spark client must be on SHELL (RUNBOOK section 7, "Client on SHELL, once"); check `echo $SPARK_HOME` and that `$SPARK_HOME/bin/spark-submit --version` prints 3.5.9. If the folder is gone, repeat the two lines of the RUNBOOK (download from dlcdn.apache.org).

2.3 Confirm the cluster is ready (SHELL):

    gcloud container clusters list
    kubectl get pods -A
    kubectl describe nodes | grep -A8 "Allocatable:"

Expected: RUNNING; system pods Running; allocatable cpu about 3900m per node (A). Write the real value in the results table; if it is below about 3500m the 2-core plus driver packing may not fit.

2.4 Only for the optional 8-slot run, after the 4-slot run is finished (SHELL):

    gcloud container clusters resize aiwr-spark --zone us-central1-a --num-nodes 3 --quiet
    kubectl get nodes

Expected: 3 nodes Ready after a few minutes. Costs: third node about $0.19 per hour (E). The total is then 12 vCPU, the whole quota.

## 3. Image check, spark-submit, reading the result
3.1 Check that the cluster can pull v2 and write to the bucket. The first submit below is the check: a pull failure shows as ErrImagePull (see section 7). The default compute service account has artifactregistry.reader and storage.objectAdmin (RUNBOOK section 6, one-time permissions). To confirm they are still there (SHELL, free):

    gcloud storage buckets get-iam-policy gs://$BUCKET --format="value(bindings.role)" | tr ';' '\n' | sort -u

Expected: a list that includes roles/storage.objectAdmin.

3.2 The 4-slot run (SHELL). It is the RUNBOOK command (same executor settings: 2 executors, 2 cores, 3g; driver 1 core, 2g) with the 2025 input and a new output prefix. Input: all 6,431 files (the job uses 16 partitions, unchanged, A: this is the setting of the code in image v2; the RUNBOOK says to raise it before a run of the full corpus, not here).

    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-2025-s4 \
      --conf spark.executor.instances=2 --conf spark.executor.cores=2 --conf spark.executor.memory=3g \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=us-central1-docker.pkg.dev/$PROJECT/aiwr/spark-parse:v2 \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_job.py "gs://$BUCKET/raw/10-K/2025/*" "gs://$BUCKET/out/cluster_half/s4" > /tmp/submit_s4.log 2>&1

Costs: the cluster bills while it runs. Run it in a tmux on SHELL (LESSONS 24; Cloud Shell disconnects lost a run before) and note the wall-clock start and end time. Expected: the command returns when the driver finishes, with `Application ... finished` or similar in the log.

3.3 Read the result (SHELL). Save the driver log before anything else (the driver pod stays after it ends; it is deleted with the cluster):

    kubectl get pods
    kubectl logs $(kubectl get pods -l spark-role=driver -o name | head -1) > /tmp/driver_s4.log
    grep RESULT /tmp/driver_s4.log
    gcloud storage cp /tmp/driver_s4.log /tmp/submit_s4.log gs://$BUCKET/out/cluster_half/s4_logs/

Expected RESULT line, equal to the single-machine run in every field except elapsed_s (M, FACTS 2026-11-10):
`files=6431 errors=0 sentences=39818 by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992`
Any difference means the timing does not count; stop and paste the line (section 7). The order of the keys in by_section may differ; compare the numbers.

Reading the time:
- `elapsed_s` in the RESULT line is measured inside the driver from after the SparkContext exists to the end of the job (reading, parsing, writing two Parquet outputs, and the counts). It excludes the submit, pod scheduling, the image pull and executor start-up. Compare it with the single-machine "elapsed" (449.3 s), which includes reading from Cloud Storage and parsing and writes a local output (the single-machine script writes its result to a local disk; the cluster writes to Cloud Storage, a small difference that favours the single machine, E).
- Total wall time of the submit (start-up included): run `date` before and after the spark-submit command in the same tmux window and subtract. In the earlier 57-file test the submit took 80.4 s and the job 30.6 s (M, decisions.md), so about 50 s of start-up (E, arithmetic).
- Start-up and compute can be separated only roughly: start-up (E) = total wall time minus elapsed_s. The pod times can refine it: `kubectl get pods -o custom-columns=NAME:.metadata.name,CREATED:.metadata.creationTimestamp,STARTED:.status.startTime` shows when the driver and the executors were created and started. Do not claim more than that.
- With 16 partitions and 4 slots there are 4 waves, and the partitions are not equal in size, so a straggler partition can set the end time (A). The Spark UI is not set up; no per-task times are available.

3.4 Optional 8-slot run (after step 2.4). Same command with 8 executors of 1 core and 1500m and a new output prefix:

    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-2025-s8 \
      --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=us-central1-docker.pkg.dev/$PROJECT/aiwr/spark-parse:v2 \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_job.py "gs://$BUCKET/raw/10-K/2025/*" "gs://$BUCKET/out/cluster_half/s8" > /tmp/submit_s8.log 2>&1

Then read it as in 3.3 with the names s8 (driver_s8.log, s8_logs/). Check first with `kubectl get pods` after about 60 s that all 8 executors are Running; if any is Pending for more than 10 minutes, stop (section 7). The first run's pods must be gone before this run starts (`kubectl get pods`; delete finished pods with `kubectl delete pod --all` only after the driver log is saved).
Differences from the single-machine 8-proc run, to state in the write-up: executors of 1 core instead of 2; 12 vCPU in the cluster against 8 vCPU on the VM (E).

## 4. Comparison table to fill in
All rows use the same 6,431 10-Ks of filing year 2025 and parser v2. The single-machine rows are measured (M, n = 1, decisions.md 2026-11-10); the cluster rows were filled in on 2026-11-17 (measured). The cluster RESULT lines differ from the single-machine one in total_chars only (+485, about 0.00002 percent; cause not localized), so by the rule of section 3.3 the timing counts only with this caveat.

| Setup | Task slots | vCPU | elapsed_s | Submit wall time | RESULT matches the single machine? | Tag |
|---|---|---|---|---|---|---|
| One VM n2-standard-8, local_parse.py, Cloud Storage mode | 4 procs | 8 | 449.3 | n/a | reference | M |
| One VM n2-standard-8 | 8 procs | 8 | 296.9 | n/a | identical to the 4-proc run | M |
| GKE, 2 x n2-standard-4, 2 executors x 2 cores x 3g | 4 | 8 | 654.5 | 713 s | files, errors, sentences, by_section equal; total_chars +485 | M, n = 1 |
| GKE, 3 x n2-standard-4, 8 executors x 1 core x 1500m | 8 | 12 | 608.9 | 650 s | identical to the cluster 4-slot run | M, n = 1 |
| GKE, same 4-slot setup, 57 filings (diagnostic) | 4 | 8 | 30.8 | 50 s | exact match to the laptop reference (391 sentences, total_chars 21,386,857) | M, n = 1 |

What the numbers show and do not show: each cell is one run (n = 1), so there is no spread and a difference of a few percent is not a finding. They compare the parse step of one year of 10-Ks at 4 and 8 slots only. They do not show how a cluster scales to the 361,691-filing floor, and they say nothing about cost per filing unless the billed hours are added. The single machine and the cluster differ in more than slots (start-up, network path, partition balance, output location, and for 8 slots the vCPU count), so the ratio is a measurement of this setup, not a general speedup. A cluster that is slower at equal slots is an acceptable result and is reported as measured. Earlier extrapolation: one machine would parse all 33,895 10-Ks in about 26 minutes at 8 procs (E, decisions.md), so this table cannot by itself support a claim that the cluster is needed for parsing.

## 5. Teardown
See section 0, at the top. Repeat it after a failed or abandoned attempt too.

## 6. Cost estimate (all prices E; list prices, real costs come from the Billing report)
Prices used: n2-standard-4 $0.194 per hour (FACTS); GKE management fee $0.10 per hour for a cluster, offset by a monthly free tier for one zonal cluster (FACTS, not verified on the trial, so the table counts it in the upper line); pd-standard disk about $0.04 per GB-month (A, not in the docs, check the price page); network inside us-central1 between Cloud Storage and the nodes assumed free (A).

| Case | Assumptions | Estimate |
|---|---|---|
| Planned, 4 slots only | 2 nodes for 1.0 h (create 8 min, setup, one run of about 15 min, wait) | 2 x 0.194 x 1.0 = $0.39 compute (E); plus up to $0.10 fee; disks 200 GB for 1 h under $0.02 |
| Planned, 4 and 8 slots | 2 nodes for 1.0 h, then 3 nodes for 0.5 h | $0.39 + 3 x 0.194 x 0.5 = $0.68 compute; plus up to $0.15 fee; disks under $0.03 |
| Planned total (upper) | the larger case with the fee | about $0.85 (E) |
| Worst case, 3 nodes never deleted | 3 nodes, 24 h per day | 3 x 0.194 x 24 = $13.97 per day compute, $2.40 per day fee, $0.40 per day disks (A): about $16.8 per day, about $118 per week (E) |
| Worst case, 2 nodes never deleted | 2 nodes, 24 h per day | $9.31 + $2.40 + $0.27 = about $12.0 per day, about $84 per week (E) |

Remaining free-trial credit was $253.58 on 2026-11-16 (M). The run duration (15 minutes per run) is an assumption; the 57-file test took 80.4 s of submit time (M), and the single-machine 6,431-file run took 449.3 s (M), so a run of more than 15 minutes would be a finding in itself. Tell the assistant the actual hours the cluster existed so the estimate can be replaced by the Billing figure later.

## 7. Stop conditions (stop, run section 0, and paste back what is listed)
| Situation | What to paste back |
|---|---|
| Cluster creation prints a quota error (for example CPUS or N2_CPUS exceeded) or an authentication error | the full error text, and the output of `gcloud container clusters list`, `gcloud compute instances list` (the cluster may exist anyway, LESSONS 1) |
| Nodes not Ready after 10 minutes | `kubectl get nodes` and `kubectl describe nodes` (the Conditions part) |
| Driver or executor pods Pending for more than 10 minutes | `kubectl get pods -o wide` and `kubectl describe pod <name>` (the Events at the end; a message such as "Insufficient cpu" means the packing assumption in section 2 is wrong) |
| ErrImagePull or ImagePullBackOff | `kubectl describe pod <name>` Events, the output of the image list command in section 1 |
| spark-submit fails within seconds with "localhost:8080 connection refused" | run `pkill -f "kubectl proxy"`, start the proxy again (step 2.2) once; if it repeats, paste /tmp/submit_s4.log (last 40 lines) |
| Executor pods OOMKilled or the log shows many task failures | `kubectl get pods`, the last 80 lines of the driver log; do not raise the memory without telling the assistant (it changes the comparison) |
| RESULT line differs from the reference in any field except elapsed_s | the RESULT line and the output of `kubectl logs` for the driver, last 60 lines |
| Run takes more than 30 minutes with no progress in the driver log | the last 40 lines of the driver log; keep the cluster no longer than needed |
| HTTP 403 or other storage permission errors when reading or writing gs:// | the error text and the IAM output of step 3.1 |
| Anything that looks like billing you did not expect | stop, run section 0, paste the list outputs |

Never paste the project ID or bucket name in the repo; when you paste output to the assistant in chat, replace them with the placeholders.

## 8. Deviations and incidents (2026-11-17)
- A diagnostic run on the 57 dev filings (prefix 2025/, 4 slots, output c57) was added before the 8-slot run; it matched the laptop reference exactly (wall 50 s, elapsed_s 30.8).
- The third node was added between about 18:56 and 19:24 (exact time not recorded), so the cost estimate has an uncertain node-hour count.
- SPARK_HOME was empty in the new Cloud Shell session and had to be set to the existing spark-3.5.9-bin-hadoop3 folder.
- Cloud Shell credentials expired during the run ("no active account"); fixed with gcloud auth login.
- Cloud Shell was already inside tmux, so no new tmux session was started.
