"""Show the raw HTML around the 'Risk Factors' heading for a few filings whose sections were not found.
Usage (from repo root): python src/analysis/show_raw_headings.py
"""
import re
import sys

import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

d2 = pd.read_csv("data/dev/missing_diagnosis_2.csv")
picks = []
for prefix, n in (("0001493152", 2), ("0001213900", 2)):
    sel = d2[(d2.accession.str[:10] == prefix) & (d2["sub"] == "heading_format_not_matched")].drop_duplicates("accession")
    if len(sel) == 0:
        sel = d2[d2.accession.str[:10] == prefix].drop_duplicates("accession")
    picks += [(r.accession, r.year) for r in sel.head(n).itertuples()]

for acc, year in picks:
    raw = open(f"data/dev/raw/10-K/{year}/{acc}.html", "rb").read()
    print("=" * 100)
    print(f"{acc} ({year}) | raw bytes {len(raw):,} | <p> opens {len(re.findall(rb'(?i)<p[ >]', raw))} | </p> closes {len(re.findall(rb'(?i)</p>', raw))} "
          f"| <div opens {len(re.findall(rb'(?i)<div[ >]', raw))} | <br {len(re.findall(rb'(?i)<br', raw))} | <tr {len(re.findall(rb'(?i)<tr[ >]', raw))}")
    hits = [m.start() for m in re.finditer(rb"(?i)risk\s*factors", raw)]
    print(f"'risk factors' occurrences in raw HTML: {len(hits)}")
    for pos in hits[:4]:
        seg = raw[max(0, pos - 220):pos + 90].decode("latin-1")
        print("  RAW :", re.sub(r"\s+", " ", seg))
    text = P.html_to_text(raw)
    lines = text.split("\n")
    idx = [i for i, ln in enumerate(lines) if re.search(r"risk\s*factors", ln, re.I)]
    print(f"text lines containing 'risk factors': {len(idx)} of {len(lines)} lines; longest line {max(len(x) for x in lines):,} chars")
    for i in idx[:5]:
        print(f"  TEXT line {i} (len {len(lines[i])}): {lines[i][:150]}")
