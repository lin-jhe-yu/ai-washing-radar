"""Build the download manifest: one row per distinct accession, one URL, one phase.
Usage (from repo root): python src/ingest/build_download_manifest.py
Reads data/bulk/filings.parquet, writes data/bulk/download_manifest.parquet
"""
import pandas as pd

KB = {"10-K": 2925.0, "8-K": 41.0}        # mean main-document size measured on 5,000 filings from 2022-2026
f = pd.read_parquet("data/bulk/filings.parquet")
f = f[f.form.isin(["10-K", "8-K"]) & (f.year >= 2020)].copy()
f = f.sort_values(["accession", "cik"]).drop_duplicates("accession", keep="first")   # one registrant per accession
f["items"] = f["items"].fillna("")
f["is_item_202"] = f["items"].str.split(",").apply(lambda xs: "2.02" in [x.strip() for x in xs])


def phase(r):
    late = r.year >= 2022
    if r.form == "10-K":
        return 1 if late else 4
    if late:
        return 2 if r.is_item_202 else 3
    return 5


f["phase"] = f.apply(phase, axis=1)
f["cik_str"] = f.cik.astype(int).astype(str)
f["acc_nodash"] = f.accession.str.replace("-", "", regex=False)
f["url"] = ("https://www.sec.gov/Archives/edgar/data/" + f.cik_str + "/" + f.acc_nodash + "/" + f.primary_document)
f["ext"] = f.primary_document.str.rsplit(".", n=1).str[-1].str.lower()
f["gcs_path"] = "raw/" + f.form + "/" + f.year.astype(str) + "/" + f.accession + "." + f.ext
cols = ["accession", "cik", "form", "filing_date", "report_date", "year", "items", "primary_document",
        "url", "phase", "gcs_path", "size"]
f = f.sort_values(["phase", "filing_date", "accession"])[cols].reset_index(drop=True)
f.to_parquet("data/bulk/download_manifest.parquet", index=False)

print(f"manifest rows (distinct accessions): {len(f):,}")
print("primary_document extensions:", f.gcs_path.str.rsplit(".", n=1).str[-1].value_counts().head(6).to_dict())
g = f.groupby("phase").agg(files=("accession", "size"), tenk=("form", lambda s: (s == "10-K").sum()))
g["hours_at_5ps"] = (g.files / 5 / 3600).round(1)
g["est_GB"] = ((g.tenk * KB["10-K"] + (g.files - g.tenk) * KB["8-K"]) / 1e6).round(1)
print(g)
print(f"floor (phases 1-3): {g.loc[[1, 2, 3], 'files'].sum():,} files | all phases: {len(f):,} files")
print("sample URLs:"); print(f.groupby("phase").url.first().to_string())
