#!/usr/bin/env bash
# Tests for ops/fullpass.sh against stub gcloud, kubectl, curl and spark-submit programs. No cloud, no network.
# Run from the repo root: bash tests/test_fullpass_stubs.sh   (needs python3; takes about 30 s because of the polling tests)
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"
SP="$(mktemp -d)"; trap 'rm -rf "$SP"' EXIT
mkdir -p "$SP/bin" "$SP/spark/bin"

cat > "$SP/bin/gcloud" <<'STUB'
#!/bin/bash
S=$STUB; mkdir -p $S/bucket $S/pods $S/logs
m() { echo "$S/bucket/$(echo "$1" | sed -E 's#^gs://[^/]+/?##')"; }
echo "gcloud $*" >> $S/calls
case "$1 $2" in
 "config get-value") echo testproj;;
 "auth list") [ -f $S/noauth ] || echo acct;;
 "projects describe") [ -f $S/noauth ] && exit 1; echo testproj;;
 "container clusters") case "$3" in list) [ -f $S/cluster ] && echo aiwr-spark; exit 0;; create) touch $S/cluster;; delete) rm -f $S/cluster;;
     describe) cat $S/createtime 2>/dev/null;; esac;;
 "compute instances") [ "$3" = describe ] && echo TERMINATED;;
 "artifacts docker") echo "spark-parse v3";;
 "storage ls")
   p="${@:3}"; case "$p" in
     *phase2/shard-*) seq 1 87;; *phase3/shard-*) seq 1 242;; *2025/\*.html) seq 1 57;;
     *) f=$(m "$3"); if [ -d "$f" ]; then ls "$f"; elif [ -e "$f" ]; then echo "$3"; else exit 1; fi;; esac;;
 "storage cat") f=$(m "$3"); [ -e "$f" ] && cat "$f" || exit 1;;
 "storage rm") rm -rf "$(m "$3")";;
 "storage cp")
   args=(); for a in "${@:3}"; do [ "$a" = -r ] || args+=("$a"); done
   dst="${args[${#args[@]}-1]}"; unset 'args[${#args[@]}-1]'
   case "$dst" in gs://*) d=$(m "$dst");; *) d="$dst";; esac
   for s in "${args[@]}"; do
     case "$s" in gs://*) sf=$(m "$s");; *) sf="$s";; esac
     case "$dst" in */) mkdir -p "$d"; t="$d/$(basename "$s")";; *) mkdir -p "$(dirname "$d")"; t="$d";; esac
     if [ -e "$sf" ]; then cp -r "$sf" "$t"; else echo dummy > "$t"; fi
   done;;
esac
exit 0
STUB
cat > "$SP/bin/kubectl" <<'STUB'
#!/bin/bash
S=$STUB
case "$1" in
 get) if [ "$2" = pod ]; then pod=$3; [ -f $S/pods/$pod ] || exit 1; case "$*" in *phase*) cat $S/pods/$pod;; *) echo 2026-01-01T00:00:00Z;; esac; fi;;
 logs) cat $S/logs/$2;;
 proxy) exit 0;;
esac
exit 0
STUB
printf '#!/bin/bash\nexit 0\n' > "$SP/bin/curl"
cat > "$SP/spark/bin/spark-submit" <<'STUB'
#!/usr/bin/env python3
import os, sys
a = sys.argv[1:]
if "--version" in a:
    print("version 3.5.9", file=sys.stderr); sys.exit(0)
S = os.environ["STUB"]
name = a[a.index("--name") + 1]
pod = [x.split("=", 1)[1] for x in a if x.startswith("spark.kubernetes.driver.pod.name=")][0]
step = name.replace("parse-", "")
table = {"a57": "files=57 errors=0 sentences=391 by_section={'Business': 109, 'MD&A': 18, 'Risk Factors': 264} total_chars=21386857",
 "b2": "shards=2 filings=2000 skipped_non_200=0 errors=0 ai_sentences=6 total_chars=11331767",
 "10k-2025": "files=6431 errors=0 sentences=39818 by_section={'Business': 12903, 'MD&A': 3039, 'Risk Factors': 23876} total_chars=2330371992",
 "10k-2022": "files=7538 errors=0 sentences=1 by_section={} total_chars=1", "10k-2023": "files=7118 errors=0 sentences=1 by_section={} total_chars=1",
 "10k-2024": "files=6631 errors=0 sentences=1 by_section={} total_chars=1", "10k-2026": "files=6177 errors=0 sentences=1 by_section={} total_chars=1",
 "8k": "shards=329 filings=327796 skipped_non_200=0 errors=0 ai_sentences=900 total_chars=1"}
res = table[step]
if os.environ.get("STUB_BAD") == step:
    res = res.replace("errors=0", "errors=3")
ver = "lxml 6.1.3 libxml2 2.14.6"
open(f"{S}/logs/{pod}", "w").write(f"INFO noise\nENV driver {ver}\nENV executors {ver}\nRESULT {res} elapsed_s=1.0\n")
open(f"{S}/pods/{pod}", "w").write(os.environ.get("STUB_PHASE", "Succeeded"))
STUB
chmod +x "$SP/bin/"* "$SP/spark/bin/spark-submit"

