"""Download throughput benchmark: main documents for a random sample of 2022-2026 10-K/8-K filings.

Usage (from repo root):
    set -a; source .env; set +a
    python src/ingest/bench_download.py --limit 300 --rate 5 --threads 4

Resumable. Writes data/bench/download_log.csv and data/bench/raw/<form>/<year>/<accession>.html
Stay at or below 10 requests per second (SEC fair access). Default is 5.
"""
import argparse
import csv
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
IDX_DIR = ROOT / "data" / "dev" / "idx"
OUT = ROOT / "data" / "bench"
RAW = OUT / "raw"
LOG = OUT / "download_log.csv"
LOG_COLS = ["accession", "cik", "form", "year", "status", "n_requests", "bytes", "t_index", "t_doc", "url"]

# measured form counts from the SEC full-index (exact form codes, no /A)
FLOOR = {"10-K": 35149, "8-K": 332469}      # filing years 2022-2026
TARGET = {"10-K": 49099, "8-K": 479361}     # filing years 2020-2026

UA = os.environ.get("SEC_USER_AGENT")


class RateLimiter:
    def __init__(self, rate):
        self.interval = 1.0 / rate
        self.lock = threading.Lock()
        self.next = time.monotonic()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.interval
        if t - now > 0:
            time.sleep(t - now)


class Blocked(Exception):
    pass


local = threading.local()
REQ = []                       # (kind, status, seconds, bytes)
REQ_LOCK = threading.Lock()
LOG_LOCK = threading.Lock()
STOP = threading.Event()


def session():
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
    return local.s


def get(url, kind, limiter):
    r = None
    for attempt in range(5):
        if STOP.is_set():
            raise Blocked("stopped")
        limiter.wait()
        t0 = time.perf_counter()
        try:
            r = session().get(url, timeout=60)
            status, nbytes = r.status_code, len(r.content)
        except requests.RequestException:
            status, nbytes = -1, 0
        dt = time.perf_counter() - t0
        with REQ_LOCK:
            REQ.append((kind, status, dt, nbytes))
        if status == 403:
            STOP.set()
            raise Blocked("HTTP 403: the SEC may have blocked this client. Stop and wait before retrying.")
        if status in (-1, 429, 500, 502, 503, 504):
            wait = float(r.headers.get("Retry-After", 2 ** attempt)) if r is not None and status == 429 else 2 ** attempt
            time.sleep(min(wait, 60))
            continue
        return r
    return r


def main_doc_url(html, form):
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="tableFile")
    if table is None:
        return None
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) >= 4 and cells[3].get_text(strip=True) == form:
            a = cells[2].find("a")
            if a and a.get("href"):
                return "https://www.sec.gov" + re.sub(r"^/ix\?doc=", "", a["href"])
    return None


def one(row, limiter, writer, fh):
    res = dict(accession=row["accession"], cik=row["cik"], form=row["form"], year=row["year"],
               status="", n_requests=0, bytes=0, t_index=0.0, t_doc=0.0, url="")
    t0 = time.perf_counter()
    n0 = len(REQ)
    try:
        nodash = row["accession"].replace("-", "")
        idx_url = f"https://www.sec.gov/Archives/edgar/data/{int(row['cik'])}/{nodash}/{row['accession']}-index.htm"
        r = get(idx_url, "index", limiter)
        res["t_index"] = time.perf_counter() - t0
        if r is None or r.status_code != 200:
            res["status"] = f"index_http_{None if r is None else r.status_code}"
        else:
            url = main_doc_url(r.text, row["form"])
            if url is None:
                res["status"] = "no_main_doc"
            else:
                t1 = time.perf_counter()
                d = get(url, "doc", limiter)
                res["t_doc"] = time.perf_counter() - t1
                res["url"] = url
                if d is None or d.status_code != 200:
                    res["status"] = f"doc_http_{None if d is None else d.status_code}"
                else:
                    out = RAW / row["form"] / str(row["year"]) / f"{row['accession']}.html"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(d.content)
                    res["status"] = "ok"
                    res["bytes"] = len(d.content)
    except Blocked as e:
        res["status"] = "blocked"
        print("!!", e, flush=True)
    res["n_requests"] = len(REQ) - n0   # approximate under concurrency
    with LOG_LOCK:
        writer.writerow(res)
        fh.flush()
    return res


