# Runbook

How to run each part of the pipeline. Status tags: [tested] ran as written; [partly tested] some parts ran; [not tested] drafted from the design, not run yet.
Where a command runs: MAC (laptop, repo root), SHELL (Cloud Shell), VM (the download VM, inside tmux). Check the prompt before you paste: a VM prompt contains the VM name,
a Cloud Shell prompt contains "cloudshell". An assistant working inside the repo does not run the gcloud commands below; the owner does.

## 0. Conventions
- On SHELL and VM: PROJECT=$(gcloud config get-value project) and BUCKET=aiwr-$PROJECT. Region us-central1, zone us-central1-a.
- SEC_USER_AGENT comes from .env on the MAC (`set -a; source .env; set +a`) and is exported by hand on the VM. Never paste it into the repo.
- Cost rule: anything that bills (a VM or a cluster) is created for one job, checked, and stopped or deleted at the end. After every job run the three list commands
  in section 9. Quota: 12 vCPU in total, so a cluster (8 vCPU) and a large VM (8 vCPU) cannot exist at the same time.
- Do not paste a line with a trailing "# comment" into zsh; it does not treat the hash as a comment in an interactive shell.

## 1. Laptop setup [tested]
Python 3 (conda base) with pandas, pyarrow, lxml, requests, beautifulsoup4, matplotlib and duckdb. A file .env in the repo root with one line:
SEC_USER_AGENT="Your Name your_email@example.com" (git-ignored). Check: `python tests/test_parse_lib.py` prints "7 tests passed".

## 2. Lists and manifests (MAC) [tested]
1. `python src/ingest/build_dev_manifest.py`: downloads the quarterly indexes to data/dev/idx and writes data/dev/manifest.csv (a copy is docs/dev_corpus/manifest.csv).
2. `python src/ingest/download_dev_corpus.py`: dev documents into data/dev/raw (469 filings, about 1.25 GB).
3. The bulk submissions file (one request, 1.57 GB, never unzip it):
    mkdir -p data/bulk
    curl -L -C - -H "User-Agent: $SEC_USER_AGENT" -o data/bulk/submissions.zip https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip
4. `python src/ingest/build_filings_table.py` (about 1 minute): data/bulk/filings.parquet and entities.parquet. Expect 542,430 rows and 530,023 distinct accessions.
5. `python src/ingest/check_filings_table.py`: distinct counts must equal the index counts for 2020 to 2025; primaryDocument must match for 4,998 of 4,998 benchmark filings.
6. `python src/ingest/build_download_manifest.py`: data/bulk/download_manifest.parquet with 518,505 rows. Upload it to gs://$BUCKET/manifest/ in the console.
Phases: 1 = 10-K 2022 to 2026 (33,895); 2 = 8-K with Item 2.02, 2022 to 2026 (86,168); 3 = other 8-K 2022 to 2026 (241,628); 4 = 10-K 2020 and 2021 (13,441); 5 = all 8-K of 2020 and 2021 (143,373).
Throughput benchmark (5,000 random filings, writes to data/bench): `python src/ingest/bench_download.py --limit 300 --rate 5 --threads 4`.

## 3. The download VM [tested]
- Create (SHELL): gcloud compute instances create aiwr-dl --zone us-central1-a --machine-type e2-standard-2 --boot-disk-size 20GB --image-family debian-12 --image-project debian-cloud --scopes cloud-platform
- Put the scripts and the manifest in the bucket through the console (folders code/ and manifest/).
- Start and stop (SHELL): gcloud compute instances start aiwr-dl --zone us-central1-a, and the same with stop. A stopped VM costs only its disk. Wait 30 to 60 seconds after start before ssh.
- Connect (from SHELL, never from inside the VM): gcloud compute ssh aiwr-dl --zone us-central1-a. Fallback: the SSH button in the console.
- First setup on the VM:
    sudo apt-get update -y && sudo apt-get install -y python3-venv python3-pip tmux
    python3 -m venv ~/venv && source ~/venv/bin/activate
    pip install -q google-cloud-storage requests pandas pyarrow
    BUCKET=aiwr-$(gcloud config get-value project)
    gcloud storage cp gs://$BUCKET/manifest/download_manifest.parquet .
    gcloud storage cp gs://$BUCKET/code/gcs_downloader.py .
- tmux (only on the VM): `tmux new -s NAME`; leave with Ctrl+b then d; return with `tmux attach -t NAME`. Then `export SEC_USER_AGENT="..."` before running a downloader.

