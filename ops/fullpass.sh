#!/usr/bin/env bash
# Resumable full Spark pass (Gate 3). Run in Cloud Shell. Plan: docs/FULL_PASS_RUN_PLAN.md. No secrets in this file.
#
# Usage: ./fullpass.sh <preflight|create|check-a|check-b|tenk [years...]|eightk|compare [years...]|teardown|status|all>
# Options (environment): DRY_RUN=1 print the commands, run nothing; KEEP_CLUSTER=1 no automatic teardown after a failure.
# Exit codes: 0 ok; 1 usage or preflight problem; 2 a step failed or a RESULT did not match (teardown runs unless KEEP_CLUSTER=1);
#             3 no usable gcloud account (no teardown is attempted); 4 the 3-hour limit was exceeded (teardown runs).
# Resumable: a step is skipped when gs://<bucket>/out/spark_full/logs/summary_<step>.txt exists. That file is written only after the
# RESULT and the ENV lines were verified. Nothing is retried automatically. Needs, next to this script or in $HOME:
# check_result.py and compare_stats.py (from src/analysis/). Never edits repo files. Estimates are E (estimates), not measurements.

set -uo pipefail

# ---- Expected numbers (the plan's values; M unless the plan says otherwise) -------------------------------------------------
EXP_ENV='lxml 6.1.3 libxml2 2.14.6'
EXP_A57='{"files":57,"errors":0,"sentences":391,"by_section":{"Business":109,"MD&A":18,"Risk Factors":264},"total_chars":21386857}'
EXP_B2='{"shards":2,"filings":2000,"skipped_non_200":0,"errors":0,"ai_sentences":6,"total_chars":11331767}'
EXP_2025='{"files":6431,"errors":0,"sentences":39818,"by_section":{"Business":12903,"MD&A":3039,"Risk Factors":23876},"total_chars":2330371992}'
EXP_8K='{"shards":329,"filings":327796,"skipped_non_200":0,"errors":0}'
YEARS_ORDER="2025 2022 2023 2024 2026"          # 2025 first: the reproduction check
files_per_year() { case "$1" in 2022) echo 7538;; 2023) echo 7118;; 2024) echo 6631;; 2025) echo 6431;; 2026) echo 6177;; *) echo 0;; esac; }
LIMIT_S=10800                                    # 3 hours from cluster creation
PENDING_LIMIT_S="${PENDING_LIMIT_S:-600}"        # one wait: driver pod Pending (or no phase) longer than this: fail
STEP_LIMIT_S="${STEP_LIMIT_S:-2700}"             # one wait: whole wait longer than this: fail
POLL_S="${POLL_S:-30}"                           # seconds between pod polls (tests set it to 1)
ZONE=us-central1-a
CLUSTER=aiwr-spark
# -----------------------------------------------------------------------------------------------------------------------------

DRY="${DRY_RUN:-0}"
LOGDIR="$HOME/fullpass_logs"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SPARK_HOME="${SPARK_HOME:-$HOME/spark-3.5.9-bin-hadoop3}"
export SPARK_HOME

say() { echo "[$(date -u +%H:%M:%S)] $*"; }
x() { echo "+ $*"; if [ "$DRY" != 1 ]; then "$@"; fi; }
header() { echo; echo "=== $1  (expected time $2, E; cost $3, E)"; }

find_helper() {
  for d in "$SCRIPT_DIR" "$HOME"; do [ -f "$d/$1" ] && { echo "$d/$1"; return 0; }; done
  echo "$SCRIPT_DIR/$1"
}
CHECK_RESULT="$(find_helper check_result.py)"
COMPARE_STATS="$(find_helper compare_stats.py)"

# ---- Session ---------------------------------------------------------------------------------------------------------------
init_names() {
  if [ "$DRY" = 1 ]; then PROJECT='<PROJECT>'; BUCKET='<BUCKET>'
  else
    PROJECT="$(gcloud config get-value project 2>/dev/null)"
    [ -n "$PROJECT" ] || { echo "No gcloud project is set."; exit 1; }
    BUCKET="aiwr-${PROJECT}"
  fi
  IMG="us-central1-docker.pkg.dev/${PROJECT}/aiwr/spark-parse:v3"
  OUT="gs://${BUCKET}/out/spark_full"
  mkdir -p "$LOGDIR"
}

