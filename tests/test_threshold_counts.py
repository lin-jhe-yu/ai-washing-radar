"""Tests for src/analysis/threshold_counts.py with small synthetic tables (never touches data/).
Run from the repo root: python tests/test_threshold_counts.py (or pytest)."""
import io
import os
import sys

sys.path.insert(0, "src/analysis")
sys.path.insert(0, "tests")
import pandas as pd

import threshold_counts as TC
import test_subsample_counts as TSC

# (section, final_label) of the AI sentences of each accession
SENT = {
    "k1": [("Business", "concrete"), ("Business", "vague"), ("Business", "risk"), ("Risk Factors", "concrete")],   # n_cv = 2
    "k2": [("Risk Factors", "risk"), ("Risk Factors", "risk")],                                                       # n_cv = 0
    "k4": [("MD&A", "concrete")] * 6 + [("MD&A", "vague")] * 6,                                                       # n_cv = 12
    "k5": [("Business", "concrete")] * 3 + [("Business", "vague")] * 2 + [("MD&A", "risk")] * 5,                      # n_cv = 5
    "k8": [("Business", "vague")],                                                                                    # n_cv = 1
}
YEAR = {"k1": 2022, "k2": 2022, "k4": 2025, "k5": 2025, "k8": 2023}


def world():
    w = TSC.world()
    recs = [{"accession": a, "year": YEAR[a], "section": s, "final_label": lab, "label": "SECRET", "sentence": "secret text"}
            for a, items in SENT.items() for s, lab in items]
    pd.DataFrame(recs).to_parquet(w["routed"], index=False)
    return w


def go(w):
    buf = io.StringIO()
    res = TC.run(w["cov"], w["routed"], w["filings"], w["entities"], w["md"], log=lambda m: print(m, file=buf))
    return res, buf.getvalue()


def row(t, y):
    return t[t["filing year"] == y].iloc[0]


def test_n_cv_counts_only_business_and_mda_concrete_or_vague():
    w = world()
    n = TC.n_cv_per_accession(w["routed"], ["k1", "k2", "k4", "k5", "k8", "nothing"])
    assert n.to_dict() == {"k1": 2, "k2": 0, "k4": 12, "k5": 5, "k8": 1, "nothing": 0}


def test_ai_group_tables_for_each_threshold():
    w = world()
    res, _ = go(w)
    g = lambda m: res["tables"][("AI group", m)]
    t = g(1)
    assert (row(t, 2022)["10-Ks"], row(t, 2023)["10-Ks"], row(t, 2025)["10-Ks"], row(t, "all")["10-Ks"], row(t, "all")["ciks"]) == (1, 1, 2, 4, 3)   # k2 has n_cv = 0
    a = row(t, "all")
    assert (a["complete window"], a["8-K Item 4.02 events"], a["NT 10-K events"], a["10-K/A events"], a["ciks with a 4.02 event"]) == (3, 1, 2, 0, 1)
    t = g(2)
    assert (row(t, "all")["10-Ks"], row(t, 2023)["10-Ks"], row(t, "all")["ciks"]) == (3, 0, 3)                      # k8 (n_cv = 1) drops out
    a = row(t, "all")
    assert (a["complete window"], a["8-K Item 4.02 events"], a["NT 10-K events"]) == (2, 1, 2)
    for m in (3, 5):
        t = g(m)
        a = row(t, "all")
        assert (a["10-Ks"], a["ciks"], a["complete window"], a["8-K Item 4.02 events"], a["NT 10-K events"], a["ciks with a 4.02 event"]) == (2, 2, 1, 0, 1, 0)   # k4 and k5; only k5's window is complete
    assert row(g(5), 2025)["10-Ks"] == 2 and row(g(5), 2022)["10-Ks"] == 0


def test_s1_and_s2_tables_and_the_multi_year_ciks():
    w = world()
    res, _ = go(w)
    s1 = lambda m: res["tables"][("S1: R&D and revenue", m)]
    s2 = lambda m: res["tables"][("S2: capex and Assets", m)]
    a = row(s1(1), "all")
    assert (a["10-Ks"], a["ciks"], a["complete window"], a["8-K Item 4.02 events"], a["NT 10-K events"], a["10-K/A events"], a["ciks with a 4.02 event"]) == (3, 2, 2, 1, 1, 0, 1)
    assert row(s1(2), "all")["10-Ks"] == 2 and row(s1(2), "all")["complete window"] == 1 and row(s1(3), "all")["10-Ks"] == 1 and row(s1(3), "all")["complete window"] == 0
    assert row(s2(1), "all")["10-Ks"] == 1 and row(s2(1), 2022)["10-Ks"] == 0 and row(s2(1), 2025)["10-Ks"] == 1 and row(s2(1), "all")["complete window"] == 0
    assert row(s2(3), "all")["10-Ks"] == 1
    mu = res["multi"]
    assert mu[("S1: R&D and revenue", 1)] == {"ciks with n_cv >= m": 2, "ciks in at least two filing years": 1}   # cik 1 in 2022 and 2023
    assert mu[("S1: R&D and revenue", 2)] == {"ciks with n_cv >= m": 2, "ciks in at least two filing years": 0}   # the 2023 10-K has n_cv = 1
    assert mu[("S1: R&D and revenue", 5)]["ciks in at least two filing years"] == 0
    assert mu[("S2: capex and Assets", 1)] == {"ciks with n_cv >= m": 1, "ciks in at least two filing years": 0}
    assert ("AI group", 1) not in mu                                                                                 # only S1 and S2 have this table


def test_stops_on_missing_columns_and_files_and_nothing_else_is_computed():
    w = world()
    p = os.path.join(w["d"], "r2.parquet")
    pd.read_parquet(w["routed"]).drop(columns=["final_label"]).to_parquet(p, index=False)
    try:
        TC.run(w["cov"], p, w["filings"], w["entities"], w["md"], log=lambda m: None)
    except TC.StopRun as e:
        assert "final_label" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        TC.run(os.path.join(w["d"], "none.parquet"), w["routed"], w["filings"], w["entities"], w["md"], log=lambda m: None)
    except TC.StopRun as e:
        assert "xbrl_coverage.py" in str(e)
    else:
        raise AssertionError("must stop")
    src = open("src/analysis/threshold_counts.py").read()
    for banned in ("p_concrete", ".mean(", "/ len(", "groupby(\"final_label\")", "pd.crosstab"):
        assert banned not in src.split('"""', 2)[2], banned
    assert 'ROUTED_COLUMNS = ["accession", "section", "final_label"]' in src


def test_the_section_is_appended_once_after_the_others_and_has_no_text():
    w = world()
    open(w["md"], "w").write("# XBRL coverage census\n\n## Subsample counts\n\nrows\n")
    res, log = go(w)
    first = open(w["md"]).read()
    assert first.startswith("# XBRL coverage census\n\n## Subsample counts\n\nrows") and first.count(TC.HEADING) == 1 and first.index(TC.HEADING) > first.index("## Subsample counts")
    go(w)
    assert open(w["md"]).read() == first
    open(w["md"], "a").write("\n## A later section\n\nkept\n")
    go(w)
    final = open(w["md"]).read()
    assert final.count(TC.HEADING) == 1 and final.endswith("## A later section\n\nkept\n")
    for bad in ("SECRET", "secret text"):
        assert bad not in first + log
    for part in ("### AI group", "### S1: R&D and revenue", "### S2: capex and Assets", "n_cv >= 1:", "n_cv >= 5:", "ciks with a 4.02 event",
                 "at least two different filing years", "the labels are used only to count sentences"):
        assert part in first, part


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
