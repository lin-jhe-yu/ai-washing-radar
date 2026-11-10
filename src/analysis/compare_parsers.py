"""Compare the old and the patched html_to_text on the dev sample.
Usage (from repo root): python src/analysis/compare_parsers.py
"""
import glob
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

ITEMS = {"1": "Item 1", "1a": "Item 1A", "7": "Item 7"}
END_OK = '[.!?:;"\u201d)]\\s*$'


def old_html_to_text(raw):
    """html_to_text as it was before the fix: source newlines are kept."""
    import lxml.html
    raw = P.IX_HEADER.sub(b"", raw)
    raw = P.BLOCK_END.sub(lambda m: m.group(0) + b"\n", raw)
    doc = lxml.html.fromstring(raw)
    for el in list(doc.iter()):
        if isinstance(el.tag, str) and el.tag.lower() in P.DROP_TAGS:
            el.drop_tree()
    text = doc.text_content().replace("\xa0", " ").replace("\u200b", "")
    lines = (re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln)


def wilson(k, n, z=1.96):
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - h, c + h


files = sorted(glob.glob("data/dev/raw/10-K/*/*.html"))
rec, sents = [], {"old": {}, "new": {}}
for n, f in enumerate(files, 1):
    acc, year = Path(f).stem, int(Path(f).parent.name)
    raw = open(f, "rb").read()
    for tag, fn in (("old", old_html_to_text), ("new", P.html_to_text)):
        secs = P.extract_sections(fn(raw))
        row = dict(accession=acc, year=year, version=tag)
        allsent = []
        for key in ITEMS:
            ss = P.ai_sentences(secs[key])
            row[f"len_{key}"] = len(secs[key])
            row[f"ai_{key}"] = len(ss)
            allsent += ss
        sents[tag][acc] = allsent
        rec.append(row)
    if n % 100 == 0:
        print(f"  {n}/{len(files)} parsed", flush=True)
r = pd.DataFrame(rec)

man = pd.read_csv("docs/dev_corpus/manifest.csv", dtype=str)
man = man[man.form == "10-K"].drop_duplicates("accession")[["accession", "cik"]]
man["cik"] = man.cik.astype(int)
ent = pd.read_parquet("data/bulk/entities.parquet")[["cik", "sic_description"]].drop_duplicates("cik")
r = r.merge(man, on="accession", how="left").merge(ent, on="cik", how="left")
r["is_abs"] = r.sic_description.fillna("").str.contains("Asset-Backed", case=False)

print("\n[1] extraction success (section >= 1,000 chars)")
for label, df in (("all 399", r), ("excluding asset-backed", r[~r.is_abs])):
    for v in ("old", "new"):
        d = df[df.version == v]
        print(f"  {label:24s} {v}: " + ", ".join(f"{ITEMS[k]} {(d[f'len_{k}'] >= 1000).mean():.1%}" for k in ITEMS)
              + f" | all three missing: {int(((d.len_1 < 1000) & (d.len_1a < 1000) & (d.len_7 < 1000)).sum())}")

print("\n[2] AI sentences")
for v in ("old", "new"):
    ss = [s for a in sents[v].values() for s in a]
    s = pd.Series(ss)
    print(f"  {v}: {len(s):,} sentences | no terminal punctuation {(~s.str.contains(END_OK, regex=True)).mean():.1%} | "
          f"starts lowercase {s.str.match(r'^[a-z]').mean():.1%} | median length {int(s.str.len().median())}")

print("\n[3] share of operating-company 10-Ks with an AI sentence in Items 1, 1A or 7 (95% interval)")
rows = []
for y in sorted(r.year.unique()):
    out = [y]
    for v in ("old", "new"):
        d = r[(r.version == v) & (r.year == y) & (~r.is_abs)]
        k = int(((d.ai_1 + d.ai_1a + d.ai_7) > 0).sum())
        lo, hi = wilson(k, len(d))
        out += [f"{k / len(d):.0%} ({lo:.0%}-{hi:.0%})"]
    rows.append(out + [len(d)])
print(pd.DataFrame(rows, columns=["year", "old", "new", "n"]).to_string(index=False))

print("\n[4] the 256 labeled sentences against the new parse")
L = pd.read_csv("docs/labels/labels_lawrence.csv", dtype=str)
res = {"exact": 0, "contained_in_longer_new_sentence": 0, "new_sentence_is_shorter": 0, "not_found": 0}
ex = []
for row in L.itertuples():
    cand = sents["new"].get(row.accession, [])
    if row.sentence in cand:
        res["exact"] += 1
    elif any(row.sentence in c for c in cand):
        res["contained_in_longer_new_sentence"] += 1
        if len(ex) < 4:
            ex.append((row.sentence, next(c for c in cand if row.sentence in c)))
    elif any(c in row.sentence for c in cand):
        res["new_sentence_is_shorter"] += 1
    else:
        res["not_found"] += 1
print("  ", res)
for a, b in ex:
    print(f"   labeled : {a[:140]}\n   new full: {b[:240]}")
