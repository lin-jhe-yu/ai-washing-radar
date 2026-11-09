"""Validate data/bulk/filings.parquet against the index counts and the download benchmark.
Usage (from repo root): python src/ingest/check_filings_table.py
"""
import pandas as pd

IDX_DISTINCT = {  # distinct accessions per form-year from the SEC full-index (measured)
    ("10-K", 2020): 6508, ("10-K", 2021): 6933, ("10-K", 2022): 7538, ("10-K", 2023): 7118,
    ("10-K", 2024): 6631, ("10-K", 2025): 6431, ("10-K", 2026): 6164,
    ("8-K", 2020): 70503, ("8-K", 2021): 72872, ("8-K", 2022): 68222, ("8-K", 2023): 70584,
    ("8-K", 2024): 67098, ("8-K", 2025): 66110, ("8-K", 2026): 53463}

f = pd.read_parquet("data/bulk/filings.parquet")
d = f.drop_duplicates("accession").copy()          # one row per filing
print(f"rows {len(f):,} | distinct accessions {len(d):,}")

print("\n[1] distinct accessions: bulk table vs index")
cnt = d[d.form.isin(["10-K", "8-K"])].groupby(["form", "year"]).size()
for k, v in IDX_DISTINCT.items():
    b = int(cnt.get(k, 0))
    print(f"  {k[0]:5s} {k[1]}  bulk {b:6d}  index {v:6d}  diff {b - v:+d}")

print("\n[2] primaryDocument vs the main document found through the index page (benchmark sample)")
log = pd.read_csv("data/bench/download_log.csv", dtype=str)
log["doc"] = log.url.str.rsplit("/", n=1).str[-1]
m = log.drop_duplicates("accession").merge(d[["accession", "primary_document"]], on="accession", how="left")
m["match"] = m.doc == m.primary_document
print(f"  compared {len(m):,} | in bulk table {m.primary_document.notna().sum():,} | filename equal {int(m.match.sum()):,} ({m.match.mean():.1%})")
print("  by form:", m.groupby("form").match.mean().round(4).to_dict())
bad = m[~m.match].head(5)
if len(bad):
    print("  examples of mismatch:")
    print(bad[["accession", "form", "doc", "primary_document"]].to_string(index=False))
print(f"  missing primary_document in the whole table: {d.primary_document.isna().mean():.2%}")

print("\n[3] 8-K items")
k8 = d[d.form == "8-K"].copy()
k8["items"] = k8["items"].fillna("")
print(f"  8-K filings {len(k8):,} | items empty {(k8['items'] == '').mean():.1%}")
ex = k8["items"].str.split(",").explode().str.strip()
print("  top items:", ex[ex != ""].value_counts().head(12).to_dict())
for it in ("2.02", "4.02", "5.02", "1.01"):
    sel = k8[k8["items"].str.split(",").apply(lambda xs: it in [x.strip() for x in xs])]
    print(f"  Item {it}: {len(sel):,} total | by year {sel.groupby('year').size().to_dict()}")
nt = d[d.form == "NT 10-K"].groupby("year").size().to_dict()
ka = d[d.form == "10-K/A"].groupby("year").size().to_dict()
print("  NT 10-K by year:", nt)
print("  10-K/A by year:", ka)

print("\n[4] 10-K: reportDate and the filing-year versus fiscal-year gap")
k = d[d.form == "10-K"].copy()
print(f"  reportDate present {k.report_date.notna().mean():.1%}")
k["rep_year"] = pd.to_numeric(k.report_date.str[:4], errors="coerce")
print("  filing year minus report year:", (k.year - k.rep_year).value_counts(dropna=False).sort_index().to_dict())
print("  inline XBRL share by year:", k.groupby("year").is_inline_xbrl.apply(lambda s: round(pd.to_numeric(s, errors='coerce').mean(), 2)).to_dict())
print("  distinct 10-K registrants by year:", f[f.form == "10-K"].groupby("year").cik.nunique().to_dict())

print("\n[5] size field (bytes per filing)")
for form, ref in (("10-K", 2925e3), ("8-K", 41e3)):
    s = pd.to_numeric(d[d.form == form]["size"], errors="coerce")
    print(f"  {form}: mean {s.mean() / 1e3:,.0f} KB | median {s.median() / 1e3:,.0f} KB | ratio to measured main-document mean {s.mean() / ref:.2f}")
fl = d[(d.year >= 2022) & d.form.isin(["10-K", "8-K"])]
print(f"  floor 2022-2026, sum of size: {pd.to_numeric(fl['size'], errors='coerce').sum() / 1e9:,.0f} GB over {len(fl):,} filings")