FAILS=0
reset() { rm -rf "$SP/stub" "$SP/home"; mkdir -p "$SP/stub" "$SP/home"; }
# run <args...>: runs the script with stubs; output in $SP/out.txt; exit code in $RC
run() {
  ( export STUB="$SP/stub" HOME="$SP/home" PATH="$SP/bin:/usr/bin:/bin:$(dirname "$(command -v python3)")" SPARK_HOME="$SP/spark" POLL_S=1 PROXY_WAIT_S=0
    cp "$R/src/analysis/check_result.py" "$HOME/"
    printf '#!/usr/bin/env python3\nprint("IDENTICAL")\n' > "$HOME/compare_stats.py"
    cd "$R" && "$@" ) > "$SP/out.txt" 2>&1
  RC=$?
}
FP="$R/ops/fullpass.sh"
calls() { grep -c "$1" "$SP/stub/calls" 2>/dev/null || true; }
ok() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1   [$2]"; FAILS=$((FAILS + 1)); tail -5 "$SP/out.txt"; fi; }
logs_dir() { echo "$SP/stub/bucket/out/spark_full/logs"; }

reset; run "$FP" all
ok "1 good run: exit 0" '[ $RC = 0 ]'
ok "1 good run: 9 summaries, 1 create, 1 delete" '[ "$(ls $(logs_dir) | grep -c ^summary_)" = 9 ] && [ "$(calls "clusters create")" = 1 ] && [ "$(calls "clusters delete")" = 1 ]'
run "$FP" all
ok "2 rerun: exit 0, everything skipped, no second create" '[ $RC = 0 ] && grep -q "All steps are done" $SP/out.txt && [ "$(calls "clusters create")" = 1 ]'

reset; STUB_BAD=10k-2022 run "$FP" all
ok "3 mismatch: exit 2, FAILED file, teardown" '[ $RC = 2 ] && [ -f $(logs_dir)/FAILED_10k_2022.txt ] && [ ! -f $(logs_dir)/summary_10k_2022.txt ] && [ "$(calls "clusters delete")" = 1 ]'
rm -f "$SP/stub/pods/drv-10k-2022"; run "$FP" all
ok "3b resume after the mismatch: exit 0, finished steps skipped, 2022 redone" '[ $RC = 0 ] && grep -q "SKIP: summary_10k_2025" $SP/out.txt && [ -f $(logs_dir)/summary_10k_2022.txt ]'

reset; touch "$SP/stub/noauth"; run "$FP" all
ok "4 no account: exit 3, no delete" '[ $RC = 3 ] && [ "$(calls "clusters delete")" = 0 ]'

reset; KEEP_CLUSTER=1 STUB_BAD=a57 run "$FP" all
ok "5 KEEP_CLUSTER: exit 2, cluster kept" '[ $RC = 2 ] && [ -f $SP/stub/cluster ] && [ "$(calls "clusters delete")" = 0 ]'

reset; run "$FP" create; mkdir -p "$SP/home/fullpass_logs"; echo 1000 > "$SP/home/fullpass_logs/cluster_created_epoch"; run "$FP" check-b
ok "6 3-hour limit: exit 4, teardown" '[ $RC = 4 ] && grep -q "3-hour limit" $SP/out.txt && [ "$(calls "clusters delete")" = 1 ]'

reset; run "$FP" create; mkdir -p "$SP/stub/pods" "$SP/stub/logs"; echo Failed > "$SP/stub/pods/drv-a57"; echo x > "$SP/stub/logs/drv-a57"; run "$FP" check-a
ok "7 failed pod from an earlier session: exit 2" '[ $RC = 2 ] && grep -q "kubectl delete pod drv-a57" $SP/out.txt'

reset; run "$FP" create; run "$FP" tenk 2023
ok "8 2025 gate before another year" '[ $RC = 0 ] && grep -q "running 2025 first" $SP/out.txt && [ -f $(logs_dir)/summary_compare_2025.txt ] && [ -f $(logs_dir)/summary_10k_2023.txt ]'

# --- new in the hardening: wait limits and the create SKIP branch ---
reset; run "$FP" create; STUB_PHASE=Pending PENDING_LIMIT_S=2 run "$FP" check-a
ok "9 pod stuck Pending: exit 2, reason printed, teardown" '[ $RC = 2 ] && grep -q "has been Pending for more than 2 s" $SP/out.txt && [ "$(calls "clusters delete")" = 1 ]'

reset; run "$FP" create; STUB_PHASE=Running STEP_LIMIT_S=2 run "$FP" check-a
ok "10 step longer than the step limit: exit 2, reason printed, teardown" '[ $RC = 2 ] && grep -q "step limit" $SP/out.txt && ! grep -q "has been Pending" $SP/out.txt && [ "$(calls "clusters delete")" = 1 ]'

reset; touch "$SP/stub/cluster"; echo "2026-11-18T01:00:00.123456+00:00" > "$SP/stub/createtime"; run "$FP" create
EXPECT=$(python3 -c 'import datetime; print(int(datetime.datetime(2026,11,18,1,0,0,tzinfo=datetime.timezone.utc).timestamp()))')
ok "11 create SKIP, no stored time: createTime stored locally and in the bucket" '[ $RC = 0 ] && [ "$(cat $SP/home/fullpass_logs/cluster_created_epoch)" = "$EXPECT" ] && [ "$(cat $(logs_dir)/cluster_created_epoch)" = "$EXPECT" ] && grep -q "taken from the cluster itself" $SP/out.txt'
run "$FP" create
ok "11b create SKIP again: stored time kept, no second describe" '[ $RC = 0 ] && grep -q "already stored" $SP/out.txt && [ "$(calls "clusters describe")" = 1 ]'
reset; touch "$SP/stub/cluster"; echo "not a date" > "$SP/stub/createtime"; run "$FP" create
ok "11c unreadable createTime: warning, stores now" '[ $RC = 0 ] && grep -q "start time is unknown" $SP/out.txt && [ -s $SP/home/fullpass_logs/cluster_created_epoch ]'

echo "---"; if [ "$FAILS" = 0 ]; then echo "all fullpass stub tests passed"; else echo "$FAILS failed"; exit 1; fi