auth_help() {
  echo "No usable gcloud account for this step ($1)."
  echo "Log in with the project-owner account: gcloud auth login, then gcloud auth list and"
  echo "gcloud config set account <owner-account>. If gcloud does not work, use the Console: Kubernetes Engine, Clusters, aiwr-spark, Delete."
  echo "No teardown was attempted. Run ./fullpass.sh teardown after you are logged in."
}
check_auth() {
  if [ "$DRY" = 1 ]; then echo "+ gcloud auth list (an ACTIVE account) and gcloud projects describe <PROJECT> (access)"; return 0; fi
  local acc
  acc="$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null | head -1)"
  [ -n "$acc" ] || { auth_help "no active account"; exit 3; }
  gcloud projects describe "$PROJECT" --format='value(projectId)' >/dev/null 2>&1 || { auth_help "the active account cannot read the project"; exit 3; }
}

cluster_exists() {
  [ "$DRY" = 1 ] && return 1
  [ -n "$(gcloud container clusters list --filter="name=$CLUSTER" --format='value(name)' 2>/dev/null)" ]
}

now() { date +%s; }
created_file() { echo "$LOGDIR/cluster_created_epoch"; }
stored_created() {
  local f; f="$(created_file)"
  if [ ! -f "$f" ] && [ "$DRY" != 1 ]; then
    gcloud storage cat "$OUT/logs/cluster_created_epoch" > "$f.tmp" 2>/dev/null && [ -s "$f.tmp" ] && mv "$f.tmp" "$f"
    rm -f "$f.tmp"
  fi
  [ -f "$f" ] && cat "$f"
}
check_limit() {
  local c; c="$(stored_created)" || return 0
  [ -n "$c" ] || return 0
  local age=$(( $(now) - c ))
  if [ "$age" -gt "$LIMIT_S" ]; then
    echo "3-hour limit exceeded (${age} s since cluster creation). Stopping."
    stop_and_exit 4 "3-hour limit"
  fi
}

restart_proxy() {
  x pkill -f "kubectl proxy"
  if [ "$DRY" = 1 ]; then echo "+ kubectl proxy --port=8001 (background) and curl localhost:8001/version"; return 0; fi
  nohup kubectl proxy --port=8001 > "$LOGDIR/proxy.log" 2>&1 &
  sleep "${PROXY_WAIT_S:-3}"
  curl -s localhost:8001/version | head -3 || true
}

session_init() {  # $1 = proxy (restart the proxy when the cluster exists)
  init_names
  [ "$DRY" = 1 ] || [ -x "$SPARK_HOME/bin/spark-submit" ] || say "Spark client not found at $SPARK_HOME (preflight downloads it)."
  if cluster_exists; then
    x gcloud container clusters get-credentials "$CLUSTER" --zone "$ZONE"
    [ "${1:-}" = proxy ] && restart_proxy
  fi
  return 0
}

