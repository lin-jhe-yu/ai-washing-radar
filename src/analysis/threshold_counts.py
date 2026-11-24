"""Sentence-count thresholds inside the XBRL subsamples (read only; counts only, no share of concrete, no score, no relation between labels and events).

Run from the repository root:
  python src/analysis/threshold_counts.py
Population, subsamples and window rules are those of subsample_counts.py: operating-company 10-Ks filed 2022 to 2026, join (a), the AI group (the accession
has at least one AI sentence), cik = the smallest cik of the accession; S1 = a value for any R&D tag and any revenue tag; S2 = a value for any capex tag and
Assets. n_cv = the number of Business and MD&A AI sentences of the 10-K whose final_label is concrete or vague (only these three columns of the routed
file are read: accession, section, final_label; the labels are used only to count sentences). For m = 1, 2, 3, 5 and for S1, S2 and the whole AI group:
1. the number of 10-Ks with n_cv >= m and their distinct ciks, by filing year;
2. among those with a complete 12-month window (it ended on or before the latest filing date in filings.parquet): the number of 8-K Item 4.02, NT 10-K
   and 10-K/A events in the 12-month window (strictly after the filing date, window end inclusive) and the distinct ciks with at least one Item 4.02 event;
3. for S1 and S2: the ciks with n_cv >= m in at least two different filing years.
Appends the section "## Sentence-count thresholds" to docs/results/xbrl_coverage.md (an earlier copy is replaced; the rest of the file is unchanged).
"""
import argparse
import os
import sys

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_counts as EC
import subsample_counts as SC

COVERAGE = SC.COVERAGE
ROUTED = SC.ROUTED
FILINGS = SC.FILINGS
ENTITIES = SC.ENTITIES
MD_PATH = SC.MD_PATH
HEADING = "## Sentence-count thresholds"
YEARS = SC.YEARS
THRESHOLDS = (1, 2, 3, 5)
MONTHS = 12
HARD = SC.HARD
CV = ("concrete", "vague")
SUBSAMPLES = SC.SUBSAMPLES
ROUTED_COLUMNS = ["accession", "section", "final_label"]


class StopRun(Exception):
    pass


def n_cv_per_accession(routed_path, accessions):
    """Number of Business and MD&A sentences with final_label concrete or vague per accession (0 when there is none)."""
    r = pd.read_parquet(routed_path, columns=ROUTED_COLUMNS)
    r = r[r["accession"].isin(set(accessions)) & r["section"].isin(HARD) & r["final_label"].isin(CV)]
    return r.groupby("accession").size().reindex(list(accessions)).fillna(0).astype(int)


def threshold_table(sub, m, years=YEARS):
    """By filing year (and all years): 10-Ks with n_cv >= m, ciks, complete window, events in the 12-month window, ciks with an Item 4.02 event."""
    s = sub[sub["n_cv"] >= m]
    rows = []
    for y in list(years) + ["all"]:
        g = s if y == "all" else s[s["year"] == y]
        e = g[g["complete"]]
        rows.append({"filing year": y, "10-Ks": len(g), "ciks": int(g["cik"].nunique()), "complete window": len(e),
                     "8-K Item 4.02 events": int(e["n_a"].sum()), "NT 10-K events": int(e["n_b"].sum()), "10-K/A events": int(e["n_c"].sum()),
                     "ciks with a 4.02 event": int(e.loc[e["n_a"] > 0, "cik"].nunique())})
    return pd.DataFrame(rows)


def multi_year(sub, m):
    """Ciks with n_cv >= m in at least two different filing years."""
    s = sub[sub["n_cv"] >= m]
    yrs = s.groupby("cik")["year"].nunique()
    return {"ciks with n_cv >= m": int(yrs.size), "ciks in at least two filing years": int((yrs >= 2).sum())}


def build(cov, d, routed_path, years=YEARS):
    c = SC.flags(cov).merge(d["tenk"][["accession", "date"]], on="accession", how="left")
    ai = c[c["has_ai"]].copy()
    ai["n_cv"] = ai["accession"].map(n_cv_per_accession(routed_path, ai["accession"]))
    res = {"tables": {}, "multi": {}, "latest": d["latest"], "n_cv": ai["n_cv"]}
    for name, key in SUBSAMPLES:
        sub = ai if key is None else ai[ai[key]]
        wc = SC.window_counts(sub, d["events"], d["latest"], MONTHS).merge(sub[["accession", "year", "n_cv"]], on="accession")
        for m in THRESHOLDS:
            res["tables"][(name, m)] = threshold_table(wc, m, years)
            if key is not None:
                res["multi"][(name, m)] = multi_year(wc, m)
    return res


def build_section(res):
    L = [HEADING, "",
         "Counts only: no share of concrete, no score and no relation between labels and events is computed; no sentence text. M = measured. Population, subsamples "
         "and window rules as in the section \"Subsample counts\": operating-company 10-Ks filed 2022 to 2026 with AI sentences, join (a), cik = the smallest cik of the "
         "accession; S1 = a value for any R&D tag and any revenue tag; S2 = a value for any capex tag and Assets. n_cv = the number of Business and MD&A AI sentences of "
         "the 10-K whose final_label (after routing) is concrete or vague; the labels are used only to count sentences. For each m the rows show the 10-Ks with n_cv >= m "
         f"and their distinct ciks, and, among those with a complete 12-month window (ended on or before {res['latest'].date()}), the events of the same cik strictly "
         "after the filing date within 12 months and the distinct ciks with at least one Item 4.02 event.", ""]
    for name, _ in SUBSAMPLES:
        L += [f"### {name}", ""]
        for m in THRESHOLDS:
            L += [f"n_cv >= {m}:", "", SC.md(res["tables"][(name, m)]), ""]
    L += ["### Ciks with n_cv >= m in at least two different filing years", "",
          "| subsample | m | ciks with n_cv >= m | ciks in at least two filing years |", "|---|---|---|---|"]
    for (name, m), r in res["multi"].items():
        L.append(f"| {name} | {m} | {r['ciks with n_cv >= m']} | {r['ciks in at least two filing years']} |")
    L.append("")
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


def run(coverage_path=COVERAGE, routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, md_path=MD_PATH, log=print):
    if not os.path.exists(coverage_path):
        raise StopRun(f"missing {coverage_path}; run xbrl_coverage.py first")
    cov = pd.read_parquet(coverage_path)
    try:
        SC.check_columns(cov, log)
    except SC.StopRun as e:
        raise StopRun(str(e)) from None
    missing = [c for c in ROUTED_COLUMNS if c not in pq.read_schema(routed_path).names]
    if missing:
        raise StopRun(f"{routed_path} lacks the columns {missing}")
    d = EC.load(routed_path, filings_path, entities_path)
    res = build(cov, d, routed_path)
    section = build_section(res)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except (StopRun, EC.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