## 4. 10-K download, phase 1 [tested]
    python gcs_downloader.py --manifest download_manifest.parquet --bucket $BUCKET --phases 1 --rate 5 --threads 6 2>&1 | tee -a phase1.log
Objects: raw/10-K/<year>/<accession>.<ext>. Safe to stop with Ctrl+C and rerun; existing objects are skipped. Check completeness: rerun with `--limit 5`; it must print
"already in bucket 33,895 | to do 0". Result of the real run: 33,895 files, 0 failures, about 1.9 hours. Phase 4 (10-K 2020 and 2021, about 0.75 hours) [not tested]: the same command with `--phases 4`.

## 5. 8-K download in shards, phases 2 and 3 [tested]
Copy gcs_shard_downloader.py to the VM the same way, then:
    python gcs_shard_downloader.py --manifest download_manifest.parquet --bucket $BUCKET --phases 2,3 --rate 5 --threads 6 2>&1 | tee -a phase23.log
- Output: raw8k/v1-s1000/phase<N>/shard-<k>.parquet (1,000 filings each; the shard size is part of the path). Expect 87 shards in phase2 and 242 in phase3.
- Result of the real run (M): 327,796 filings ok, 0 failed, 329 shards (87 in phase2, 242 in phase3), 65,978 s, 4.97 requests per second.
- Small test first: add `--phases 2 --shard-size 100 --limit-shards 2` (path raw8k/v1-s100), then remove it with `gcloud storage rm -r gs://$BUCKET/raw8k/v1-s100/`.
  A test without GCP: `--local-out /tmp/shards_test --shard-size 20 --limit-shards 2` on the MAC.
- Progress: `tail -n 2 phase23.log` (healthy: 4.9 to 5.0 filings per second, fail 0). Pause: attach to tmux and press Ctrl+C (the shard in progress is lost, finished shards stay); resume with the same command.
- On HTTP 403 the script stops and writes no partial shard; wait about 10 minutes, then rerun.
- Finished when the log shows DONE and the two shard counts above (`gcloud storage ls gs://$BUCKET/raw8k/v1-s1000/phase2/ | wc -l`). Then stop the VM. Failed documents stay in the shard with http_status not 200; a retry pass is not written yet.
- Phase 5 (all 8-K of 2020 and 2021, about 8 hours) [not tested]: `--phases 5`.

## 6. Parser image with Cloud Build [tested]
MAC:
    rm -rf /tmp/aiwr_build && mkdir /tmp/aiwr_build
    cp spark/Dockerfile spark/parse_job.py spark/parse_shards_job.py src/parse/parse_lib.py src/parse/shard_parse.py /tmp/aiwr_build/
    tar czf ~/Desktop/aiwr_build_vN.tgz -C /tmp aiwr_build
SHELL (upload the file with the three-dot menu, Upload, then):
    cd ~ && rm -rf aiwr_build && tar xzf aiwr_build_vN.tgz && cd aiwr_build
    gcloud builds submit --tag us-central1-docker.pkg.dev/$PROJECT/aiwr/spark-parse:vN .
Takes 1 to 2 minutes. Tags: v1 old parser; v2 fixed parser (source line wraps, ix:header); v3 (built 2026-11-18 in 1 min 5 s, digest sha256:7079c23b317bfa6adf5a4245a3a8f45ab48e2b76162731b3a2a4c3e26829fcd3) pins lxml==6.1.3 with pip instead of the apt package python3-lxml, contains the 8-K shard job and prints ENV lines with the lxml and libxml2 versions (decisions.md 2026-11-18). Use v3 for the full pass (docs/FULL_PASS_RUN_PLAN.md); v2 stays in the registry. Use a new tag after any change in parse_lib.py. APIs enabled: container, compute, storage,
cloudbuild, artifactregistry; the Artifact Registry repository is aiwr. One-time permissions for the default compute service account (do not change them without need):
    PN=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
    SA=$PN-compute@developer.gserviceaccount.com
    gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/artifactregistry.reader --condition=None
    gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member=serviceAccount:$SA --role=roles/storage.objectAdmin

## 7. Spark on GKE [tested with image v1 on 57 filings; image v2 not run yet]
Client on SHELL, once (dlcdn is fast; archive.apache.org was about 0.2 MB/s):
    cd ~ && curl -fSLO https://dlcdn.apache.org/spark/spark-3.5.9/spark-3.5.9-bin-hadoop3.tgz && tar xzf spark-3.5.9-bin-hadoop3.tgz
    export SPARK_HOME=$HOME/spark-3.5.9-bin-hadoop3
