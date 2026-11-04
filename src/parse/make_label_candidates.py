"""Rebuild label_candidates.csv from ai_sentences.csv with a per-filing cap.

Usage (from repo root):
    python src/parse/make_label_candidates.py
"""
from pathlib import Path

import pandas as pd

SEED = 42
CAP_PER_FILING = 2   # per filing AND per section
N = 300
PER_SECTION = 100

DEV = Path(__file__).resolve().parents[2] / "data" / "dev"

s = pd.read_csv(DEV / "ai_sentences.csv").drop_duplicates("sentence")
n0 = len(s)
s = s[~s.sentence.str.match(r"^[a-z]")]   # drop fragments that start lowercase
print(f"Dropped {n0 - len(s)} lowercase-start fragments")
s = s.sample(frac=1, random_state=SEED)                    # shuffle
pool = s.groupby(["accession", "section"]).head(CAP_PER_FILING)  # cap per filing x section
print(f"Pool after cap: {len(pool)} sentences from {pool.accession.nunique()} filings")

picked = []
for name in ("Business", "Risk Factors", "MD&A"):
    d = pool[pool.section == name]
    picked.append(d.head(PER_SECTION))
cand = pd.concat(picked)
if len(cand) < N:                                          # fill shortfall from leftovers
    rest = pool.drop(cand.index)
    cand = pd.concat([cand, rest.head(N - len(cand))])
cand = cand.head(N).sample(frac=1, random_state=SEED).reset_index(drop=True)
cand.insert(0, "id", range(1, len(cand) + 1))
cand["label"] = ""
cand["notes"] = ""
cand.to_csv(DEV / "label_candidates.csv", index=False)

print(f"\nCandidates: {len(cand)} sentences, {cand.accession.nunique()} filings")
print("\nBy section:\n", cand.section.value_counts())
print("\nBy year:\n", cand.year.value_counts().sort_index())
print("\nMax sentences from one filing:", cand.groupby("accession").size().max())