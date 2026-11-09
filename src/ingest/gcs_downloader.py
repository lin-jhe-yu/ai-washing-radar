"""Download main documents listed in the manifest straight into Cloud Storage (run on a small VM).

Usage:
    export SEC_USER_AGENT="Your Name your_email@example.com"
    python gcs_downloader.py --manifest download_manifest.parquet --bucket BUCKET --phases 1 --rate 5 --threads 6 [--limit N]

Resumable: objects that already exist in the bucket are skipped. One request per filing. Never exceed 10 requests/s.
"""
import argparse
import csv
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

UA = os.environ.get("SEC_USER_AGENT")
STOP = threading.Event()
LOCK = threading.Lock()
REQ = []          # (status, seconds, bytes)
local = threading.local()


class RateLimiter:
    def __init__(self, rate):
        self.interval, self.lock, self.next = 1.0 / rate, threading.Lock(), time.monotonic()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.interval
        if t - now > 0:
            time.sleep(t - now)


def session():
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
    return local.s


def get(url, limiter):
    r = None
    for attempt in range(5):
        if STOP.is_set():
            return None
        limiter.wait()
        t0 = time.perf_counter()
        try:
            r = session().get(url, timeout=90)
            status, nb = r.status_code, len(r.content)
        except requests.RequestException:
            r, status, nb = None, -1, 0
        with LOCK:
            REQ.append((status, time.perf_counter() - t0, nb))
        if status == 403:
            STOP.set()
            print("!! HTTP 403: possible block. Stopping. Wait before retrying.", flush=True)
            return None
        if status in (-1, 429, 500, 502, 503, 504):
            wait = float(r.headers.get("Retry-After", 2 ** attempt)) if (r is not None and status == 429) else 2 ** attempt
            time.sleep(min(wait, 60))
            continue
        return r
    return r


def main(blob_factory=None, list_names=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--phases", default="1")
    ap.add_argument("--rate", type=float, default=5.0)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--failures", default="failures.csv")
    a = ap.parse_args()
    if not UA:
        sys.exit("SEC_USER_AGENT is not set.")
    if a.rate > 10:
        sys.exit("Refusing a rate above 10 requests/s.")
    m = pd.read_parquet(a.manifest)
    m = m[m.phase.isin([int(x) for x in a.phases.split(",")])]
    if blob_factory is None:
        from google.cloud import storage
        client = storage.Client()
        bkt = client.bucket(a.bucket)
        blob_factory = lambda path: bkt.blob(path)
        list_names = lambda prefix: {b.name for b in client.list_blobs(a.bucket, prefix=prefix)}
    done = set()
    for pref in sorted({f"raw/{f}/{y}/" for f, y in zip(m.form, m.year)}):
        done |= list_names(pref)
    todo = m[~m.gcs_path.isin(done)]
    if a.limit:
        todo = todo.head(a.limit)
    print(f"phase(s) {a.phases}: manifest {len(m):,} | already in bucket {len(m) - len(m[~m.gcs_path.isin(done)]):,} | to do {len(todo):,} | rate {a.rate}/s", flush=True)
    limiter = RateLimiter(a.rate)
    stats = {"ok": 0, "fail": 0, "bytes": 0}
    fails = []
    t0 = time.perf_counter()

    def one(row):
        if STOP.is_set():
            return
        r = get(row["url"], limiter)
        if r is None or r.status_code != 200:
            with LOCK:
                stats["fail"] += 1
                fails.append((row["accession"], "none" if r is None else r.status_code, row["url"]))
            return
        blob_factory(row["gcs_path"]).upload_from_string(r.content)
        with LOCK:
            stats["ok"] += 1
            stats["bytes"] += len(r.content)
            n = stats["ok"] + stats["fail"]
        if n % 500 == 0:
            el = time.perf_counter() - t0
            print(f"  {n:,}/{len(todo):,} | {el:.0f}s | {n / el:.2f} files/s | {stats['bytes'] / 1e9:.2f} GB | fail {stats['fail']} | ETA {(len(todo) - n) / (n / el) / 3600:.2f} h", flush=True)

    with ThreadPoolExecutor(max_workers=a.threads) as ex:
        list(ex.map(one, todo.to_dict("records")))
    wall = time.perf_counter() - t0
    with open(a.failures, "a", newline="") as fh:
        csv.writer(fh).writerows(fails)
    codes = {}
    for s, _, _ in REQ:
        codes[s] = codes.get(s, 0) + 1
    print(f"\nDONE in {wall:.0f}s | ok {stats['ok']:,} | fail {stats['fail']:,} | {stats['bytes'] / 1e9:.2f} GB | "
          f"requests {len(REQ):,} ({len(REQ) / max(wall, 1):.2f}/s) | http codes {codes}", flush=True)


if __name__ == "__main__":
    main()
