"""Restatement-leak check for the XBRL join (read only; counts and shares only, no sentence text).

Run from the repository root (after xbrl_coverage.py wrote data/xbrl/coverage.parquet):
  python src/analysis/xbrl_restatement.py
Input: data/xbrl/companyfacts.zip (members read one at a time, never unzipped), data/xbrl/coverage.parquet, data/bulk/filings.parquet.
Question: join (b) takes facts of form 10-K with end = report_date from ANY accession, and the latest filed wins; a later 10-K repeats the prior
year as a comparative, so (b) can carry restated or recast values that the company had not published when the 10-K was filed. This script measures it.
1. Distinct ciks of the two groups (and of both together).
2. For each indicator (any R&D, any capex, any revenue, Assets, NetIncomeLoss) the 10-Ks with a value in (b) but not in (a): per filing year, AI and
   non-AI; the share whose chosen (b) fact was filed later than the 10-K's filing_date, and the median signed gap in days (filed minus filing_date).
3. For the 10-Ks with a value in both versions: the share where the values differ. The tag compared is the first tag of the group (in the order of
   xbrl_coverage.TAGS) that has a value in (a); its (a) value is compared with the latest filed form-10-K fact of the same tag and period.
4. For R&D and revenue (the two groups of the proposed main ratio): the number of 10-Ks with a value in (a), by group and year.
Rules of the facts are those of xbrl_coverage.py (unit USD; flow items 350 to 380 days; Assets an instant). The chosen (b) fact of a group is the latest
filed among the form-10-K facts of all tags of the group (ties: the tag listed first). Appends the section "## Restatement-leak check" to
docs/results/xbrl_coverage.md after the existing sections (an earlier copy of this section is replaced).
"""
import argparse
import json
import os
import sys
import time
import zipfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xbrl_coverage as X

ZIP = X.ZIP
COVERAGE = X.OUT_PARQUET
FILINGS = X.FILINGS
MD_PATH = X.OUT_MD
HEADING = "## Restatement-leak check"
YEARS = X.YEARS
INDICATORS = ("R&D", "Capex", "Revenue", "Assets", "NetIncome")
LABEL = {"R&D": "any R&D", "Capex": "any capex", "Revenue": "any revenue", "Assets": "Assets", "NetIncome": "NetIncomeLoss"}


class StopRun(Exception):
    pass


def acceptable(tag, e):
    """Same rule as xbrl_coverage.tag_sets: flow items need 350 to 380 days, a stock item needs an instant."""
    if tag in X.STOCK:
        return "start" not in e
    return "start" in e and X.MIN_DAYS <= X.days(e["start"], e["end"]) <= X.MAX_DAYS


def group_facts(g):
    """{indicator: [(priority, tag, end, accn, form, filed, val)]} of the acceptable USD facts of the counted tags."""
    out = {}
    for grp, tags in X.TAGS.items():
        rows = []
        for pri, tag in enumerate(tags):
            for e in g.get(tag, {}).get("units", {}).get("USD", []):
                if acceptable(tag, e):
                    rows.append((pri, tag, e["end"], e.get("accn"), e.get("form"), e.get("filed"), e.get("val")))
        out[grp] = rows
    return out


def evaluate(rows, accession, report_date):
    """For one 10-K and one group: a_has, b_has, the filed date of the chosen (b) fact, and the (a) and (b) values of the same tag."""
    a = [r for r in rows if r[3] == accession and r[2] == report_date]
    b = [r for r in rows if r[4] == "10-K" and r[2] == report_date]
    res = {"a": bool(a), "b": bool(b), "b_filed": None, "val_a": None, "val_b": None}
    if b:
        res["b_filed"] = max(b, key=lambda r: (r[5] or "", -r[0]))[5]
    if a:
        pri = min(r[0] for r in a)  # the first tag of the group (in list order) that has a value in (a); its latest filed fact
        first = max((r for r in a if r[0] == pri), key=lambda r: r[5] or "")
        same = [r for r in b if r[1] == first[1]]
        res["val_a"] = first[6]
        if same:
            res["val_b"] = max(same, key=lambda r: r[5] or "")[6]
    return res


