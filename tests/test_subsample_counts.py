"""Tests for src/analysis/subsample_counts.py with small synthetic tables (never touches data/).
Run from the repo root: python tests/test_subsample_counts.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import event_counts as EC
import subsample_counts as SC
import test_event_counts as TEC
import xbrl_coverage as X

AI = ["k1", "k2", "k4", "k5", "k8"]


def world():
    rows = TEC.base_rows() + [("k8", 1, "10-K", "2023-03-01", "")]  # cik 1 has a second 10-K in 2023
    rp0, fp, ep = TEC.files(rows, ai=AI, sic={6: "6189", 7: None})
    d = os.path.dirname(rp0)
    sent = {"k1": ["Business"] * 3 + ["Risk Factors"], "k2": ["Risk Factors"] * 2, "k4": ["MD&A"] * 12,
            "k5": ["Business"] * 5 + ["MD&A"] * 5, "k8": ["Business"]}
    recs = [{"accession": a, "year": int({"k1": 2022, "k2": 2022, "k4": 2025, "k5": 2025, "k8": 2023}[a]), "section": s, "label": "SECRET", "sentence": "secret text"}
            for a, secs in sent.items() for s in secs]
    rp = os.path.join(d, "routed.parquet")
    pd.DataFrame(recs).to_parquet(rp, index=False)
    spec = {  # accession: (cik, year, has_ai, any R&D, any revenue, any capex, Assets)
        "k1": (1, 2022, True, True, True, False, True), "k2": (2, 2022, True, False, True, True, True), "k4": (4, 2025, True, True, True, True, True),
        "k5": (5, 2025, True, False, False, False, False), "k8": (1, 2023, True, True, True, False, False), "k3": (3, 2022, False, True, True, True, True)}
    cov = []
    for a, (cik, y, ai, rd, rv, cx, asset) in spec.items():
        r = {"accession": a, "cik": cik, "year": y, "report_date": "x", "has_ai": ai, "has_file": True}
        for t in X.ALL_TAGS:
            r[f"a_{t}"] = r[f"b_{t}"] = False
        r["a_ResearchAndDevelopmentExpense"], r["a_Revenues"], r["a_PaymentsToAcquirePropertyPlantAndEquipment"], r["a_Assets"] = rd, rv, cx, asset
        cov.append(r)
    cp = os.path.join(d, "coverage.parquet")
    pd.DataFrame(cov).to_parquet(cp, index=False)
    return {"d": d, "cov": cp, "routed": rp, "filings": fp, "entities": ep, "md": os.path.join(d, "cov.md")}


def go(w):
    buf = io.StringIO()
    res = SC.run(w["cov"], w["routed"], w["filings"], w["entities"], w["md"], log=lambda m: print(m, file=buf))
    return res, buf.getvalue()


def row(t, y):
    return t[t["filing year"] == y].iloc[0]


def test_columns_are_printed_first_and_the_run_stops_when_one_is_missing():
    w = world()
    (res, log) = go(w)
    assert log.startswith("columns of coverage.parquet: accession, cik, year")
    cov = pd.read_parquet(w["cov"])
    for drop in ("accession", "has_ai", "a_Assets", "a_Revenues", "a_PaymentsForSoftware", "a_ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost"):
        p = os.path.join(w["d"], "c2.parquet")
        cov.drop(columns=[drop]).to_parquet(p, index=False)
        buf = io.StringIO()
        try:
            SC.run(p, w["routed"], w["filings"], w["entities"], w["md"], log=lambda m: print(m, file=buf))
        except SC.StopRun as e:
            assert drop in str(e) and buf.getvalue().startswith("columns of coverage.parquet:")
        else:
            raise AssertionError(f"must stop without {drop}")
    try:
        SC.run(os.path.join(w["d"], "nope.parquet"), w["routed"], w["filings"], w["entities"], w["md"], log=lambda m: None)
    except SC.StopRun as e:
        assert "xbrl_coverage.py" in str(e)
    else:
        raise AssertionError("must stop")


def test_events_by_year_for_the_ai_group_and_both_subsamples():
    w = world()
    res, _ = go(w)
    a0, s1, s2 = (res["subsamples"][n] for n in ("AI group", "S1: R&D and revenue", "S2: capex and Assets"))
    assert (a0["n"], a0["ciks"]) == (5, 4) and (s1["n"], s1["ciks"]) == (3, 2) and (s2["n"], s2["ciks"]) == (2, 2)
    t = a0[12]
    r22, r23, r25, tot = row(t, 2022), row(t, 2023), row(t, 2025), row(t, "all")
    assert (r22["10-Ks"], r22["ciks"], r22["complete window"]) == (2, 2, 2)
    assert (r22["8-K Item 4.02: 10-Ks"], r22["8-K Item 4.02: events"], r22["NT 10-K: events"], r22["10-K/A: events"]) == (1, 1, 1, 0)  # the NT 10-K is exactly 12 months later
    assert (r23["10-Ks"], r23["complete window"], r23["NT 10-K: events"]) == (1, 1, 0)       # the 10-K/A of k1 is 12 months and 1 day after k8
    assert (r25["10-Ks"], r25["complete window"], r25["NT 10-K: 10-Ks"]) == (2, 1, 1)        # k4's window is still open
    assert (tot["10-Ks"], tot["ciks"], tot["complete window"], tot["NT 10-K: events"]) == (5, 4, 4, 2)
    t24 = a0[24]
    assert (row(t24, 2022)["8-K Item 4.02: events"], row(t24, 2022)["NT 10-K: events"], row(t24, 2022)["10-K/A: events"]) == (2, 1, 0)
    assert (row(t24, 2023)["10-K/A: events"], row(t24, 2023)["NT 10-K: events"]) == (1, 0)    # the NT 10-K of the same day is not strictly after
    assert (row(t24, 2025)["complete window"], row(t24, "all")["complete window"]) == (0, 3)
    assert (row(s1[12], "all")["10-Ks"], row(s1[12], "all")["ciks"], row(s1[12], "all")["complete window"], row(s1[12], "all")["NT 10-K: events"]) == (3, 2, 2, 1)
    assert row(s1[24], "all")["10-K/A: events"] == 1
    assert (row(s2[12], "all")["complete window"], row(s2[12], "all")["8-K Item 4.02: events"]) == (1, 0)
    assert row(s2[24], "all")["8-K Item 4.02: events"] == 1 and row(s2[24], 2022)["10-Ks"] == 1


def test_distinct_ciks_with_an_event_per_window_and_subsample():
    w = world()
    res, _ = go(w)
    c = res["ciks"]
    assert c[("AI group", 12)] == {"ciks (complete window)": 3, "ciks with any event": 2, "ciks with 8-K Item 4.02": 1, "ciks with NT 10-K": 2, "ciks with 10-K/A": 0}
    assert c[("AI group", 24)] == {"ciks (complete window)": 2, "ciks with any event": 2, "ciks with 8-K Item 4.02": 2, "ciks with NT 10-K": 1, "ciks with 10-K/A": 1}
    assert c[("S1: R&D and revenue", 12)]["ciks with any event"] == 1 and c[("S1: R&D and revenue", 24)]["ciks with 10-K/A"] == 1
    assert c[("S2: capex and Assets", 12)]["ciks with any event"] == 0 and c[("S2: capex and Assets", 24)]["ciks with 8-K Item 4.02"] == 1
    assert res["s1_multi_year"] == {"ciks": 2, "ciks with 10-Ks in at least two filing years": 1}


def test_sentence_distribution_bins_and_the_share_without_business_or_mda():
    w = world()
    res, _ = go(w)
    allt, hard = res["sentences"]["all three sections"].set_index("filing year"), res["sentences"]["Business and MD&A"].set_index("filing year")
    r = allt.loc[2022]
    assert (r["10-Ks"], r["min"], r["25%"], r["median"], r["75%"], r["max"]) == (2, 2.0, 2.5, 3.0, 3.5, 4.0) and r["2 to 4"] == 2 and r["share with none %"] == 0.0
    r = hard.loc[2022]
    assert (r["min"], r["max"], r["0"], r["2 to 4"], r["share with none %"]) == (0.0, 3.0, 1, 1, 50.0)   # k2 has only Risk Factors sentences
    assert allt.loc[2023, "1"] == 1 and allt.loc[2025, "10 or more"] == 2 and hard.loc[2025, "10 or more"] == 2
    t = allt.loc["all"]
    assert (t["min"], t["25%"], t["median"], t["75%"], t["max"]) == (1.0, 2.0, 4.0, 10.0, 12.0) and hard.loc["all", "median"] == 3.0
    assert sum(allt.loc["all", SC.BIN_LABELS]) == 5 and hard.loc["all", "0"] == 1


def test_no_labels_scores_or_text_are_read_and_the_section_is_appended_once():
    src = open("src/analysis/subsample_counts.py").read()
    assert 'columns=["accession", "section"]' in src and '"label"' not in src and '"final_label"' not in src and "p_concrete" not in src
    w = world()
    open(w["md"], "w").write("# XBRL coverage census\n\n## Discovery\n\nrows\n")
    res, log = go(w)
    first = open(w["md"]).read()
    assert first.startswith("# XBRL coverage census\n\n## Discovery\n\nrows") and first.count(SC.HEADING) == 1 and "appended to:" in log
    go(w)
    assert open(w["md"]).read() == first
    open(w["md"], "a").write("\n## A later section\n\nkept\n")
    go(w)
    final = open(w["md"]).read()
    assert final.count(SC.HEADING) == 1 and final.endswith("## A later section\n\nkept\n")
    for bad in ("SECRET", "secret text"):
        assert bad not in first + log
    for part in ("### AI group: 5 10-Ks, 4 distinct ciks", "### S1: R&D and revenue", "### S2: capex and Assets", "Events within 12 months:", "Events within 24 months:",
                 "Distinct ciks with at least one event", "at least two different filing years", "share with none %", "overlap in the 24-month"):
        assert part in first, part


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
