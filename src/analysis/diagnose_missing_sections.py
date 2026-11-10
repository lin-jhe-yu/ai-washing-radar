"""Diagnose why Items 1, 1A and 7 are missing for some 10-Ks in the dev sample.
Usage (from repo root): python src/analysis/diagnose_missing_sections.py
Reads data/dev/raw/10-K/*/*.html; writes data/dev/missing_diagnosis.csv
"""
import glob
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

MIN = 1000
REF_RE = re.compile(r"incorporated\s+(herein\s+)?(by\s+reference|into)|set\s+forth\s+(in|under)|appears?\s+(in|under)|"
                    r"included\s+in\s+(the\s+)?(company.s\s+)?annual\s+report|exhibit\s+13|see\s+(the\s+)?(information|section|caption)", re.I)
NA_RE = re.compile(r"not\s+applicable|not\s+required|smaller\s+reporting\s+compan|omitted", re.I)
XREF_RE = re.compile(r"cross[\s-]*reference\s+index|form\s+10-k\s+cross[\s-]*reference|index\s+to\s+form\s+10-k", re.I)
ITEMS = {"1": "Item 1", "1a": "Item 1A", "7": "Item 7"}

rows = []
files = sorted(glob.glob("data/dev/raw/10-K/*/*.html"))
n_by_year = pd.Series([int(Path(f).parent.name) for f in files]).value_counts()
for n, f in enumerate(files, 1):
    year = int(Path(f).parent.name)
    acc = Path(f).stem
    text = P.html_to_text(open(f, "rb").read())
    lines = text.split("\n")
    secs = P.extract_sections(text)
    heads = {k: [ln for ln in lines if (m := P.HEAD.match(ln)) and m.group(1).lower() == k] for k in ITEMS}
    for key, name in ITEMS.items():
        body = secs[key]
        if len(body) >= MIN:
            continue
        ctx = " ".join(heads[key][:5]) + " " + body[:500]
        if REF_RE.search(ctx):
            cat = "incorporated_by_reference"
        elif NA_RE.search(ctx):
            cat = "not_applicable_or_omitted"
        elif not heads[key]:
            if XREF_RE.search(text):
                cat = "cross_reference_index"
            elif re.search(rf"item\s*{key}\b", text, re.I):
                cat = "heading_format_not_matched"
            else:
                cat = "item_absent"
        else:
            cat = "short_or_cut_off"
        rows.append(dict(accession=acc, year=year, item=name, category=cat, body_len=len(body),
                         n_heading_lines=len(heads[key]), snippet=re.sub(r"\s+", " ", ctx)[:220]))
    if n % 100 == 0:
        print(f"  {n}/{len(files)} parsed", flush=True)

d = pd.DataFrame(rows)
d.to_csv("data/dev/missing_diagnosis.csv", index=False)
tot = len(files)
print(f"\n10-Ks parsed: {tot} | failed sections (body < {MIN} chars): {len(d)} of {tot * 3} ({len(d) / (tot * 3):.1%})")
print("\nfailures by item and category (counts):")
print(pd.crosstab(d.category, d.item, margins=True))
print("\nshare of all failures by category:")
print((d.category.value_counts(normalize=True) * 100).round(1).to_string())
print("\nfailure rate by year (share of the 3 sections missing):")
rate = (d.groupby("year").size() / (n_by_year * 3) * 100).reindex(sorted(n_by_year.index)).fillna(0).round(1)
print(rate.to_string())
allfail = d.groupby("accession").size()
print(f"\n10-Ks where all three sections are missing: {(allfail == 3).sum()}")
print("\nexamples (check the classification by eye):")
for cat, g in d.groupby("category"):
    for r in g.head(2).itertuples():
        print(f"- [{cat}] {r.accession} {r.item} body_len={r.body_len} heads={r.n_heading_lines}: {r.snippet}")
