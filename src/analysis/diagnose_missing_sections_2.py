"""Second pass: split the ambiguous missing-section categories and look at who the all-missing filings are.
Usage (from repo root): python src/analysis/diagnose_missing_sections_2.py
Needs: data/dev/missing_diagnosis.csv, data/dev/raw/10-K/*/*.html, docs/dev_corpus/manifest.csv, data/bulk/entities.parquet
"""
import re
import sys

import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

EXHIBIT = re.compile(r"exhibit\s+13|annual\s+report\s+to\s+(share|stock)holders", re.I)
POINTER = re.compile(r"refer\s+to|see\s+|included\s+(in|under)|appears?\s+(in|under)|set\s+forth|discussed\s+(in|under)|"
                     r"contained\s+in|presented\s+(in|under)|located\s+(in|under)|incorporated", re.I)
KEYS = {"Item 1": "1", "Item 1A": "1a", "Item 7": "7"}

d = pd.read_csv("data/dev/missing_diagnosis.csv")
cache = {}


def load(acc, year):
    if acc not in cache:
        text = P.html_to_text(open(f"data/dev/raw/10-K/{year}/{acc}.html", "rb").read())
        cache[acc] = (text, text.split("\n"))
    return cache[acc]


sub, ctxs = [], []
for r in d.itertuples():
    if r.category not in ("short_or_cut_off", "incorporated_by_reference", "heading_format_not_matched"):
        sub.append(r.category)
        ctxs.append("")
        continue
    text, lines = load(r.accession, r.year)
    key = KEYS[r.item]
    heads = [ln for ln in lines if (m := P.HEAD.match(ln)) and m.group(1).lower() == key]
    if r.category == "heading_format_not_matched":
        m = re.search(rf".{{0,70}}item\s*{key}\b.{{0,90}}", text, re.I | re.S)
        sub.append("heading_format_not_matched")
        ctxs.append(re.sub(r"\s+", " ", m.group(0)) if m else "")
        continue
    ctx = re.sub(r"\s+", " ", " ".join(heads[:3]) + " | " + P.extract_sections(text)[key][:400])
    if r.body_len <= 40 and heads and re.search(r"\d+\s*$", heads[0]):
        sub.append("toc_only")
    elif EXHIBIT.search(ctx):
        sub.append("exhibit_pointer")
    elif POINTER.search(ctx):
        sub.append("same_document_pointer")
    else:
        sub.append("other_short")
    ctxs.append(ctx)
d["sub"] = sub
d["context"] = ctxs
d.to_csv("data/dev/missing_diagnosis_2.csv", index=False)

print("[A] refined categories by item")
print(pd.crosstab(d["sub"], d.item, margins=True))
print("\nexamples per refined category (look at them):")
for cat, g in d.groupby("sub"):
    if cat in ("not_applicable_or_omitted", "item_absent"):
        continue
    for r in g.head(3).itertuples():
        print(f"- [{cat}] {r.accession} {r.item} body_len={r.body_len}: {r.context[:230]}")

# C. who are the filings with all three sections missing?
man = pd.read_csv("docs/dev_corpus/manifest.csv", dtype=str)
man = man[man.form == "10-K"][["accession", "cik", "company"]].drop_duplicates("accession")
man["cik"] = man.cik.astype(int)
ent = pd.read_parquet("data/bulk/entities.parquet")[["cik", "sic", "sic_description"]].drop_duplicates("cik")
n_by_acc = d.groupby("accession").size()
allm = set(n_by_acc[n_by_acc == 3].index)
files = pd.DataFrame({"accession": sorted({a for a in d.accession} | set(man.accession))}).merge(man, on="accession", how="left").merge(ent, on="cik", how="left")
files["sic_description"] = files.sic_description.fillna("unknown")
files["all_missing"] = files.accession.isin(allm)
g = files.groupby("sic_description").agg(filings=("accession", "size"), all_missing=("all_missing", "sum"))
g["share_all_missing"] = (g.all_missing / g.filings * 100).round(0)
print(f"\n[C] filings with all three sections missing: {len(allm)} of {files.accession.nunique()}")
print("top industries among them (SIC description): filings in sample, all-missing, % all-missing")
print(g.sort_values("all_missing", ascending=False).head(12).to_string())
na = d[d.category == "not_applicable_or_omitted"].merge(files[["accession", "sic_description"]], on="accession", how="left")
print("\ntop industries among 'not applicable / omitted' sections:")
print(na.sic_description.value_counts().head(6).to_string())
