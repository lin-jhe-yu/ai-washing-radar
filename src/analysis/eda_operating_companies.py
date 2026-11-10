"""Recompute coverage and AI share for operating companies (excluding asset-backed issuers).
Usage (from repo root): python src/analysis/eda_operating_companies.py
Needs: data/bulk/filings.parquet, data/bulk/entities.parquet, docs/dev_corpus/manifest.csv,
       data/dev/section_stats.csv, data/dev/missing_diagnosis_2.csv
"""
import numpy as np
import pandas as pd


def wilson(k, n, z=1.96):
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - h, c + h


ent = pd.read_parquet("data/bulk/entities.parquet")[["cik", "sic", "sic_description"]].drop_duplicates("cik")
ent["is_abs"] = ent.sic_description.fillna("").str.contains("Asset-Backed", case=False)
ent["is_blank"] = ent.sic_description.fillna("").str.contains("Blank Check", case=False)

print("[1] full population: 10-K filings by registrant type (one row per accession, lowest CIK)")
f = pd.read_parquet("data/bulk/filings.parquet")
k = f[f.form == "10-K"].sort_values(["accession", "cik"]).drop_duplicates("accession").merge(ent, on="cik", how="left")
k["is_abs"] = k.is_abs.fillna(False).astype(bool)
k["is_blank"] = k.is_blank.fillna(False).astype(bool)
tab = k.groupby("year").agg(filings=("accession", "size"), asset_backed=("is_abs", "sum"), blank_check=("is_blank", "sum"))
tab["abs_pct"] = (tab.asset_backed / tab.filings * 100).round(1)
tab["blank_pct"] = (tab.blank_check / tab.filings * 100).round(1)
print(tab.to_string())
print(f"  total: {len(k):,} 10-Ks | asset-backed {int(k.is_abs.sum()):,} ({k.is_abs.mean():.1%}) | blank check {int(k.is_blank.sum()):,} ({k.is_blank.mean():.1%})")
print("  top SIC descriptions:", k.sic_description.fillna("unknown").value_counts().head(8).to_dict())

print("\n[2] dev sample: with and without asset-backed issuers")
man = pd.read_csv("docs/dev_corpus/manifest.csv", dtype=str)
man = man[man.form == "10-K"].drop_duplicates("accession")[["accession", "cik", "company"]]
man["cik"] = man.cik.astype(int)
st = pd.read_csv("data/dev/section_stats.csv").merge(man, on="accession", how="left").merge(ent, on="cik", how="left")
st["is_abs"] = st.is_abs.fillna(False).astype(bool)
non = st[~st.is_abs].copy()
print(f"  10-Ks {len(st)} | asset-backed {int(st.is_abs.sum())} | operating or other {len(non)}")
for label, df in (("all", st), ("excluding asset-backed", non)):
    s = {n: (df[c] >= 1000).mean() for n, c in (("Item 1", "len_1"), ("Item 1A", "len_1a"), ("Item 7", "len_7"))}
    print(f"  extraction success ({label}): " + ", ".join(f"{n} {v:.0%}" for n, v in s.items()))
non["any_ai"] = (non.ai_1 + non.ai_1a + non.ai_7) > 0
st["any_ai"] = (st.ai_1 + st.ai_1a + st.ai_7) > 0
rows = []
for y, g in non.groupby("year"):
    n, kk = len(g), int(g.any_ai.sum())
    lo, hi = wilson(kk, n)
    rows.append((y, n, kk, f"{kk / n:.0%}", f"{lo:.0%} to {hi:.0%}", f"{st[st.year == y].any_ai.mean():.0%}"))
print("  AI share by year, excluding asset-backed: year, n, with AI, share, 95% interval, share with them included")
print(pd.DataFrame(rows, columns=["year", "n", "with_ai", "share", "interval_95", "share_incl_abs"]).to_string(index=False))

print("\n[3] what remains missing among operating companies")
d2 = pd.read_csv("data/dev/missing_diagnosis_2.csv").merge(st[["accession", "is_abs", "company", "sic_description"]], on="accession", how="left")
d2 = d2[~d2.is_abs.fillna(False)]
print(pd.crosstab(d2["sub"], d2.item, margins=True).to_string())
nf = d2.groupby("accession").size()
allm = nf[nf == 3].index
print(f"\n  operating-company 10-Ks with all three sections missing: {len(allm)} of {len(non)}")
x = d2[d2.accession.isin(allm)].drop_duplicates("accession")[["accession", "company", "sic_description"]]
print(x.head(15).to_string(index=False))