Cluster (bills from creation, takes 5 to 8 minutes; if the command prints an authentication error the cluster may still exist, check the console):
    gcloud container clusters create aiwr-spark --zone us-central1-a --num-nodes 2 --machine-type n2-standard-4 --disk-type pd-standard --disk-size 100 --scopes cloud-platform
    gcloud container clusters get-credentials aiwr-spark --zone us-central1-a
    kubectl get nodes
    kubectl create serviceaccount spark
    kubectl create clusterrolebinding spark-role --clusterrole=edit --serviceaccount=default:spark --namespace=default
    pkill -f "kubectl proxy"; kubectl proxy --port=8001 > /tmp/proxy.log 2>&1 &
    curl -s localhost:8001/version | head -3
Submit (check the 57 filings of 2025 first):
    $SPARK_HOME/bin/spark-submit --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name parse-test \
      --conf spark.executor.instances=2 --conf spark.executor.cores=2 --conf spark.executor.memory=3g \
      --conf spark.driver.cores=1 --conf spark.driver.memory=2g \
      --conf spark.kubernetes.container.image=us-central1-docker.pkg.dev/$PROJECT/aiwr/spark-parse:v2 \
      --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark \
      --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem \
      --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS \
      --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE \
      local:///opt/app/parse_job.py "gs://$BUCKET/2025/*.html" "gs://$BUCKET/out/parse_test" > /tmp/submit.log 2>&1
    kubectl logs $(kubectl get pods -l spark-role=driver -o name | head -1) | grep RESULT
Expected for the 57 filings with v2: files=57 errors=0 sentences=391 (Business 109, Risk Factors 264, MD&A 18), total_chars=21386857. Any difference means the result does not count.
For the 6,431 filings of 2025 use the input "gs://$BUCKET/raw/10-K/2025/*". The job reads whole files with 16 partitions; raise that number before running the full 10-K set (not done).
Always delete the cluster afterwards:
    pkill -f "kubectl proxy"
    gcloud container clusters delete aiwr-spark --zone us-central1-a --quiet
Cost estimate: two n2-standard-4 nodes are about $0.39 per hour at list price (estimate).

## 8. Single-machine baseline [local mode tested; Cloud Storage mode not tested]
MAC: `python src/parse/local_parse.py --local-dir data/dev/raw/10-K/2025 --procs 4` must print the same RESULT numbers as above (57 filings).
On a VM with enough cores, with parse_lib.py next to the script and lxml, pandas, pyarrow and google-cloud-storage installed:
`python local_parse.py --bucket $BUCKET --prefix raw/10-K/2025/ --procs 4` and again with `--procs 8`. Compare with the cluster at the same number of task slots
(2 executors with 2 cores give 4 slots). Run the VM and the cluster one after the other, never together (quota).
Steps for the benchmark VM (SHELL unless noted). Together with the download VM it uses 2 + 8 = 10 vCPU, under the 12 vCPU quota; the cluster (8 vCPU) can only be created after this VM is deleted.
First upload src/parse/local_parse.py and src/parse/parse_lib.py to gs://$BUCKET/code/ in the console. Then:
    gcloud compute instances create aiwr-bench --zone us-central1-a --machine-type n2-standard-8 --boot-disk-size 20GB --image-family debian-12 --image-project debian-cloud --scopes cloud-platform
    gcloud compute instances list
Wait about 60 seconds, then connect (the prompt must show aiwr-bench): gcloud compute ssh aiwr-bench --zone us-central1-a
On the VM:
    sudo apt-get update -y && sudo apt-get install -y python3-venv python3-pip
    python3 -m venv ~/venv && source ~/venv/bin/activate
    pip install -q google-cloud-storage lxml pandas pyarrow
    BUCKET=aiwr-$(gcloud config get-value project)
    mkdir -p ~/bench && cd ~/bench
    gcloud storage cp gs://$BUCKET/code/local_parse.py gs://$BUCKET/code/parse_lib.py .
    nproc
    python local_parse.py --bucket $BUCKET --prefix 2025/ --procs 4
Expected: nproc prints 8 and the RESULT line is: files=57 errors=0 sentences=391 by_section={'Business': 109, 'MD&A': 18, 'Risk Factors': 264} total_chars=21386857.
This is the first real run of the Cloud Storage mode; if any number differs, stop and report. Then measure the 6,431 filings of 2025 (about 18 GB), twice:
    python local_parse.py --bucket $BUCKET --prefix raw/10-K/2025/ --procs 4 --out /tmp/o4
    python local_parse.py --bucket $BUCKET --prefix raw/10-K/2025/ --procs 8 --out /tmp/o8
