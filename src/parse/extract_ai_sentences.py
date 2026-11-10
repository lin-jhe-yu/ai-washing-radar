"""Extract AI sentences from the dev-corpus 10-Ks with the shared parser (parse_lib).
Usage (from repo root): python src/parse/extract_ai_sentences.py
Outputs under data/dev/ (git-ignored): ai_sentences.csv, section_stats.csv.
The previous versions are kept once as *_v1.csv for before/after comparisons.
"""
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_lib as P

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "data" / "dev"
for name in ("ai_sentences.csv", "section_stats.csv"):
    src, dst = DEV / name, DEV / name.replace(".csv", "_v1.csv")
    if src.exists() and not dst.exists():
        shutil.copy(src, dst)
        print(f"kept the previous {name} as {dst.name}")

t0 = time.time()
m = pd.read_csv(DEV / "manifest.csv", dtype=str)
m = m[m.form == "10-K"].reset_index(drop=True)
sent_rows, stat_rows = [], []
for i, r in m.iterrows():
    path = DEV / "raw" / "10-K" / r["year"] / f"{r['accession']}.html"
    if not path.exists():
        continue
    text = P.html_to_text(path.read_bytes())
    secs = P.extract_sections(text)
    stat = {"accession": r["accession"], "year": int(r["year"]), "total_chars": len(text)}
    for key, name in P.SECTION_NAME.items():
        ss = P.ai_sentences(secs[key])
        stat[f"len_{key}"] = len(secs[key])
        stat[f"ai_{key}"] = len(ss)
        for s in ss:
            sent_rows.append({"accession": r["accession"], "cik": r["cik"], "company": r["company"],
                              "year": int(r["year"]), "section": name, "sentence": s})
    stat_rows.append(stat)
    if (i + 1) % 100 == 0:
        print(f"  {i + 1}/{len(m)} done ({time.time() - t0:.0f}s)", flush=True)

sents, stats = pd.DataFrame(sent_rows), pd.DataFrame(stat_rows)
sents.to_csv(DEV / "ai_sentences.csv", index=False)
stats.to_csv(DEV / "section_stats.csv", index=False)
print(f"\n10-Ks: {len(stats)} | AI sentences: {len(sents):,} | total characters {int(stats.total_chars.sum()):,}")
print("sentences by section:", sents.section.value_counts().to_dict())
print(f"runtime {time.time() - t0:.0f}s -> {DEV}")
