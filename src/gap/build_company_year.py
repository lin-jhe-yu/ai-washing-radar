"""Company-year table and claim-gap score, as registered in docs/decisions.md "Pre-registration: claim-gap score and validation" (2026-11-25).

No outcome is read or written: Item 4.02, NT 10-K and 10-K/A rows are never loaded (filings.parquet is read with a filter on form == "10-K"), and no
event column exists in any output. No sentence text is read (only accession, section and final_label of the routed file).
Run from the repository root:
  python src/gap/build_company_year.py
Inputs: data/student/sentence_labels_routed.parquet, data/xbrl/companyfacts.zip (members read one at a time, never unzipped), data/bulk/filings.parquet
(10-K rows only), data/bulk/entities.parquet.
Rows: every operating-company 10-K filed 2022 to 2026 (SIC 6189 excluded), cik = the smallest cik of the accession, join (a) only: a fact counts if its accn
is the 10-K's accession, its end is the 10-K's report date, its unit is USD and (flow items) its duration is 350 to 380 days. R&D and revenue come from the first
tag, in the list order of src/analysis/xbrl_coverage.py, that has such a fact; if a tag has several such facts the latest filed is taken (the number of 10-Ks where
the facts of the chosen tag differ in value is reported). c = concrete, n = concrete + vague among the Business and MD&A AI sentences (final_label).
Main population = the AI group (the accession has an AI sentence) with n >= 1, an R&D value, a revenue value, revenue > 0 and R&D >= 0 (exclusion reasons are
applied in this order and counted per filing year). p0 per filing year = sum(c) / sum(n) over the main population of that year; specificity = (c + 2 * p0) / (n + 2);
rank_* = (average rank - 1) / (N - 1) within the filing year over the main population (ties share the mean rank); gap = rank_specificity - rank_rd_over_revenue.
Output: data/gap/company_year.parquet (git-ignored) and docs/results/gap_score.md (counts and quantiles only). Stops, writing nothing, if the main population
has fewer than 2,000 10-Ks, if a rank is outside [0, 1] or if an accession appears twice.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import zipfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analysis"))
import xbrl_coverage as X  # only the tag lists and the period rules are used

ROUTED = "data/student/sentence_labels_routed.parquet"
ZIP = "data/xbrl/companyfacts.zip"
FILINGS = "data/bulk/filings.parquet"
ENTITIES = "data/bulk/entities.parquet"
OUT_PARQUET = "data/gap/company_year.parquet"
OUT_MD = "docs/results/gap_score.md"
YEARS = (2022, 2023, 2024, 2025, 2026)
HARD = ("Business", "MD&A")
CV = ("concrete", "vague")
P0_WEIGHT = 2  # the constant of the registered specificity formula (A, fixed in the pre-registration)
MIN_MAIN = 2000
REASONS = ("no concrete or vague sentence in Business or MD&A", "no R&D value", "no revenue value", "revenue not positive", "R&D negative")
COLUMNS = ["accession", "cik", "filing_year", "fiscal_period_end", "has_ai", "c", "n", "rd", "revenue", "rd_over_revenue", "log_revenue", "main_population",
           "specificity", "rank_specificity", "rank_rd_over_revenue", "gap", "rd_tag", "revenue_tag"]


class StopRun(Exception):
    pass


def load_population(filings_path=FILINGS, entities_path=ENTITIES, years=YEARS):
    """Operating-company 10-Ks of the given filing years. Only form == '10-K' rows are loaded from the filings table."""
    f = pd.read_parquet(filings_path, columns=["cik", "accession", "filing_date", "report_date", "form"], filters=[("form", "==", "10-K")])
    assert set(f["form"]) <= {"10-K"}, "only 10-K rows may be read"
    f = f.sort_values("cik").drop_duplicates("accession")  # the smallest cik of the accession
    f["filing_year"] = f["filing_date"].str[:4].astype(int)
    f = f[f["filing_year"].isin(years)]
    ent = pd.read_parquet(entities_path, columns=["cik", "sic"]).drop_duplicates("cik").set_index("cik")["sic"]
    sic = f["cik"].map(ent).astype(str).str.strip()
    removed = int((sic == "6189").sum())
    f = f[sic != "6189"]
    return f[["accession", "cik", "filing_year", "report_date"]].rename(columns={"report_date": "fiscal_period_end"}).reset_index(drop=True), removed


def sentence_counts(routed_path=ROUTED):
    """Per accession: has an AI sentence, Business and MD&A AI sentences of any label (bm_any), concrete (c) and concrete + vague (n)."""
    r = pd.read_parquet(routed_path, columns=["accession", "section", "final_label"])
    out = pd.DataFrame({"has_ai": r.groupby("accession").size() > 0})
    bm = r[r["section"].isin(HARD)]
    out["bm_any"] = bm.groupby("accession").size()
    cv = bm[bm["final_label"].isin(CV)]
    out["n"] = cv.groupby("accession").size()
    out["c"] = cv[cv["final_label"] == "concrete"].groupby("accession").size()
    return out.fillna(0).astype({"bm_any": int, "n": int, "c": int})


def pick(gaap, group, accession, end):
    """Join (a): the first tag of the group (list order) with an acceptable fact of this accession and period. Returns (tag, value, ambiguous)."""
    for tag in X.TAGS[group]:
        facts = []
        for e in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if e.get("accn") != accession or e.get("end") != end:
                continue
            if "start" not in e or not (X.MIN_DAYS <= X.days(e["start"], e["end"]) <= X.MAX_DAYS):
                continue
            facts.append((e.get("filed") or "", e.get("val")))
        if facts:
            latest = max(facts, key=lambda t: t[0])  # the latest filed; the last one in file order on a tie
            last_filed = [v for fd, v in facts if fd == latest[0]]
            return tag, float(last_filed[-1]), len({v for _, v in facts}) > 1
    return None, np.nan, False


def read_values(z, pop, log=print, every=1000):
    """R&D and revenue (tag, value) per 10-K from companyfacts.zip, one member at a time."""
    members = set(z.namelist())
    rows, ambiguous, t0 = [], 0, time.perf_counter()
    ciks = sorted(pop["cik"].unique())
    for k, cik in enumerate(ciks, 1):
        sub = pop[pop["cik"] == cik]
        name = f"CIK{int(cik):010d}.json"
        gaap = json.loads(z.read(name)).get("facts", {}).get("us-gaap", {}) if name in members else {}
        for r in sub.itertuples():
            rd_tag, rd, a1 = pick(gaap, "R&D", r.accession, r.fiscal_period_end)
            rv_tag, rv, a2 = pick(gaap, "Revenue", r.accession, r.fiscal_period_end)
            ambiguous += int(a1) + int(a2)
            rows.append({"accession": r.accession, "rd": rd, "rd_tag": rd_tag, "revenue": rv, "revenue_tag": rv_tag})
        if every and k % every == 0:
            log(f"  {k} of {len(ciks)} companies read, {time.perf_counter() - t0:.0f} s")
    return pd.DataFrame(rows), ambiguous


def build_table(pop, counts, values):
    """The company-year table with the exclusion reasons, p0, specificity, ranks and gap. Returns (table, reasons, p0)."""
    t = pop.merge(counts, left_on="accession", right_index=True, how="left").merge(values, on="accession", how="left")
    t["has_ai"] = t["has_ai"].fillna(False).astype(bool)
    for col in ("bm_any", "n", "c"):
        t[col] = t[col].fillna(0).astype(int)
    valid_ratio = t["rd"].notna() & t["revenue"].notna() & (t["revenue"] > 0) & (t["rd"] >= 0)
    t["rd_over_revenue"] = np.where(valid_ratio, t["rd"] / t["revenue"].where(t["revenue"] > 0), np.nan)
    t["log_revenue"] = np.where(t["revenue"] > 0, np.log(t["revenue"].where(t["revenue"] > 0)), np.nan)
    reason = pd.Series("", index=t.index, dtype=object)
    conditions = [(t["n"] == 0, REASONS[0]), (t["rd"].isna(), REASONS[1]), (t["revenue"].isna(), REASONS[2]),
                  (t["revenue"] <= 0, REASONS[3]), (t["rd"] < 0, REASONS[4])]
    for cond, name in conditions:  # the first applicable reason, in the registered order; only the AI group is screened
        reason[(reason == "") & t["has_ai"] & cond.fillna(False)] = name
    t["reason"] = reason.where(t["has_ai"], "non-AI group")
    t["main_population"] = t["has_ai"] & (t["reason"] == "")
    m = t[t["main_population"]]
    p0 = (m.groupby("filing_year")["c"].sum() / m.groupby("filing_year")["n"].sum()).to_dict()
    t["specificity"] = np.where(t["main_population"], (t["c"] + P0_WEIGHT * t["filing_year"].map(p0)) / (t["n"] + P0_WEIGHT), np.nan)
    for src, dst in (("specificity", "rank_specificity"), ("rd_over_revenue", "rank_rd_over_revenue")):
        t[dst] = np.nan
        for y, g in t[t["main_population"]].groupby("filing_year"):
            N = len(g)
            if N < 2:
                raise StopRun(f"filing year {y} has {N} main-population 10-K: a percentile rank is undefined")
            t.loc[g.index, dst] = (g[src].rank(method="average") - 1) / (N - 1)
    t["gap"] = t["rank_specificity"] - t["rank_rd_over_revenue"]
    return t, p0


def checks(t, min_main=MIN_MAIN):
    """The registered stops: main population too small, a rank outside [0, 1], an accession twice."""
    if t["accession"].duplicated().any():
        raise StopRun(f"{int(t['accession'].duplicated().sum())} accessions appear twice")
    main = int(t["main_population"].sum())
    if main < min_main:
        raise StopRun(f"the main population has {main} 10-Ks, under {min_main}")
    for col in ("rank_specificity", "rank_rd_over_revenue"):
        r = t.loc[t["main_population"], col]
        if r.isna().any() or (r < 0).any() or (r > 1).any():
            raise StopRun(f"a value of {col} is outside [0, 1] or missing")


def exclusion_table(t, years=YEARS):
    rows = []
    for y in list(years) + ["all"]:
        g = t if y == "all" else t[t["filing_year"] == y]
        ai = g[g["has_ai"]]
        r = {"filing year": y, "operating-company 10-Ks": len(g), "non-AI group": int((~g["has_ai"]).sum()), "AI group": len(ai)}
        for name in REASONS:
            r[name] = int((g["reason"] == name).sum())
            if name == REASONS[0]:
                r["of which no Business or MD&A AI sentence at all"] = int(((g["reason"] == REASONS[0]) & (g["bm_any"] == 0)).sum())
        r["main population"] = int(g["main_population"].sum())
        rows.append(r)
    return pd.DataFrame(rows)


def quantile_table(t, col, years=YEARS):
    qs = [0, .05, .25, .5, .75, .95, 1]
    rows = []
    for y in years:
        s = t.loc[t["main_population"] & (t["filing_year"] == y), col]
        rows.append({"filing year": y, "10-Ks": len(s), **dict(zip(["min", "5%", "25%", "50%", "75%", "95%", "max"], s.quantile(qs).tolist() if len(s) else [np.nan] * 7))})
    return pd.DataFrame(rows)


def n_share_table(t, years=YEARS):
    rows = []
    for y in years:
        s = t.loc[t["main_population"] & (t["filing_year"] == y), "n"]
        N = len(s)
        cnt = {"1": int((s == 1).sum()), "2": int((s == 2).sum()), "3 to 4": int(s.between(3, 4).sum()), "5 or more": int((s >= 5).sum())}
        rows.append({"filing year": y, "10-Ks": N, **{f"n = {k}": v for k, v in cnt.items()}, **{f"share n = {k} %": 100 * v / N if N else np.nan for k, v in cnt.items()}})
    return pd.DataFrame(rows)


def spearman_table(t, years=YEARS):
    rows = []
    for y in years:
        g = t[t["main_population"] & (t["filing_year"] == y)]
        rows.append({"filing year": y, "10-Ks": len(g),
                     "Spearman rho (rank_specificity, rank_rd_over_revenue)": float(g["rank_specificity"].corr(g["rank_rd_over_revenue"], method="spearman")) if len(g) > 2 else np.nan})
    return pd.DataFrame(rows)


def md(tab):
    def f(c, v):
        if pd.isna(v):
            return "n/a"
        if isinstance(v, (float, np.floating)):
            return f"{v:.1f}" if "%" in c else f"{v:.4f}"
        return "2022 to 2026" if v == "all" else str(v)
    cols = list(tab.columns)
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in tab.to_dict("records"):
        L.append("| " + " | ".join(f(c, r[c]) for c in cols) + " |")
    return "\n".join(L)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_report(t, p0, info, sha):
    ex = exclusion_table(t)
    L = ["# Claim-gap score: company-year table (no outcome)", "",
         "Counts and quantiles only, no sentence text, no outcome. M = measured. Built by src/gap/build_company_year.py following docs/decisions.md "
         "\"Pre-registration: claim-gap score and validation\" (2026-11-25) without any change of a registered rule. Item 4.02, NT 10-K and 10-K/A rows were not read "
         "(the filings table was read with a filter on form = 10-K) and the table has no event column. Join (a) only; cik = the smallest cik of the accession; SIC 6189 excluded.", "",
         f"- Operating-company 10-Ks filed 2022 to 2026: {len(t)} (SIC 6189 removed: {info['removed_6189']}). The facts of the chosen R&D or revenue tag differ in value for {info['ambiguous']} "
         "10-K and tag pairs (the latest filed value is used).",
         f"- Before the positivity exclusions the S1 population at m = 1 has {info['s1_before_positivity']} 10-Ks (the pre-registration and the census report 3,681).", "",
         "## 1. Population and exclusions (each 10-K is counted in the first reason that applies, in this order)", "", md(ex), "",
         "## 2. p0 (pooled concrete share over the main population of the filing year)", "",
         "| filing year | p0 |", "|---|---|"]
    L += [f"| {y} | {v:.4f} |" for y, v in sorted(p0.items())]
    L += ["", "## 3. Quantiles over the main population, by filing year", ""]
    for col in ("specificity", "rd_over_revenue", "gap"):
        L += [f"{col}:", "", md(quantile_table(t, col)), ""]
    L += ["## 4. Share of 10-Ks by n (concrete plus vague sentences in Business and MD&A), main population", "", md(n_share_table(t)), "",
          "## 5. Spearman correlation between the two ranks (claims against financials; no outcome), by filing year", "", md(spearman_table(t)), "",
          "## 6. File", "", f"sha256 of data/gap/company_year.parquet: {sha}", "",
          "The 10-Ks of 2026 take part in the ranks of their own year only; they have no complete outcome window and enter no test. The ranks and the gap exist only for "
          "the main population (empty elsewhere).", ""]
    return "\n".join(L)


def run(routed_path=ROUTED, zip_path=ZIP, filings_path=FILINGS, entities_path=ENTITIES, out_parquet=OUT_PARQUET, out_md=OUT_MD, min_main=MIN_MAIN, log=print, every=1000):
    try:
        z = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise StopRun(f"the zip cannot be read ({type(e).__name__}): {zip_path}") from None
    pop, removed = load_population(filings_path, entities_path)
    log(f"operating-company 10-Ks 2022 to 2026: {len(pop)} (SIC 6189 removed: {removed}); only form == 10-K rows of the filings table were read")
    counts = sentence_counts(routed_path)
    values, ambiguous = read_values(z, pop, log, every)
    t, p0 = build_table(pop, counts, values)
    s1 = t[t["has_ai"] & (t["n"] >= 1) & t["rd"].notna() & t["revenue"].notna()]
    info = {"removed_6189": removed, "ambiguous": ambiguous, "s1_before_positivity": len(s1)}
    checks(t, min_main)
    out = t[COLUMNS].sort_values("accession").reset_index(drop=True)
    os.makedirs(os.path.dirname(out_parquet) or ".", exist_ok=True)
    out.to_parquet(out_parquet, index=False)
    sha = sha256_file(out_parquet)
    report = build_report(t, p0, info, sha)
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(report)
    log(report)
    log(f"written: {out_parquet} and {out_md}")
    return out, t, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