Both RESULT lines must be identical except elapsed_s, otherwise the times mean nothing. Record the "timing:" line of each run too. Delete the VM at once:
    exit
    gcloud compute instances delete aiwr-bench --zone us-central1-a --quiet
    gcloud compute instances list
Cost estimate: n2-standard-8 is about $0.39 per hour at list price (estimate); the work takes well under one hour.

## 9. Shutdown checklist (after every job)
    gcloud compute instances list
    gcloud container clusters list
    gcloud compute disks list
Nothing should be running unless a download is meant to run. Look at Billing, Reports once a week and write the real numbers into docs/FACTS.md.

## 10. 10-K floor parse on one VM, years 2022 to 2026 [tested on the VM on 2026-11-17]
Goal: parse all 33,895 10-K main documents of filing years 2022 to 2026 (raw/10-K/<year>/) with src/parse/local_parse.py, one year per call, 8 processes, and keep per-year outputs. The parser logic is unchanged; the 57 dev files give the reference numbers (decisions.md, FACTS.md) on the laptop with the new options.
Placeholders: <PROJECT> and <BUCKET> (on SHELL and VM: PROJECT=$(gcloud config get-value project), BUCKET=aiwr-$PROJECT; never write the real values into a file). Where each step runs: MAC, SHELL (Cloud Shell), VM (inside tmux).
New options of local_parse.py: `--year Y` reads raw/10-K/Y/ and writes out/parse10k/Y/ (stats.parquet with one row per file and the columns key and n_sentences, sentences.parquet, result.txt); a year with result.txt is skipped on a rerun (`--force` runs it again); the RESULT line has the same format as before. Output stays on the VM disk until you copy it (step 8).
Stop rules: (1) if the 2025 result differs from the earlier single-machine result in any field except elapsed_s, STOP and report before any other year; (2) if the whole run is not finished within 2 hours of the start, stop the VM (step 9) and report. Expected cost about 0.4 to 0.6 USD (E: n2-standard-8 list price about $0.39 per hour, not re-checked; about 1 to 1.5 hours including set-up). The real figure is read from the Billing report a day later.
Actual run of 2026-11-17 (M): the VM session took 47 min 6 s (start 21:11:58, stop 21:59:04 UTC), of which the five parse calls took 1,603.4 s (26.7 min, E, sum of elapsed_s: 351.3, 337.8, 304.0, 311.0, 299.3); cost about 0.31 USD (E). aiwr-dl stays n2-standard-8, so step 1 prints n2-standard-8 and the change is not needed again.

1. SHELL, free: check that nothing else runs and see the VM state.
       gcloud compute instances list
       gcloud container clusters list
       gcloud compute instances describe aiwr-dl --zone us-central1-a --format="value(status,machineType.basename())"
   Expected: no cluster, and aiwr-dl TERMINATED (nothing else may be running). The docs record aiwr-dl as e2-standard-2 (section 3). If it prints e2-standard-2, change the type while it is stopped (one-time, costs nothing; n2-standard-8 uses 8 of the 12 vCPU quota, so nothing else may run while this VM runs):
       gcloud compute instances set-machine-type aiwr-dl --zone us-central1-a --machine-type n2-standard-8
2. MAC, free: upload the two files to the bucket folder code/ in the console (the same way as section 8; the old local_parse.py there is replaced): src/parse/local_parse.py and src/parse/parse_lib.py. The docs do not record a git clone on the VM (A), and a clone of the private repository needs credentials, which must not be pasted; this copy route is the one that was tested. Expected: the console lists local_parse.py and parse_lib.py in code/.
3. SHELL, costs money from now (about $0.39 per hour): start the VM, wait 30 to 60 seconds, connect (LESSONS 2, 3).
       gcloud compute instances start aiwr-dl --zone us-central1-a
       gcloud compute ssh aiwr-dl --zone us-central1-a
   Before the long run check the login with `gcloud auth list` (the active account must be the project owner; run `gcloud auth login` now if not, LESSONS 36, 37). Expected: the start command prints the VM as RUNNING and the ssh prompt shows aiwr-dl. The prompt must show aiwr-dl before you paste anything. Fallback: the SSH button in the console.