# ---- Logs, summaries, failure handling ------------------------------------------------------------------------------------
upload_session_logs() {
  [ "$DRY" = 1 ] && return 0
  local f
  for f in "$LOGDIR"/*; do [ -f "$f" ] && gcloud storage cp "$f" "$OUT/logs/session/" >/dev/null 2>&1; done
  return 0
}
step_done() {  # $1 = step name
  if [ "$DRY" = 1 ]; then echo "+ gcloud storage ls $OUT/logs/summary_$1.txt  (skip the step if it exists)"; return 1; fi
  gcloud storage ls "$OUT/logs/summary_$1.txt" >/dev/null 2>&1
}
stop_and_exit() {  # $1 = code, $2 = reason
  say "STOP ($2). Exit code $1."
  if [ "$DRY" != 1 ] && [ -z "$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null | head -1)" ]; then
    auth_help "credentials lost"; exit 3
  fi
  upload_session_logs
  if [ "${KEEP_CLUSTER:-0}" = 1 ]; then
    echo "KEEP_CLUSTER=1: the cluster is kept and still bills. Delete it with ./fullpass.sh teardown."
  else
    do_teardown
  fi
  exit "$1"
}
fail_step() {  # $1 = reason; code 2 (stop_and_exit turns it into 3 and skips the teardown when credentials are gone)
  say "FAILED: $1"
  stop_and_exit 2 "$1"
}

# ---- Teardown (plan section 0) --------------------------------------------------------------------------------------------
do_teardown() {
  say "Teardown: stop the proxy, delete the cluster, list what is left."
  x pkill -f "kubectl proxy"
  if [ "$DRY" = 1 ]; then
    echo "+ kubectl get pods -A (saved to the logs), gcloud container clusters delete $CLUSTER --zone $ZONE --quiet"
  elif cluster_exists; then
    kubectl get pods -A > "$LOGDIR/pods_before_delete.txt" 2>&1 || true
    upload_session_logs
    gcloud container clusters delete "$CLUSTER" --zone "$ZONE" --quiet || say "Delete command failed: use the Console (Kubernetes Engine, Clusters, Delete) and run teardown again."
    [ -f "$(created_file)" ] && mv "$(created_file)" "$(created_file).old"
    gcloud storage rm "$OUT/logs/cluster_created_epoch" >/dev/null 2>&1 || true
  else
    echo "No cluster named $CLUSTER."
  fi
  local rep="$LOGDIR/teardown_check.txt"
  if [ "$DRY" = 1 ]; then
    echo "+ gcloud container clusters list / compute forwarding-rules list / compute addresses list / composer environments list --locations us-central1 / compute instances list / compute disks list"
    return 0
  fi
  {
    echo "--- clusters";           gcloud container clusters list 2>&1
    echo "--- forwarding rules";   gcloud compute forwarding-rules list 2>&1
    echo "--- addresses";          gcloud compute addresses list 2>&1
    echo "--- composer";           gcloud composer environments list --locations us-central1 2>&1
    echo "--- instances";          gcloud compute instances list 2>&1
    echo "--- disks";              gcloud compute disks list 2>&1
  } | tee "$rep"
  gcloud storage cp "$rep" "$OUT/logs/session/" >/dev/null 2>&1 || true
  echo "Expected: 0 clusters, 0 forwarding rules, 0 addresses, 0 composer environments; instances only the download VM, TERMINATED; disks only its disk (no gke- disks)."
  if gcloud container clusters list --format='value(name)' 2>/dev/null | grep -q .; then
    say "A cluster is still listed. Wait 5 minutes and run teardown again, or use the Console."
    return 1
  fi
}

# ---- Preflight ------------------------------------------------------------------------------------------------------------
do_preflight() {
  header "preflight" "2 min" "0 (list calls)"
  check_auth
  local bad=0
  if [ "$DRY" = 1 ]; then
    echo "+ checks: spark-submit 3.5.9 at SPARK_HOME (download if missing); python3 with pandas and pyarrow; helpers check_result.py, compare_stats.py"
    echo "+ checks: aiwr-dl TERMINATED; no other RUNNING instance (only gke- nodes when the cluster exists); 0 clusters or only $CLUSTER; 0 composer environments"
    echo "+ checks: image tag v3 in the registry; shard counts 87 and 242; 57 dev files; existing outputs under $OUT (information only)"
    return 0
  fi
  [ -f "$CHECK_RESULT" ] && [ -f "$COMPARE_STATS" ] || { echo "Missing check_result.py or compare_stats.py (upload them next to this script or to \$HOME)."; bad=1; }
  if [ ! -x "$SPARK_HOME/bin/spark-submit" ]; then
    say "Downloading the Spark client (about 300 MB, once; it stays in \$HOME)."
    ( cd "$HOME" && curl -fSLO https://dlcdn.apache.org/spark/spark-3.5.9/spark-3.5.9-bin-hadoop3.tgz && tar xzf spark-3.5.9-bin-hadoop3.tgz ) || bad=1
  fi
  "$SPARK_HOME/bin/spark-submit" --version 2>&1 | grep -q "3.5.9" || { echo "spark-submit is not version 3.5.9"; bad=1; }
  python3 -c "import pandas, pyarrow" 2>/dev/null || python3 -m pip install --user pandas pyarrow >/dev/null 2>&1
  python3 -c "import pandas, pyarrow" 2>/dev/null || { echo "python3 has no pandas or pyarrow (needed for compare)."; bad=1; }
  local st; st="$(gcloud compute instances describe aiwr-dl --zone "$ZONE" --format='value(status)' 2>/dev/null)"
  [ "$st" = "TERMINATED" ] || { echo "aiwr-dl status is '${st:-not found}', expected TERMINATED."; [ "$st" = "" ] || bad=1; }
  local running; running="$(gcloud compute instances list --filter='status=RUNNING' --format='value(name)' 2>/dev/null)"
  if cluster_exists; then
    echo "$running" | grep -v '^gke-' | grep -q . && { echo "A running instance that is not a cluster node:"; echo "$running"; bad=1; }
  else
    [ -z "$running" ] || { echo "Running instances (must be none before the cluster is created):"; echo "$running"; bad=1; }
  fi
  local cl; cl="$(gcloud container clusters list --format='value(name)' 2>/dev/null | grep -v "^$CLUSTER\$")"
  [ -z "$cl" ] || { echo "Another cluster exists: $cl"; bad=1; }
  [ -z "$(gcloud composer environments list --locations us-central1 --format='value(name)' 2>/dev/null)" ] || { echo "A Composer environment exists (shared project): stop and ask."; bad=1; }
  gcloud artifacts docker images list "us-central1-docker.pkg.dev/${PROJECT}/aiwr" --include-tags 2>/dev/null | grep -q "v3" || { echo "Image tag v3 not found in the registry."; bad=1; }
  local n2 n3 nd
  n2="$(gcloud storage ls "gs://${BUCKET}/raw8k/v1-s1000/phase2/shard-*.parquet" 2>/dev/null | wc -l | tr -d ' ')"
  n3="$(gcloud storage ls "gs://${BUCKET}/raw8k/v1-s1000/phase3/shard-*.parquet" 2>/dev/null | wc -l | tr -d ' ')"
  nd="$(gcloud storage ls "gs://${BUCKET}/2025/*.html" 2>/dev/null | wc -l | tr -d ' ')"
  echo "shards phase2=$n2 (expected 87), phase3=$n3 (expected 242), dev files=$nd (expected 57)"
  { [ "$n2" = 87 ] && [ "$n3" = 242 ] && [ "$nd" = 57 ]; } || echo "WARNING: a count differs (A: names or paths may differ); the RESULT checks decide."
  local have; have="$(gcloud storage ls "$OUT/logs/" 2>/dev/null | wc -l | tr -d ' ')"
  echo "Existing summary and log objects under $OUT/logs/: $have (finished steps are skipped)."
  [ "$bad" = 0 ] || { say "Preflight FAILED. Nothing was created."; exit 1; }
  say "Preflight OK."
}

# ---- Create ---------------------------------------------------------------------------------------------------------------
store_created() {  # epoch seconds: local file (persistent) and bucket copy
  echo "$1" > "$(created_file)"
  gcloud storage cp "$(created_file)" "$OUT/logs/cluster_created_epoch" >/dev/null 2>&1 || true
}
ensure_created_time() {  # cluster exists already: make sure a creation time is stored
  if [ "$DRY" = 1 ]; then echo "+ if no creation time is stored: gcloud container clusters describe $CLUSTER --zone $ZONE --format='value(createTime)', convert to epoch, store"; return 0; fi
  [ -n "$(stored_created)" ] && { echo "Creation time already stored ($(( ($(now) - $(stored_created)) / 60 )) min ago)."; return 0; }
  local ct ep
  ct="$(gcloud container clusters describe "$CLUSTER" --zone "$ZONE" --format='value(createTime)' 2>/dev/null)"
  ep="$(python3 -c 'import datetime,re,sys; s=re.sub(r"\.\d+","",sys.argv[1]).replace("Z","+00:00"); print(int(datetime.datetime.fromisoformat(s).timestamp()))' "$ct" 2>/dev/null)"
  case "$ep" in
    ''|*[!0-9]*) ep="$(now)"; echo "WARNING: could not read the cluster createTime ('${ct:-empty}'): the start time is unknown, storing now. The 3-hour limit counts from now."; ;;
    *) echo "Creation time taken from the cluster itself (createTime $ct)." ;;
  esac
  store_created "$ep"
}
do_create() {
  header "create" "5 to 8 min" "billing starts: about 0.5 to 0.7 USD per hour for 3 x n2-standard-4"
  check_auth
  if cluster_exists; then echo "SKIP: cluster $CLUSTER exists."; ensure_created_time; session_init proxy; return 0; fi
  x gcloud container clusters create "$CLUSTER" --zone "$ZONE" --num-nodes 3 --machine-type n2-standard-4 --disk-type pd-standard --disk-size 100 --scopes cloud-platform
  if [ "$DRY" != 1 ]; then
    cluster_exists || fail_step "cluster creation failed or is not listed (check the Console; it may exist, LESSONS 1)"
    store_created "$(now)"
  else
    echo "+ store the creation time in $(created_file) and in $OUT/logs/cluster_created_epoch"
  fi
  x gcloud container clusters get-credentials "$CLUSTER" --zone "$ZONE"
  x kubectl wait --for=condition=Ready nodes --all --timeout=600s
  if [ "$DRY" = 1 ]; then
    echo "+ kubectl create serviceaccount spark; kubectl create clusterrolebinding spark-role --clusterrole=edit --serviceaccount=default:spark (each only if missing)"
  else
    kubectl get serviceaccount spark >/dev/null 2>&1 || kubectl create serviceaccount spark
    kubectl get clusterrolebinding spark-role >/dev/null 2>&1 || kubectl create clusterrolebinding spark-role --clusterrole=edit --serviceaccount=default:spark --namespace=default
  fi
  restart_proxy
}

# ---- One Spark step: submit (or attach), wait, verify, write the summary --------------------------------------------------
pod_phase() { kubectl get pod "$1" -o jsonpath='{.status.phase}' 2>/dev/null; }

submit_spark() {  # name script input output
  local name="$1" script="$2" input="$3" output="$4" app pod
  app="parse-${name//_/-}"; pod="drv-${name//_/-}"
  local cmd=("$SPARK_HOME/bin/spark-submit" --master k8s://http://127.0.0.1:8001 --deploy-mode cluster --name "$app"
    --conf "spark.kubernetes.driver.pod.name=$pod" --conf spark.kubernetes.submission.waitAppCompletion=false
    --conf spark.executor.instances=8 --conf spark.executor.cores=1 --conf spark.executor.memory=1500m
    --conf spark.driver.cores=1 --conf spark.driver.memory=2g
    --conf "spark.kubernetes.container.image=$IMG"
    --conf spark.kubernetes.authenticate.driver.serviceAccountName=spark
    --conf spark.hadoop.fs.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem
    --conf spark.hadoop.fs.AbstractFileSystem.gs.impl=com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS
    --conf spark.hadoop.fs.gs.auth.type=COMPUTE_ENGINE
    "local:///opt/app/$script" "$input" "$output")
  echo "+ ${cmd[*]} > $LOGDIR/submit_$name.log 2>&1"
  [ "$DRY" = 1 ] || "${cmd[@]}" > "$LOGDIR/submit_$name.log" 2>&1
}

wait_for_pod() {  # pod; returns the final phase in $PHASE. Limits: Pending, whole wait, 3 hours (all end in fail_step)
  local pod="$1" fails=0 ticks=0 t0="$SECONDS" pend_since=-1 now_s
  while true; do
    PHASE="$(pod_phase "$pod")"
    if [ -z "$PHASE" ]; then
      fails=$((fails + 1))
      [ "$fails" -ge 10 ] && { check_auth; fail_step "cannot read pod $pod (proxy or credentials?)"; }
    else
      fails=0
      case "$PHASE" in Succeeded|Failed) return 0;; esac
    fi
    now_s="$SECONDS"
    case "${PHASE:-}" in
      Running) pend_since=-1 ;;
      *) [ "$pend_since" -lt 0 ] && pend_since="$now_s" ;;
    esac
    if [ "$pend_since" -ge 0 ] && [ $((now_s - pend_since)) -gt "$PENDING_LIMIT_S" ]; then
      fail_step "pod $pod has been ${PHASE:-without a phase} for more than ${PENDING_LIMIT_S} s (no room on the nodes, image pull, or proxy problem: see kubectl describe pod $pod)"
    fi
    if [ $((now_s - t0)) -gt "$STEP_LIMIT_S" ]; then
      fail_step "waiting for pod $pod took more than ${STEP_LIMIT_S} s (step limit)"
    fi
    ticks=$((ticks + 1))
    [ $((ticks % 10)) = 0 ] && say "pod $pod: ${PHASE:-unknown}"
    check_limit
    sleep "$POLL_S"
  done
}

verify_env() {  # file
  local f="$1" ok=0
  grep -Fxq -- "ENV driver $EXP_ENV" "$f" || ok=1
  grep -Fxq -- "ENV executors $EXP_ENV" "$f" || ok=1
  return "$ok"
}

spark_step() {  # name script input output expected_json time cost
  local name="$1" script="$2" input="$3" output="$4" expected="$5" pod phase
  pod="drv-${name//_/-}"
  header "$name" "$6" "$7"
  if step_done "$name"; then echo "SKIP: summary_$name.txt exists in the bucket."; return 0; fi
  check_auth; check_limit
  if [ "$DRY" = 1 ]; then
    echo "+ if pod $pod does not exist: submit; if Running or Pending: wait for it; if Succeeded: reuse its log; if Failed: save the log and stop (delete the pod to rerun)"
    submit_spark "$name" "$script" "$input" "$output"
    echo "+ poll kubectl get pod $pod every 30 s until Succeeded or Failed (3-hour limit applies)"
    echo "+ kubectl logs $pod > $LOGDIR/driver_$name.log; upload driver and submit logs to $OUT/logs/"
    echo "+ python3 $CHECK_RESULT $LOGDIR/lines_$name.txt '$expected'; check the two ENV lines equal 'ENV driver|executors $EXP_ENV'"
    echo "+ on success upload summary_$name.txt to $OUT/logs/ (this marks the step done); on mismatch: stop with code 2"
    return 0
  fi
  cluster_exists || fail_step "no cluster $CLUSTER: run ./fullpass.sh create first"
  kubectl get nodes >/dev/null 2>&1 || session_init proxy
  curl -s localhost:8001/version >/dev/null 2>&1 || restart_proxy
  phase="$(pod_phase "$pod")"
  case "$phase" in
    "")  say "Submitting $name."; submit_spark "$name" "$script" "$input" "$output" || fail_step "spark-submit failed for $name (see $LOGDIR/submit_$name.log)"
         wait_for_pod "$pod"; phase="$PHASE" ;;
    Running|Pending) say "Pod $pod is $phase from an earlier session: waiting for it."; wait_for_pod "$pod"; phase="$PHASE" ;;
    Succeeded) say "Pod $pod already succeeded: reusing its log." ;;
  esac
  kubectl logs "$pod" > "$LOGDIR/driver_$name.log" 2>&1 || true
  gcloud storage cp "$LOGDIR/driver_$name.log" "$OUT/logs/" >/dev/null 2>&1 || true
  [ -f "$LOGDIR/submit_$name.log" ] && gcloud storage cp "$LOGDIR/submit_$name.log" "$OUT/logs/" >/dev/null 2>&1
  if [ "$phase" != Succeeded ]; then
    fail_step "driver pod $pod ended as $phase. If you want a rerun: kubectl delete pod $pod, then start the script again (no automatic retry)."
  fi
  grep -E '^(ENV|RESULT)' "$LOGDIR/driver_$name.log" > "$LOGDIR/lines_$name.txt"
  {
    echo "STEP $name"
    echo "POD_START $(kubectl get pod "$pod" -o jsonpath='{.status.startTime}' 2>/dev/null)"
    echo "POD_END $(kubectl get pod "$pod" -o jsonpath='{.status.containerStatuses[0].state.terminated.finishedAt}' 2>/dev/null)"
  } >> "$LOGDIR/lines_$name.txt"
  cat "$LOGDIR/lines_$name.txt"
  local bad=0
  python3 "$CHECK_RESULT" "$LOGDIR/lines_$name.txt" "$expected" | tee "$LOGDIR/check_$name.txt" || bad=1
  verify_env "$LOGDIR/lines_$name.txt" && echo "OK ENV lines: $EXP_ENV (driver and executors)" || { echo "DIFF ENV lines (expected: $EXP_ENV for driver and executors)"; bad=1; }
  if [ "$bad" != 0 ]; then
    gcloud storage cp "$LOGDIR/lines_$name.txt" "$OUT/logs/FAILED_$name.txt" >/dev/null 2>&1 || true
    fail_step "result of $name does not match the expected values"
  fi
  gcloud storage cp "$LOGDIR/lines_$name.txt" "$OUT/logs/summary_$name.txt" >/dev/null 2>&1 || fail_step "could not write summary_$name.txt to the bucket"
  say "Step $name OK."
}

do_check_a() { spark_step a57 parse_job.py "gs://${BUCKET}/2025/*.html" "$OUT/checks/a57" "$EXP_A57" "2 min" "about 0.02 USD"; }
do_check_b() {
  header "check-b input" "1 min" "0"
  if step_done b2; then echo "SKIP: summary_b2.txt exists."; return 0; fi
  check_auth
  x gcloud storage cp "gs://${BUCKET}/raw8k/v1-s1000/phase2/shard-00000.parquet" "gs://${BUCKET}/raw8k/v1-s1000/phase3/shard-00049.parquet" "$OUT/checks/b_in/"
  [ "$DRY" = 1 ] || [ "$(gcloud storage ls "$OUT/checks/b_in/" 2>/dev/null | wc -l | tr -d ' ')" = 2 ] || fail_step "check B input folder does not hold exactly 2 shards"
  spark_step b2 parse_shards_job.py "$OUT/checks/b_in/*.parquet" "$OUT/checks/b2" "$EXP_B2" "2 min" "about 0.02 USD"
}

compare_year() {  # year; returns 0 identical (or already done), 1 different
  local y="$1" d="$LOGDIR/cmp"
  header "compare $y (per file, single machine against Spark)" "1 min" "0"
  if [ "$DRY" = 1 ]; then
    echo "+ gcloud storage ls $OUT/logs/summary_compare_$y.txt (skip if it exists)"
    echo "+ download out/parse10k/$y/stats.parquet and $OUT/10k/$y/stats to $d; python3 $COMPARE_STATS ref spark --left-name single --right-name spark; exit 0 means identical"
    return 0
  fi
  step_done "compare_$y" && { echo "SKIP: summary_compare_$y.txt exists."; return 0; }
  mkdir -p "$d/spark_$y"
  gcloud storage cp "gs://${BUCKET}/out/parse10k/$y/stats.parquet" "$d/ref_$y.parquet" >/dev/null 2>&1 || { echo "cannot download the single-machine stats for $y"; return 1; }
  gcloud storage cp -r "$OUT/10k/$y/stats" "$d/spark_$y/" >/dev/null 2>&1 || { echo "cannot download the Spark stats for $y"; return 1; }
  if python3 "$COMPARE_STATS" "$d/ref_$y.parquet" "$d/spark_$y" --left-name single --right-name spark | tee "$LOGDIR/compare_$y.txt"; then
    gcloud storage cp "$LOGDIR/compare_$y.txt" "$OUT/logs/summary_compare_$y.txt" >/dev/null 2>&1
    return 0
  fi
  gcloud storage cp "$LOGDIR/compare_$y.txt" "$OUT/logs/compare_$y.DIFF.txt" >/dev/null 2>&1
  return 1
}

do_tenk() {
  local years="${*:-$YEARS_ORDER}" y exp
  for y in $years; do
    case "$y" in 2022|2023|2024|2025|2026) ;; *) echo "unknown year $y"; exit 1;; esac
    if [ "$y" = 2025 ]; then exp="$EXP_2025"; else exp="{\"files\":$(files_per_year "$y"),\"errors\":0}"; fi
    if [ "$y" != 2025 ] && ! { [ "$DRY" = 1 ] || step_done compare_2025; }; then
      echo "Year 2025 is not verified yet (summary_compare_2025.txt missing): running 2025 first."
      do_tenk_year 2025 "$EXP_2025"
    fi
    do_tenk_year "$y" "$exp"
  done
}
do_tenk_year() {  # year expected
  local y="$1" exp="$2"
  spark_step "10k_$y" parse_job.py "gs://${BUCKET}/raw/10-K/$y/*" "$OUT/10k/$y" "$exp" "about $(( $(files_per_year "$y") * 609 / 6431 / 60 + 1 )) min" "about 0.1 to 0.15 USD"
  if [ "$y" = 2025 ]; then
    compare_year 2025 || fail_step "2025 per-file comparison differs from the single machine: stop before other years"
  fi
}

do_eightk() { spark_step 8k parse_shards_job.py "gs://${BUCKET}/raw8k/v1-s1000/phase*/shard-*.parquet" "$OUT/8k" "$EXP_8K" "5 to 15 min (A)" "about 0.1 USD"; }

do_compare() {
  local years="${*:-$YEARS_ORDER}" y bad=0
  check_auth
  for y in $years; do compare_year "$y" || bad=1; done
  [ "$bad" = 0 ] || { echo "At least one year differs (reported as measured, not forced to zero)."; exit 1; }
}

do_status() {
  check_auth
  echo "cluster: $(cluster_exists && echo exists || echo none)"
  local c; c="$(stored_created)" && [ -n "$c" ] && echo "cluster age: $(( ($(now) - c) / 60 )) min of $((LIMIT_S / 60)) min limit"
  local s
  for s in a57 b2 10k_2025 compare_2025 10k_2022 10k_2023 10k_2024 10k_2026 8k; do
    step_done "$s" && echo "done     $s" || echo "pending  $s"
  done
  [ "$DRY" = 1 ] || { cluster_exists && kubectl get pods 2>/dev/null | grep -E 'NAME|drv-' || true; }
}

all_done() {
  [ "$DRY" = 1 ] && return 1
  local s
  for s in a57 b2 10k_2025 compare_2025 10k_2022 10k_2023 10k_2024 10k_2026 8k; do step_done "$s" || return 1; done
}

do_all() {
  do_preflight
  if all_done; then echo "All steps are done: nothing to create."; else do_create; fi
  do_check_a; do_check_b; do_tenk; do_eightk
  upload_session_logs
  do_teardown
  echo "Next: ./fullpass.sh compare   (per-file comparison of the other years, no cluster needed)"
}

# ---- Main -----------------------------------------------------------------------------------------------------------------
cmd="${1:-}"; shift || true
case "$cmd" in
  preflight|create|check-a|check-b|tenk|eightk|compare|teardown|status|all) ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
init_names
case "$cmd" in
  teardown) check_auth; session_init; do_teardown; exit $? ;;
  status)   session_init; do_status; exit 0 ;;
  preflight) session_init; do_preflight ;;
  *) session_init proxy
     case "$cmd" in
       create) do_create ;;
       check-a) do_check_a ;;
       check-b) do_check_b ;;
       tenk) do_tenk "$@" ;;
       eightk) do_eightk ;;
       compare) do_compare "$@" ;;
       all) do_all ;;
     esac ;;
esac
