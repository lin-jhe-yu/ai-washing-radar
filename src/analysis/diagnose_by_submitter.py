"""Are the missing sections concentrated in a few filing agents (accession prefix)?
Usage (from repo root): python src/analysis/diagnose_by_submitter.py
Needs: data/dev/missing_diagnosis_2.csv, docs/dev_corpus/manifest.csv, data/bulk/entities.parquet
"""
import pandas as pd

d2 = pd.read_csv("data/dev/missing_diagnosis_2.csv")
man = pd.read_csv("docs/dev_corpus/manifest.csv", dtype=str)
man = man[man.form == "10-K"].drop_duplicates("accession")[["accession", "cik", "company"]]
man["cik"] = man.cik.astype(int)
ent = pd.read_parquet("data/bulk/entities.parquet")[["cik", "sic_description"]].drop_duplicates("cik")
allf = man.merge(ent, on="cik", how="left")
allf = allf[~allf.sic_description.fillna("").str.contains("Asset-Backed", case=False)].copy()
allf["prefix"] = allf.accession.str[:10]
bad = d2[d2.accession.isin(allf.accession)]
allf = allf.merge(bad.groupby("accession").size().rename("n_failed"), on="accession", how="left").fillna({"n_failed": 0})
g = allf.groupby("prefix").agg(filings=("accession", "size"), with_failure=("n_failed", lambda s: int((s > 0).sum())),
                               failed_sections=("n_failed", "sum"))
g["pct_filings_with_failure"] = (g.with_failure / g.filings * 100).round(0)
g = g.sort_values("failed_sections", ascending=False)
tot = g.failed_sections.sum()
print(f"operating-company 10-Ks: {len(allf)} | with at least one failed section: {int((allf.n_failed > 0).sum())} | failed sections: {int(tot)}")
print("\nfiling agents (accession prefix) ranked by failed sections:")
print(g.head(10).to_string())
print(f"\nshare of all failed sections from the top 3 prefixes: {g.failed_sections.head(3).sum() / tot:.0%}")
top = g.index[0]
ex = bad[(bad.accession.str[:10] == top) & (bad["sub"] == "heading_format_not_matched")]
print(f"\nwhere 'Item' text appears in filings with prefix {top} (heading_format_not_matched):")
for r in ex.head(6).itertuples():
    print(f"- {r.accession} {r.item}: {r.context}")
other = bad[(bad.accession.str[:10] == top) & (bad["sub"] != "heading_format_not_matched")]
print(f"\nother failures with the same prefix: {other['sub'].value_counts().to_dict()}")