def census(z, cov, filing_date, log=print, every=1000):
    """One row per (10-K, indicator) with the evaluation of that group."""
    members = set(z.namelist())
    out = []
    ciks = sorted(cov.loc[cov["has_file"], "cik"].unique())
    t0 = time.perf_counter()
    for n, cik in enumerate(ciks, 1):
        facts = json.loads(z.read(f"CIK{int(cik):010d}.json")).get("facts", {}).get("us-gaap", {}) if f"CIK{int(cik):010d}.json" in members else {}
        gf = group_facts(facts)
        for r in cov[cov["cik"] == cik].itertuples():
            for grp in INDICATORS:
                e = evaluate(gf[grp], r.accession, r.report_date)
                out.append({"accession": r.accession, "year": int(r.year), "has_ai": bool(r.has_ai), "indicator": grp,
                            "a": e["a"], "b": e["b"], "b_filed": e["b_filed"], "filing_date": filing_date.get(r.accession),
                            "val_a": e["val_a"], "val_b": e["val_b"]})
        if every and n % every == 0:
            log(f"  {n} of {len(ciks)} companies read, {time.perf_counter() - t0:.0f} s")
    return pd.DataFrame(out)


def cik_counts(cov):
    ai, no = set(cov.loc[cov["has_ai"], "cik"]), set(cov.loc[~cov["has_ai"], "cik"])
    return {"10-Ks": len(cov), "ciks all": len(ai | no), "ciks AI": len(ai), "ciks no AI": len(no), "ciks in both": len(ai & no),
            "10-Ks AI": int(cov["has_ai"].sum()), "10-Ks no AI": int((~cov["has_ai"]).sum())}


def leak_tables(r):
    """Items 2 and 3 per indicator, group and year (and over all years)."""
    r = r.copy()
    r["gap"] = (pd.to_datetime(r["b_filed"]) - pd.to_datetime(r["filing_date"])).dt.days
    rows2, rows3 = [], []
    for ind in INDICATORS:
        for ai in (True, False):
            for y in list(YEARS) + ["all"]:
                g = r[(r["indicator"] == ind) & (r["has_ai"] == ai) & ((r["year"] == y) if y != "all" else True)]
                bo = g[g["b"] & ~g["a"]]
                gaps = bo["gap"].dropna()
                rows2.append({"indicator": ind, "has_ai": ai, "year": y, "10-Ks": len(g), "b only": len(bo), "filed later": int((gaps > 0).sum()),
                              "share later": 100 * float((gaps > 0).mean()) if len(gaps) else float("nan"),
                              "median gap days": float(gaps.median()) if len(gaps) else float("nan")})
                both = g[g["a"] & g["b"] & g["val_a"].notna() & g["val_b"].notna()]
                diff = int((both["val_a"].astype(float) != both["val_b"].astype(float)).sum())
                rows3.append({"indicator": ind, "has_ai": ai, "year": y, "both": len(both), "values differ": diff,
                              "share differ": 100 * diff / len(both) if len(both) else float("nan")})
    return pd.DataFrame(rows2), pd.DataFrame(rows3)


def main_ratio_counts(cov):
    """Item 4: 10-Ks with a value in (a) for any R&D tag, any revenue tag and both, by group and year."""
    rd = cov[[c for c in cov.columns if c.startswith("a_") and c[2:] in X.TAGS["R&D"]]].any(axis=1)
    rv = cov[[c for c in cov.columns if c.startswith("a_") and c[2:] in X.TAGS["Revenue"]]].any(axis=1)
    rows = []
    for ai in (True, False):
        for y in list(YEARS) + ["all"]:
            m = (cov["has_ai"] == ai) & ((cov["year"] == y) if y != "all" else True)
            rows.append({"has_ai": ai, "year": y, "10-Ks": int(m.sum()), "R&D (a)": int((m & rd).sum()), "revenue (a)": int((m & rv).sum()),
                         "R&D and revenue (a)": int((m & rd & rv).sum())})
    return pd.DataFrame(rows)


pct = lambda v: "n/a" if pd.isna(v) else f"{v:.1f}"


def md(t, cols, fmt):
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in t.to_dict("records"):
        L.append("| " + " | ".join(fmt(c, r[c]) for c in cols) + " |")
    return "\n".join(L)