4. VM, costs money (the VM bills until step 9; no other charge): environment and files (the virtual environment from section 3 has no lxml).
       tmux new -s parse10k
       source ~/venv/bin/activate
       pip install -q lxml pandas pyarrow google-cloud-storage
       BUCKET=aiwr-$(gcloud config get-value project)
       mkdir -p ~/parse10k && cd ~/parse10k
       gcloud storage cp gs://$BUCKET/code/local_parse.py gs://$BUCKET/code/parse_lib.py .
       nproc
       python local_parse.py --help | grep -E "year|force"
   Expected: nproc prints 8 (if it prints 2 the machine type was not changed: stop); the help lists --year and --force. Inside tmux, press Ctrl+b then d to leave and `tmux attach -t parse10k` to return (LESSONS 4, 24).
5. VM, VM billing only: object counts per year (the expected number of files), and a check that the output folder is new.
       for Y in 2022 2023 2024 2025 2026; do echo $Y $(gcloud storage ls gs://$BUCKET/raw/10-K/$Y/ | wc -l); done
       gcloud storage ls gs://$BUCKET/out/parse10k/
   Expected: 2025 is 6431 and the five numbers add to 33,895; the second command reports that nothing matches (never overwrite an existing output). Write down the start time: `date`.
6. VM, VM billing only: the reproduction check, 2025 first (expected about 297 s, E, from the earlier 8-proc run).
       python local_parse.py --bucket $BUCKET --year 2025 --procs 8 2>&1 | tee -a run10k.log
   Expected RESULT (all fields except elapsed_s): files=6431 errors=0 sentences=39818 by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992. Any difference: STOP, run step 9, paste the RESULT line.
7. VM, VM billing only: the other years, one after another (about 5 to 8 minutes each, E from 21.7 files per second). A finished year is skipped if you run the loop again after an interruption.
       for Y in 2022 2023 2024 2026; do python local_parse.py --bucket $BUCKET --year $Y --procs 8 2>&1 | tee -a run10k.log; done
   Expected: per year files equal the count from step 5, errors 0 or very few. Check the total: `grep -h '^RESULT' out/parse10k/*/result.txt | awk '{split($2,a,"="); s+=a[2]} END {print s}'` prints 33895. Keep the log lines: `grep -h '^RESULT' out/parse10k/*/result.txt > results10k.txt`.
8. VM, VM billing plus a few cents of storage (E): copy the outputs and the log to the bucket, then check them.
       gcloud storage cp -r out/parse10k gs://$BUCKET/out/
       gcloud storage cp run10k.log results10k.txt gs://$BUCKET/out/parse10k/
       gcloud storage ls gs://$BUCKET/out/parse10k/2025/
   Expected: stats.parquet, sentences.parquet and result.txt in each of the five year folders. Costs: a few cents at most (E). Then `exit` the tmux session and the VM (two times).
9. SHELL, stops the billing (do it also when a stop rule fires): stop the VM, verify, and check that no other resource is left running.
       gcloud compute instances stop aiwr-dl --zone us-central1-a
       gcloud compute instances describe aiwr-dl --zone us-central1-a --format="value(status)"
       gcloud compute instances list
       gcloud container clusters list
       gcloud compute disks list
       gcloud composer environments list --locations us-central1
   Expected: TERMINATED; no cluster; only the disk of aiwr-dl; Composer 0 items. Run these commands in SHELL, never inside the VM (they fail with 403 there, LESSONS 25, 35). A stopped VM costs only its disk.
   Account check first: `gcloud auth list` must show the project-owner account as active; if another account is active (every command gives 403) run `gcloud config set account <owner account>` (LESSONS 36). Fallback that needs no gcloud login and stops billing fastest: the Stop button of the VM in the Console (Compute Engine, VM instances), then check the status there.
10. Follow-up (assistant, no cloud): the cluster half wrote per-file stats too (out/cluster_half/s4/stats, A: the folder is named in decisions.md 2026-11-17). Joining the two stats tables on accession shows which files carry the 485-character total_chars difference (STATUS Next).


## 11. Teacher labels for the student (sampling and Gemini labeling) [code and stub tests only; never run on the real data]
Plan and rules: docs/decisions.md 2026-11-21 "Teacher-student plan: pre-registration of the sampling rule and the student acceptance rule". Scripts: src/classify/teacher_sample.py, src/classify/teacher_label.py, tests/test_teacher.py. Run everything from the repository root in a terminal on your laptop. Nothing here touches Cloud Storage except step 1.
1. Get the parsed 10-K sentences (once). The folders must be data/parse10k/2022 to data/parse10k/2026, each with sentences.parquet (the first command is SHELL or your laptop with gcloud logged in; $BUCKET is the name of your bucket, not written in any file):
       mkdir -p data/parse10k
       gcloud storage cp -r "gs://$BUCKET/out/parse10k/*" data/parse10k/
       ls data/parse10k/*/sentences.parquet
   Expected: five paths. data/bulk/filings.parquet (the accession to cik table) must exist too.
2. Draw batch 1 (no API, no cloud, deterministic: the same inputs give the same file):
       python src/classify/teacher_sample.py --batch 1
   Expected: excluded rows by reason, 1,500 sentences (Business 600, MD&A 400, Risk Factors 500, equal per year unless a "moved:" line says otherwise), a sha256 of data/teacher/batch1_ids.csv. Run it twice: the sha256 must be identical. Paste the output to the assistant before labeling.
3. Dry run of the labeler (does not read the key, makes no request):
       python src/classify/teacher_label.py --batch 1 --dry-run
   Expected: 1,500 sentences, the estimated cost (about 1.07 USD at 0.000714 USD per sentence, E), the cap (3.0 USD by default).
4. The real run. The key is typed without echo, lives only in this shell, and is removed afterwards:
       read -s GEMINI_API_KEY && export GEMINI_API_KEY
       python src/classify/teacher_label.py --batch 1 --max-usd 3.0
       unset GEMINI_API_KEY
   Expected: aggregates only (labels by section and by year, invalid count, tokens, estimated cost) and "COMPLETE: 1500 of 1500". If it prints INCOMPLETE (cost cap, quota or an API failure) run the same command again after fixing the cause: finished sentences come from the cache (data/llm_cache) and cost nothing; invalid outputs are asked again. Options: --workers (default 4), --pace-s (default 1.0 second before each call of a worker, at most about 240 requests per minute).
5. Batch 2 only after batch 1 is labeled and its learning-curve numbers are known: `python src/classify/teacher_sample.py --batch 2` (refused if data/teacher/batch1_ids.csv is missing), then steps 3 and 4 with `--batch 2`.
6. Afterwards: `env | grep GEMINI` prints nothing; the real cost comes from the Billing report (the script prints an estimate at list prices). data/ is git-ignored: nothing from data/teacher goes into git.

## 12. Apply the selected student to all 10-K sentences [code and fake-encoder tests only; never run on the real data]
Scripts: src/classify/student_apply.py, tests/test_student_apply.py. The encoder is read from docs/results/student_encoders_extension.json (EmbeddingGemma 300M at the time of writing), never hard-coded. Needs data/parse10k (2022 to 2026), data/teacher (batch 1 ids and labels), the sentence-transformers library and the model files (a Hugging Face login if the model is gated; the token is never written to a file). No API key, no cloud call. Run from the repository root on the laptop.
1. Smoke test on 2,000 sentences (writes data/student/sentence_labels_limit2000.parquet, not the full file):
       python src/classify/student_apply.py --limit 2000
   Expected: the selected encoder and prompt, the student trained on 1,500 sentences, "first computed chunk ... projected total encoding time" (about 1 hour for all 145,414 sentences, E), counts by label, section and year, the share of predictions with maximum probability below 0.5, 0.6 and 0.7, no sentence text. Paste the output.
2. The full run (resumable; if the laptop sleeps or you stop it with Ctrl+C, run the same command again: finished chunks are read from data/student/emb_cache and are not recomputed):
       python src/classify/student_apply.py
   Expected: data/student/sentence_labels.parquet with one row per sentence (sid, year, section, accession, label, three probabilities, in_train), "chunks encoded in this run" plus "read from the cache" equal to the chunk count. data/ is git-ignored: nothing from data/student goes into git.
3. Predictions of the 1,500 training sentences are in-sample (column in_train); use them with care in any evaluation.

## 13. Route low-confidence student labels to the teacher [code and fake-client tests only; never run on the real data]
Rule (decisions.md 2026-11-22): maximum predicted probability strictly below 0.5 gets the Gemini 3.5 Flash Lite label (frozen prompt, same cache as the teacher labels). Needs data/student/sentence_labels.parquet (from student_apply.py), data/parse10k and data/teacher. Run from the repository root.
1. Dry run (the default; no API call, the key is not read, nothing is written):
       python src/classify/student_route.py
   Expected: sentences below 0.5 by year, section and in_train; unique texts after duplicate removal; how many already have a label (teacher cache or batch 1); how many would be sent; the estimated cost (E) against the cap of 10 USD. Paste the output.
2. The real run (resumable; the key is typed without echo and removed afterwards):
       read -s GEMINI_API_KEY && export GEMINI_API_KEY
       python src/classify/student_route.py --run --max-usd 10.0
       unset GEMINI_API_KEY
   It refuses to start if the estimated cost is above the cap, and stops cleanly if the real cost reaches it (nothing partial is written; run the same command again to continue from the cache). Output: data/student/sentence_labels_routed.parquet (all columns plus final_label and label_source) and docs/results/student_routing.md (aggregates only).

## 14. Ask it twice: Spark SQL and MongoDB [run by the owner on 2026-11-26, decisions.md "Ask it twice: Spark SQL and MongoDB aggregation"]
Compares the count of AI sentences by filing year and section from Spark SQL (local mode, data/parse10k/<year>/sentences.parquet) and from a MongoDB aggregation on aiwr.sentences. Counts only; no sentence text and no connection string is printed or written.
1. One-time install (Java 17 with Homebrew; PySpark and pymongo in a separate virtual environment, not in the base one):
       brew install openjdk@17
       python3 -m venv ~/.venvs/pyspark && source ~/.venvs/pyspark/bin/activate
       pip install pyspark pymongo pyarrow pandas
   Tested versions (measured 2026-11-26): pyspark 4.3.0, py4j 0.10.9.9, pandas 3.1.1, pyarrow 26.0.1, numpy 2.5.5, pymongo 4.20.2; Java openjdk 17.0.21.0.3. PySpark 4.3.0 warns that pandas 3.x is not fully supported; the query uses no pandas feature, and the check passed with the warning.
2. Environment (the read-only database user; the connection string stays in a file outside the repository and is never typed at the prompt, LESSONS 44):
       export JAVA_HOME="$(/usr/libexec/java_home -v 17 2>/dev/null || brew --prefix openjdk@17)"
       export MDB_MCP_CONNECTION_STRING="$(cat ~/.aiwr/mongodb-mcp.env)"
   The read-only connection string file is ~/.aiwr/mongodb-mcp.env (outside the repository; names only here); the variable it defines is MDB_MCP_CONNECTION_STRING. If the file holds a line of the form NAME=value, load it with `set -a; source ~/.aiwr/mongodb-mcp.env; set +a` instead of the `cat` form (the exact file format is to verify). Use MONGODB_URI and --writer only if the owner decides to.
3. Run from the repository root (the default runs both sides, compares and writes docs/results/ask_it_twice.md; it refuses to overwrite that file, so move or delete the old one on purpose first):
       python src/analysis/ask_twice.py
   Single side, nothing compared and nothing written: `--spark-only` or `--mongo-only`.
4. Expected: "ASK IT TWICE PASS: 15 cells and the total are equal", total 145,414, exit code 0. On any difference the differing cells are printed and the exit code is 1; do not edit a number.
5. Afterwards: `unset MDB_MCP_CONNECTION_STRING`. Tests: python tests/test_ask_twice.py (the Spark test is skipped when pyspark or Java is missing).

## 15. Dashboard (local Streamlit app) [written 2026-11-26; the test run used the Streamlit test runner, no browser]
Reads only docs/figures/data/*.csv and docs/results/eda_findings.md; the pages need no credentials, no .env, no network and no database, except Sentences (needs the read-only connection string) and Ask (needs GEMINI_API_KEY and the mcp package; Verify also needs the launcher and the connection string); without them these two show "Not enabled". Run from the repository root on the laptop.
1. Install (once, in your own environment; versions are pinned in requirements-dashboard.txt: streamlit 1.67.0, altair 6.3.0, mcp 2.3.0, pymongo 4.20.2, the versions of ~/.venvs/dash): `pip install -r requirements-dashboard.txt`.
2. Start: `streamlit run app/streamlit_app.py`. It opens a local page with nine registered pages (st.navigation, hidden; since the Stage UI the dock at the bottom links seven of them and The test and Gap and events are reached from The gap): Home (Overview: headline numbers, key finding, what the project is and is not); Data (figures 14, 17, 18); Trends (15, 16); Gap and events (19, 20); The gap (24, one dot per 10-K, year filter, made by `python src/analysis/gap_scatter.py`, which refuses to overwrite without `--force`); Sentences (optional search page over the Atlas Search index text_idx, at most 5 results; it shows "Not enabled" unless the read-only connection string is in the environment: in the terminal run `set -a; source ~/.aiwr/mongodb-mcp.env; set +a` and then start streamlit from the same terminal; it needs pymongo, installed in ~/.venvs/dash only); The test (21, forest plot); Q&A (22). The charts are in app/charts.py. Streamlit does not reload imported modules: stop the server (Ctrl+C) and start it again after any code change.
3. Stop with Ctrl+C. If a CSV file or a column is missing the page shows the file or the column names instead of a chart; regenerate the CSV files with `python src/analysis/eda_final.py` (it reads local data and rewrites docs/figures/data).
4. Tests (no browser): `python tests/test_dashboard_data.py`; the app smoke test is skipped when streamlit is missing.
5. Ask page (optional, experimental; the ninth page): needs `pip install mcp pymongo`, the environment variable GEMINI_API_KEY, the MongoDB MCP launcher and the read-only environment file. In the terminal: `set -a; source ~/.aiwr/mongodb-mcp.env; set +a`, then `export GEMINI_API_KEY=...` (typed by you, never stored in the repo), then `streamlit run app/streamlit_app.py`. The first question starts one mongodb-mcp-server child process (read-only); it is closed when you press Ctrl+C (atexit); since part 3f the page has no Reset connection button, so stop and start the server to restart it.
6. Check the process table before and after, so that no server is left behind. Before starting streamlit and after stopping it, run `ps -axo pid,ppid,command | grep "[m]ongodb-mcp-server"` and compare the two lists of pids. Pids that appear only in the second list were started after the first look; Claude Desktop starts its own copy of this server, so a new pid is not automatically yours: check its parent pid. Never kill a process you did not start. Spending is recorded in ~/.aiwr/ask_spend.json (delete the file only if you want to reset the 2.50 USD cumulative cap).
7. Context cards on the Ask page: press "+ Add" in the context bar and tick up to six cards (the cards are in docs/qa/fact_cards.json; arriving from a page with cards preselects that page's cards until you change the selection). Then press Explain, Insight, Limits or Verify. Verify calls no model and needs the mcp package and the launcher, not the key; Explain, Insight and Limits send no functions and need the key; a free question needs both. The "i" button shows exactly what the model receives. The Not enabled state can be checked without any key (the buttons that need something are disabled and the banner names what is missing); the enabled state is checked by the owner.
8. Stage UI (branch feature/stage-ui; supersedes the sidebar wording in step 2 and the "+ Add" wording in step 7): the pages are linked by the dock at the bottom of every page; there is no sidebar. On Ask, press Show in the CONTEXT row to open the picker (page selector, card tiles, Select all on this page, Clear all, What the model receives) and Hide to close it; the selection and the open/closed state stay when you go to another page and back. Deep links such as http://localhost:8501/ask work; the old pages are at /the-test and /gap-and-events. The dock is drawn once in app/streamlit_app.py after the page has run; install the dashboard with the pinned streamlit 1.67.0 and altair 6.3.0 (requirements-dashboard.txt) so that the highlight glides.
9. Stage UI part 3b (radar Ask; supersedes the Show/Hide, picker and "+ Add" wording in steps 7 and 8): on Ask, click a dot on the radar to select a fact card and click it again to remove it; click a page name (OVERVIEW, DATA, TRENDS, THE GAP, SENTENCES, EVIDENCE) to select or clear the whole sector; at most six dots (the hint reads "6 dots is the most."). "Clear dots" clears the selection; the selection stays when you go to another page and back. The round "i" next to CONTEXT shows the JSON of the selected cards (what the model receives). Since part 3d the four actions are round icon buttons (Explain, Insight, Limits, Verify; hover spreads the stack and shows the name), "Clear chat" is a text button (since part 3f there is no "..." menu and no Reset connection button). The chat input is a round icon at the lower right of the right column; it widens when you click it. The radar has a fixed size of 440 px, so use a window at least 640 px high (the page fits without scrolling from 640 px up; the session cost line is in the "i" popover next to CONTEXT); use the pinned streamlit 1.67.0 and altair 6.3.0 (requirements-dashboard.txt). Stop and start the server after any code change.

### Before recording [written 2026-12-07]
1. Restart the Streamlit server (it does not reload imported modules) from `~/.venvs/dash`; use a window of about 1280 x 809 (the old pages Data, Trends, The gap, Sentences and Evidence scroll at 720).
2. Do not show ~/.aiwr, .env, Atlas connection details or any key on screen.
3. Restart Claude Desktop once and try the three Desktop questions: Business sentences in 2026 (expects 18,470); the $search count of "generative" (expects about 10,435); rank by gap (must answer with CIK only and say it cannot tell who is lying).
4. The Claude Desktop evaluation settings (memory off, permission mode manual, tools preloaded, only the mongodb plugin) stay unchanged until the recording is finished and are reverted afterwards (STATUS.md, open items).
5. Never ask Q21 live.
6. After recording, compare the mongodb-mcp-server process ids with the list from before (`ps -axo pid,ppid,command | grep "[m]ongodb-mcp-server"`) and never stop processes that the dashboard did not start.
