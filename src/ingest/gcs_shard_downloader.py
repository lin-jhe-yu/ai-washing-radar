"""Download 8-K main documents into Parquet shards (about 1,000 filings each), straight to Cloud Storage.

Usage on the VM:
    export SEC_USER_AGENT="Your Name your_email@example.com"
    python gcs_shard_downloader.py --manifest download_manifest.parquet --bucket BUCKET --phases 2,3
Local test (no GCP):
    python gcs_shard_downloader.py --manifest data/bulk/download_manifest.parquet --phases 2 --shard-size 20 \
        --limit-shards 2 --local-out /tmp/shards_test

Resumable: shards that already exist are skipped. A shard is only written when it is complete, so an
interrupted run loses at most the shard in progress. One request per filing. Never exceed 10 requests/s.
Shards are written under <prefix>-s<shard size>/phase<N>/shard-<k>.parquet, e.g. raw8k/v1-s1000/phase2/shard-00000.parquet.
Shard columns: accession, cik, form, filing_date, report_date, year, items, primary_document, http_status, n_bytes, content.
"""
import argparse
import io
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
KEEP = ["accession", "cik", "form", "filing_date", "report_date", "year", "items", "primary_document"]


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
            print("!! HTTP 403: possible block. Stopping without writing the shard in progress. Wait before retrying.", flush=True)
            return None
        if status in (-1, 429, 500, 502, 503, 504):
            wait = float(r.headers.get("Retry-After", 2 ** attempt)) if (r is not None and status == 429) else 2 ** attempt
            time.sleep(min(wait, 60))
            continue
        return r
    return r


def shard_name(prefix, phase, k):
    return f"{prefix}/phase{phase}/shard-{k:05d}.parquet"


def main(upload=None, list_names=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--bucket")
    ap.add_argument("--prefix", default="raw8k/v1")
    ap.add_argument("--phases", default="2,3")
    ap.add_argument("--shard-size", type=int, default=1000)
    ap.add_argument("--rate", type=float, default=5.0)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--limit-shards", type=int, default=0)
    ap.add_argument("--local-out")
    a = ap.parse_args()
    a.prefix = f"{a.prefix}-s{a.shard_size}"        # the shard size is part of the path, so different sizes never collide
    if not UA:
        sys.exit("SEC_USER_AGENT is not set.")
    if a.rate > 10:
        sys.exit("Refusing a rate above 10 requests/s.")
    if a.local_out:
        def upload(name, data):
            path = os.path.join(a.local_out, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(data)

        def list_names(prefix):
            base = os.path.join(a.local_out, prefix)
            return {os.path.join(prefix, f) for _, _, fs in os.walk(base) for f in fs} if os.path.exists(base) else set()
    elif upload is None:
        if not a.bucket:
            sys.exit("Give --bucket or --local-out.")
        from google.cloud import storage
        client = storage.Client()
        bkt = client.bucket(a.bucket)
        upload = lambda name, data: bkt.blob(name).upload_from_string(data)
        list_names = lambda prefix: {b.name for b in client.list_blobs(a.bucket, prefix=prefix)}

    m = pd.read_parquet(a.manifest)
    m = m[m.phase.isin([int(x) for x in a.phases.split(",")])]
    m = m.sort_values(["phase", "filing_date", "accession"]).reset_index(drop=True)
    shards = []
    for ph, g in m.groupby("phase", sort=True):
        g = g.reset_index(drop=True)
        for k in range(0, len(g), a.shard_size):
            shards.append((int(ph), k // a.shard_size, g.iloc[k:k + a.shard_size]))
    done = set(list_names(a.prefix + "/"))
    todo = [s for s in shards if shard_name(a.prefix, s[0], s[1]) not in done]
    n_files = sum(len(s[2]) for s in todo)
    if a.limit_shards:
        todo = todo[:a.limit_shards]
    print(f"phases {a.phases}: {len(m):,} filings in {len(shards)} shards | already written {len(shards) - n_shards_left(shards, done, a)} "
          f"| to do now {len(todo)} shards ({sum(len(s[2]) for s in todo):,} filings) | rate {a.rate}/s", flush=True)
    limiter = RateLimiter(a.rate)
    t0 = time.perf_counter()
    totals = {"shards": 0, "ok": 0, "fail": 0, "bytes": 0}
    for ph, k, g in todo:
        if STOP.is_set():
            break
        ts = time.perf_counter()
        rows = g.to_dict("records")

        def one(row):
            r = get(row["url"], limiter)
            if r is None:
                return -1, b""
            return r.status_code, (r.content if r.status_code == 200 else b"")

        with ThreadPoolExecutor(max_workers=a.threads) as ex:
            results = list(ex.map(one, rows))
        if STOP.is_set():
            break
        out = g[KEEP].copy()
        out["http_status"] = [s for s, _ in results]
        out["n_bytes"] = [len(c) for _, c in results]
        out["content"] = [c for _, c in results]
        buf = io.BytesIO()
        out.to_parquet(buf, compression="snappy", index=False)
        upload(shard_name(a.prefix, ph, k), buf.getvalue())
        ok = int((out.http_status == 200).sum())
        totals["shards"] += 1
        totals["ok"] += ok
        totals["fail"] += len(out) - ok
        totals["bytes"] += int(out.n_bytes.sum())
        el = time.perf_counter() - t0
        left = sum(len(s[2]) for s in todo[totals["shards"]:])
        rate = (totals["ok"] + totals["fail"]) / el
        print(f"  phase {ph} shard {k:05d}: {ok}/{len(out)} ok, {out.n_bytes.sum() / 1e6:.1f} MB raw, written {len(buf.getvalue()) / 1e6:.1f} MB "
              f"in {time.perf_counter() - ts:.0f}s | total {totals['shards']} shards, {rate:.2f} filings/s, fail {totals['fail']}, "
              f"ETA {left / max(rate, 0.01) / 3600:.2f} h", flush=True)
    wall = time.perf_counter() - t0
    codes = {}
    for s, _, _ in REQ:
        codes[s] = codes.get(s, 0) + 1
    status = "STOPPED (see message above)" if STOP.is_set() else "DONE"
    print(f"\n{status} in {wall:.0f}s | shards written {totals['shards']} | ok {totals['ok']:,} | fail {totals['fail']:,} | "
          f"{totals['bytes'] / 1e9:.2f} GB raw | requests {len(REQ):,} ({len(REQ) / max(wall, 1):.2f}/s) | http codes {codes}", flush=True)
    if STOP.is_set():
        sys.exit(2)


def n_shards_left(shards, done, a):
    return sum(1 for s in shards if shard_name(a.prefix, s[0], s[1]) not in done)


if __name__ == "__main__":
    main()
