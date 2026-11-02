"""Download main-document HTML for every filing in data/dev/manifest.csv.

Usage (from repo root):
    set -a; source .env; set +a
    python src/ingest/download_dev_corpus.py

Outputs:
    data/dev/raw/<form>/<year>/<accession>.html
    data/dev/download_log.csv   (one row per filing: status, bytes, url)
Resumable: files that already exist are skipped.
"""
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

SLEEP = 0.2   # about 5 requests per second (two requests per filing)

UA = os.environ.get("SEC_USER_AGENT")
if not UA:
    sys.exit("SEC_USER_AGENT is not set. Run: set -a; source .env; set +a")

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "dev" / "manifest.csv"
RAW = ROOT / "data" / "dev" / "raw"
LOG = ROOT / "data" / "dev" / "download_log.csv"

S = requests.Session()
S.headers.update({"User-Agent": UA})


def get(url: str) -> requests.Response:
    for attempt in range(4):
        r = S.get(url, timeout=60)
        time.sleep(SLEEP)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)
            continue
        return r
    return r


def main_doc_url(cik: str, accession: str, form: str) -> str | None:
    nodash = accession.replace("-", "")
    idx_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{nodash}/{accession}-index.htm"
    r = get(idx_url)
    if r.status_code != 200:
        return None
    soup = BeautifulSoup(r.text, "lxml")
    table = soup.find("table", class_="tableFile")
    if table is None:
        return None
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) < 4:
            continue
        if cells[3].get_text(strip=True) == form:
            a = cells[2].find("a")
            if a and a.get("href"):
                href = re.sub(r"^/ix\?doc=", "", a["href"])   # strip inline-XBRL viewer prefix
                return "https://www.sec.gov" + href
    return None


def main():
    m = pd.read_csv(MANIFEST, dtype=str)
    log = []
    for i, row in m.iterrows():
        out = RAW / row["form"] / row["year"] / f"{row['accession']}.html"
        if out.exists() and out.stat().st_size > 0:
            log.append((row["accession"], "cached", out.stat().st_size, ""))
            continue
        url = main_doc_url(row["cik"], row["accession"], row["form"])
        if url is None:
            log.append((row["accession"], "no_main_doc", 0, ""))
            continue
        r = get(url)
        if r.status_code != 200:
            log.append((row["accession"], f"http_{r.status_code}", 0, url))
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(r.content)
        log.append((row["accession"], "ok", len(r.content), url))
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(m)} done")

    df = pd.DataFrame(log, columns=["accession", "status", "bytes", "url"])
    df.to_csv(LOG, index=False)
    merged = m.merge(df, on="accession", how="left")
    print("\nStatus counts:")
    print(df["status"].value_counts())
    ok = merged[merged["bytes"] > 0]
    print("\nTotal MB:", round(ok["bytes"].sum() / 1e6, 1))
    print("\nMean KB per filing by form:")
    print((ok.groupby("form")["bytes"].mean() / 1e3).round(1))


if __name__ == "__main__":
    main()