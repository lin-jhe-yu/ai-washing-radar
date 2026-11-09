"""Build a filings table from the SEC bulk submissions.zip (streamed; the zip is never unpacked).

Usage (from repo root):
    python src/ingest/build_filings_table.py
    python src/ingest/build_filings_table.py --zip path/to/submissions.zip --out data/bulk

Outputs under data/bulk/ (git-ignored): filings.parquet, entities.parquet
Kept forms: 10-K, 8-K, NT 10-K, 10-K/A with filing dates 2020-01-01 to 2026-12-31.
"""
import argparse
import json
import re
import time
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FORMS = {"10-K", "8-K", "NT 10-K", "10-K/A"}
START, END = "2020-01-01", "2026-12-31"
ARR = ["accessionNumber", "filingDate", "reportDate", "form", "items", "size", "isInlineXBRL", "primaryDocument"]
NAME_RE = re.compile(r"^CIK(\d{10})(-submissions-\d+)?\.json$")


def emit(cik, arrs, source, rows):
    acc = arrs.get("accessionNumber") or []
    n = len(acc)
    cols = {c: (arrs.get(c) or [None] * n) for c in ARR}
    for i in range(n):
        form, fd = cols["form"][i], cols["filingDate"][i]
        if form in FORMS and fd and START <= fd <= END:
            rows.append((cik, acc[i], fd, cols["reportDate"][i], form, cols["items"][i],
                         cols["size"][i], cols["isInlineXBRL"][i], cols["primaryDocument"][i], source))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", default=str(ROOT / "data" / "bulk" / "submissions.zip"))
    ap.add_argument("--out", default=str(ROOT / "data" / "bulk"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rows, ents, kinds = [], {}, {"main": 0, "shard": 0, "other": 0, "bad_json": 0}
    with zipfile.ZipFile(a.zip) as z:
        names = z.namelist()
        print(f"zip members: {len(names):,}", flush=True)
        for i, nm in enumerate(names, 1):
            m = NAME_RE.match(nm.rsplit("/", 1)[-1])
            if not m:
                kinds["other"] += 1
                continue
            cik = int(m.group(1))
            try:
                d = json.loads(z.read(nm))
            except Exception:
                kinds["bad_json"] += 1
                continue
            if m.group(2):                                   # shard: arrays at the top level
                kinds["shard"] += 1
                emit(cik, d, "shard", rows)
            else:                                            # main file: filings.recent
                kinds["main"] += 1
                emit(cik, (d.get("filings") or {}).get("recent") or {}, "recent", rows)
                ents[cik] = dict(cik=cik, name=d.get("name"), sic=d.get("sic"), sic_description=d.get("sicDescription"),
                                 tickers=",".join(d.get("tickers") or []), exchanges=",".join(x for x in (d.get("exchanges") or []) if x),
                                 fiscal_year_end=d.get("fiscalYearEnd"), state_inc=d.get("stateOfIncorporation"),
                                 entity_type=d.get("entityType"))
            if i % 100000 == 0:
                print(f"  {i:,}/{len(names):,} members | {len(rows):,} kept rows | {time.time() - t0:.0f}s", flush=True)
    df = pd.DataFrame(rows, columns=["cik", "accession", "filing_date", "report_date", "form", "items", "size",
                                     "is_inline_xbrl", "primary_document", "source"])
    df["year"] = df["filing_date"].str[:4].astype(int)
    keep = set(df.cik)
    ent = pd.DataFrame([v for k, v in ents.items() if k in keep])
    df.to_parquet(out / "filings.parquet", index=False)
    ent.to_parquet(out / "entities.parquet", index=False)
    print(f"\nmember kinds: {kinds}")
    print(f"kept rows: {len(df):,} | distinct accessions: {df.accession.nunique():,} | entities with kept filings: {len(ent):,}")
    print("rows by source:", df.source.value_counts().to_dict())
    print("\nrows by form and year:")
    print(df.groupby(["form", "year"]).size().unstack(0).fillna(0).astype(int))
    print(f"\nelapsed {time.time() - t0:.0f}s -> {out}")


if __name__ == "__main__":
    main()