def build_section(cc, t2, t3, t4):
    def fmt(c, v):
        if c == "has_ai":
            return "AI sentences" if v else "no AI sentences"
        if c == "indicator":
            return LABEL[v]
        if c == "year":
            return "2022 to 2026" if v == "all" else str(v)
        if isinstance(v, (float, np.floating)):
            return pct(v)
        return str(v)
    L = [HEADING, "",
         "Counts and shares only, no sentence text. M = measured from data/xbrl/companyfacts.zip, data/xbrl/coverage.parquet and data/bulk/filings.parquet. "
         "Script: src/analysis/xbrl_restatement.py. Join (b) takes facts of form 10-K whose end equals report_date from any accession, and the latest filed "
         "wins; a later 10-K repeats the prior year as a comparative, so (b) can carry restated values that were not public when the 10-K was filed. "
         "This section measures how often that happens. Rules for the facts are those of the sections above. The \"10-Ks\" columns of tables 2 and 3 count the 10-Ks whose cik has a "
         "companyfacts file (the others have no facts in either version; table 4 counts all 10-Ks).", "",
         "### 1. Which group \"8,078 companies\" describes", "",
         f"The figure of 8,078 companies, printed by the first run of the census, counted the distinct ciks of ALL {cc['10-Ks']} operating-company 10-Ks (both groups together), "
         f"not of the AI group. Distinct ciks: all {cc['ciks all']}; 10-Ks with AI sentences ({cc['10-Ks AI']} 10-Ks): {cc['ciks AI']}; "
         f"10-Ks without AI sentences ({cc['10-Ks no AI']} 10-Ks): {cc['ciks no AI']}; ciks in both groups (some years with AI sentences, some without): {cc['ciks in both']}.", "",
         "### 2. 10-Ks with a value in (b) but not in (a)", "",
         "\"filed later\" = the chosen (b) fact (the latest filed form-10-K fact of the group for that period) was filed after the 10-K's own filing_date; the gap is "
         "filed minus filing_date in days (signed; the median is over all (b)-only 10-Ks of the row).", "",
         md(t2, ["indicator", "has_ai", "year", "10-Ks", "b only", "filed later", "share later", "median gap days"], fmt), "",
         "### 3. 10-Ks with a value in both versions: share where the values differ", "",
         "Compared tag: the first tag of the group (in the order of the tag list) that has a value in (a); its (a) value against the latest filed form-10-K fact of the same tag "
         "and period. A difference means the number changed between the 10-K's own filing and a later filing of the same period.", "",
         md(t3, ["indicator", "has_ai", "year", "both", "values differ", "share differ"], fmt), "",
         "### 4. R&D and revenue (the two groups of the proposed main ratio): 10-Ks with a value in (a)", "",
         md(t4, ["has_ai", "year", "10-Ks", "R&D (a)", "revenue (a)", "R&D and revenue (a)"], fmt), "",
         "Reading (descriptive, not a finding): the 2026 10-Ks have almost no later filings yet, so their (b) values cannot have leaked. A high share of (b)-only 10-Ks "
         "whose chosen fact was filed later, or a high share of differing values, would mean that join (b) mixes restated numbers into the 10-K's year; join (a) "
         "uses only what the 10-K itself reported.", ""]
    return "\n".join(L)


def append_section(md_path, section):
    """Replace an earlier copy of this section (up to the next section heading), else append at the end; the rest is unchanged."""
    old = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
    key = "\n" + HEADING
    if key in old or old.startswith(HEADING):
        start = old.index(key) + 1 if key in old else 0
        nxt = old.find("\n## ", start + len(HEADING))
        tail = old[nxt + 1:] if nxt != -1 else ""
        new = old[:start].rstrip("\n") + ("\n\n" if old[:start].strip() else "") + section.rstrip("\n") + "\n" + ("\n" + tail if tail else "")
    else:
        new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + section.rstrip("\n") + "\n"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(new)


def run(zip_path=ZIP, coverage_path=COVERAGE, filings_path=FILINGS, md_path=MD_PATH, log=print, every=1000):
    try:
        z = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise StopRun(f"the zip cannot be read ({type(e).__name__}): {zip_path}") from None
    if not os.path.exists(coverage_path):
        raise StopRun(f"missing {coverage_path}; run xbrl_coverage.py first")
    cov = pd.read_parquet(coverage_path)
    f = pd.read_parquet(filings_path, columns=["accession", "cik", "filing_date", "form"])
    fd = f[f["form"] == "10-K"].sort_values("cik").drop_duplicates("accession").set_index("accession")["filing_date"].to_dict()
    r = census(z, cov, fd, log, every)
    cc = cik_counts(cov)
    t2, t3 = leak_tables(r)
    t4 = main_ratio_counts(cov)
    section = build_section(cc, t2, t3, t4)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return cc, t2, t3, t4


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
