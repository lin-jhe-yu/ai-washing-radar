"""List the labeled sentences that were cut by the old parser, next to their full versions.
Usage (from repo root): python src/analysis/review_fragments.py
Writes docs/labels/fragment_review.csv
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

L = pd.read_csv("docs/labels/labels_lawrence.csv", dtype=str).fillna("")
cache, rows = {}, []
for r in L.itertuples():
    if r.accession not in cache:
        raw = open(f"data/dev/raw/10-K/{r.year}/{r.accession}.html", "rb").read()
        secs = P.extract_sections(P.html_to_text(raw))
        cache[r.accession] = [s for k in ("1", "1a", "7") for s in P.ai_sentences(secs[k])]
    cand = cache[r.accession]
    if r.sentence in cand:
        continue
    full = next((c for c in cand if r.sentence in c), None)
    if full is None:
        continue
    i = full.index(r.sentence)
    rows.append(dict(id=r.id, label=r.label, notes=r.notes, section=r.section, accession=r.accession,
                     old_sentence=r.sentence, new_sentence=full, added_before=full[:i], added_after=full[i + len(r.sentence):]))
out = pd.DataFrame(rows)
out.to_csv("docs/labels/fragment_review.csv", index=False)
print(f"{len(out)} labeled sentences were cut by the old parser -> docs/labels/fragment_review.csv\n")
for r in out.itertuples():
    print(f"[{r.id}] label={r.label} ({r.section})")
    if r.added_before:
        print(f"   ADDED BEFORE: {r.added_before[:220]}")
    print(f"   OLD ENDS    : ...{r.old_sentence[-90:]}")
    if r.added_after:
        print(f"   ADDED AFTER : {r.added_after[:260]}")
