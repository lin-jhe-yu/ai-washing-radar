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
Takes 1 to 2 minutes. Tags: v1 old parser; v2 fixed parser (source line wraps, ix:header). Use a new tag after any change in parse_lib.py. APIs enabled: container, compute, storage,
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