def load_universe():
    rows = []
    for y in range(2022, 2027):
        for q in (1, 2, 3, 4):
            p = IDX_DIR / f"master_{y}_q{q}.idx"
            if not p.exists():
                continue
            started = False
            with open(p, encoding="latin-1") as f:
                for line in f:
                    if not started:
                        started = line.startswith("-----")
                        continue
                    parts = line.rstrip("\n").split("|")
                    if len(parts) < 5 or parts[-3] not in ("10-K", "8-K"):
                        continue
                    m = re.search(r"/([\d-]+)\.txt$", parts[-1])
                    if m:
                        rows.append(dict(cik=parts[0], form=parts[-3], date=parts[-2], accession=m.group(1)))
    df = pd.DataFrame(rows)
    df["year"] = df["date"].str[:4].astype(int)
    return df


def pct(vals, q):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(q * len(vals)))] if vals else float("nan")


def summarize(results, wall, rate):
    ok = [r for r in results if r["status"] == "ok"]
    print("\n===== SUMMARY (this run) =====")
    print(f"target rate {rate}/s | wall {wall:.0f}s | filings attempted {len(results)} | ok {len(ok)}")
    stat = {}
    for r in results:
        stat[r["status"]] = stat.get(r["status"], 0) + 1
    print("filing status:", stat)
    with REQ_LOCK:
        reqs = list(REQ)
    codes = {}
    for k, s, dt, nb in reqs:
        codes[s] = codes.get(s, 0) + 1
    print(f"requests: {len(reqs)} | achieved {len(reqs) / wall:.2f}/s | filings/s {len(ok) / wall:.3f} | http codes {codes}")
    for kind in ("index", "doc"):
        v = [dt for k, s, dt, nb in reqs if k == kind and s == 200]
        if v:
            print(f"latency {kind}: p50 {pct(v, .5):.2f}s p95 {pct(v, .95):.2f}s max {max(v):.2f}s (n={len(v)})")
    tot = sum(r["bytes"] for r in ok)
    print(f"bytes downloaded {tot / 1e6:.1f} MB | {tot / wall / 1e6:.2f} MB/s")
    by = {}
    for r in ok:
        by.setdefault(r["form"], []).append(r["bytes"])
    avg = {f: sum(v) / len(v) for f, v in by.items()}
    for f, v in by.items():
        print(f"  {f}: n={len(v)} mean {avg[f] / 1e3:.0f} KB")
    if len(reqs) and ok:
        print("\nPROJECTION (requests = 2 per filing; achieved rate from this run, not a guarantee)")
        r_ach = len(reqs) / wall
        for name, cnt in (("floor 2022-2026", FLOOR), ("target 2020-2026", TARGET)):
            n = sum(cnt.values())
            gb = sum(cnt[f] * avg.get(f, 0) for f in cnt) / 1e9
            print(f"  {name}: {n:,} filings, {2 * n:,} requests -> {2 * n / r_ach / 3600:.1f} h at {r_ach:.1f}/s; "
                  f"{2 * n / 8 / 3600:.1f} h at 8/s; {2 * n / 10 / 3600:.1f} h at 10/s; about {gb:.0f} GB of main documents")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--rate", type=float, default=5.0)
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    if not UA:
        sys.exit("SEC_USER_AGENT is not set. Run: set -a; source .env; set +a")
    if a.rate > 10:
        sys.exit("Refusing rate above 10 requests/s (SEC limit).")
    OUT.mkdir(parents=True, exist_ok=True)
    uni = load_universe()
    print(f"universe 2022-2026: {len(uni):,} filings ({uni.form.value_counts().to_dict()})")
    sample = uni.sample(frac=1, random_state=7).head(5000).reset_index(drop=True)   # fixed order; --limit takes a prefix
    done = set()
    if LOG.exists():
        old = pd.read_csv(LOG, dtype=str)
        done = set(old[old.status == "ok"].accession)
    todo = sample.head(a.limit)
    todo = todo[~todo.accession.isin(done)]
    print(f"to download now: {len(todo)} (already ok: {len(done)}) | rate {a.rate}/s | threads {a.threads}")
    new_file = not LOG.exists()
    limiter = RateLimiter(a.rate)
    results = []
    t0 = time.perf_counter()
    with open(LOG, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_COLS)
        if new_file:
            w.writeheader()
        with ThreadPoolExecutor(max_workers=a.threads) as ex:
            futs = [ex.submit(one, r, limiter, w, fh) for r in todo.to_dict("records")]
            for i, f in enumerate(as_completed(futs), 1):
                results.append(f.result())
                if i % 100 == 0:
                    el = time.perf_counter() - t0
                    print(f"  {i}/{len(todo)} | {el:.0f}s | {i / el:.2f} filings/s | ETA {(len(todo) - i) / (i / el) / 60:.1f} min", flush=True)
                if STOP.is_set():
                    break
    summarize(results, time.perf_counter() - t0, a.rate)


if __name__ == "__main__":
    main()
