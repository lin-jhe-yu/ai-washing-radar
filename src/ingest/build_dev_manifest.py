"""Build a reproducible dev-corpus manifest from SEC full-index master.idx files.

Usage (from repo root):
    set -a; source .env; set +a      # loads SEC_USER_AGENT
    python src/ingest/build_dev_manifest.py

Outputs:
    data/dev/idx/master_<year>_q<q>.idx   (cache)
    data/dev/manifest.csv
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

SEED = 42
YEARS = range(2020, 2027)
N_10K_PER_YEAR = 57          # about 400 total (measured count comes from the printout)
N_8K_PER_YEAR = 14           # about 100 total over 2022-2026 only
YEARS_8K = range(2022, 2027)
SLEEP = 0.2                  # about 5 requests per second

UA = os.environ.get("SEC_USER_AGENT")
if not UA:
    sys.exit("SEC_USER_AGENT is not set. Put it in .env and run: set -a; source .env; set +a")

ROOT = Path(__file__).resolve().parents[2]
IDX_DIR = ROOT / "data" / "dev" / "idx"
IDX_DIR.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "data" / "dev" / "manifest.csv"


def fetch_idx(year: int, q: int) -> Path | None:
    path = IDX_DIR / f"master_{year}_q{q}.idx"
    if path.exists() and path.stat().st_size > 0:
        return path
    url = f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{q}/master.idx"
    r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
    time.sleep(SLEEP)
    if r.status_code == 404:
        print(f"  {year} Q{q}: not available (404), skipped")
        return None
    r.raise_for_status()
    path.write_bytes(r.content)
    print(f"  {year} Q{q}: downloaded {len(r.content)/1e6:.1f} MB")
    return path


def parse_idx(path: Path) -> list[dict]:
    rows, started = [], False
    with open(path, encoding="latin-1") as f:
        for line in f:
            if not started:
                started = line.startswith("-----")
                continue
            p = line.rstrip("\n").split("|")
            if len(p) < 5:
                continue
            form = p[-3]
            if form not in ("10-K", "8-K"):      # exact match: no /A variants
                continue
            rows.append({
                "cik": p[0], "company": "|".join(p[1:-3]),
                "form": form, "date_filed": p[-2], "filename": p[-1],
            })
    return rows


def main():
    all_rows = []
    for y in YEARS:
        for q in (1, 2, 3, 4):
            path = fetch_idx(y, q)
            if path:
                all_rows += parse_idx(path)
    df = pd.DataFrame(all_rows)
    df["year"] = df["date_filed"].str[:4].astype(int)
    df["accession"] = df["filename"].str.extract(r"/([\d-]+)\.txt$")

    parts = []
    for y in YEARS:
        k = df[(df.form == "10-K") & (df.year == y)]
        parts.append(k.sample(n=min(N_10K_PER_YEAR, len(k)), random_state=SEED))
    for y in YEARS_8K:
        e = df[(df.form == "8-K") & (df.year == y)]
        parts.append(e.sample(n=min(N_8K_PER_YEAR, len(e)), random_state=SEED))
    manifest = pd.concat(parts).sort_values(["form", "date_filed"]).reset_index(drop=True)
    manifest.to_csv(OUT, index=False)

    print("\nUniverse (from the indexes just read):")
    print(df.groupby(["form", "year"]).size().unstack(0))
    print("\nManifest sample sizes:")
    print(manifest.groupby(["form", "year"]).size().unstack(0))
    print(f"\nTotal rows in manifest: {len(manifest)}  ->  {OUT}")


if __name__ == "__main__":
    main()