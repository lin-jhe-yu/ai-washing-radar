"""Tests for src/analysis/xbrl_restatement.py with a small synthetic companyfacts.zip (never touches data/, never unzips to disk).
Run from the repo root: python tests/test_xbrl_restatement.py (or pytest)."""
import io
import json
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, "src/analysis")
import numpy as np
import pandas as pd

import xbrl_coverage as X
import xbrl_restatement as R


def fact(end, accn, filed, val, form="10-K", start=None):
    e = {"end": end, "val": val, "accn": accn, "fy": 2021, "fp": "FY", "form": form, "filed": filed}
    if start:
        e["start"] = start
    return e


def tag(entries):
    return {"label": "x", "description": "y", "units": {"USD": entries}}


def member(cik, gaap):
    return json.dumps({"cik": cik, "entityName": f"C{cik}", "facts": {"dei": {}, "us-gaap": gaap}})


S21 = "2021-01-01"
E21 = "2021-12-31"


def build():
    d = tempfile.mkdtemp()
    g1 = {
        "Revenues": tag([fact(E21, "k1", "2022-03-01", 100, start=S21), fact(E21, "k1n", "2023-03-01", 110, start=S21)]),   # a: 100, latest b: 110
        "ResearchAndDevelopmentExpense": tag([fact(E21, "k1n", "2023-03-01", 5, start=S21)]),                              # b only, filed 365 days later
        "PaymentsToAcquirePropertyPlantAndEquipment": tag([fact(E21, "k0", "2021-02-01", 7, start=S21)]),                  # b only, filed earlier
        "Assets": tag([fact(E21, "k1", "2022-03-01", 1000)]),                                                               # a and b, same value
        "NetIncomeLoss": tag([fact(E21, "k1", "2022-03-01", 9, start=S21), fact(E21, "k1n", "2023-03-01", 9, start=S21)]),  # same value twice
    }
    g2 = {
        "ResearchAndDevelopmentExpense": tag([fact(E21, "k2n", "2023-03-11", 6, start=S21)]),                               # b only, 375 days later
        "Revenues": tag([fact(E21, "k2", "2022-03-01", 50, start=S21)]),                                                    # a only
    }
    zp = os.path.join(d, "companyfacts.zip")
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("CIK0000000001.json", member(1, g1))
        z.writestr("CIK0000000002.json", member(2, g2))
    rows = [("k1", 1, "10-K", "2022-03-01", E21), ("k2", 2, "10-K", "2022-03-01", E21), ("k5", 1, "10-K", "2023-03-01", "2022-12-31"),
            ("late", 9, "8-K", "2026-11-06", "2026-11-06")]
    f = pd.DataFrame([{"cik": c, "accession": a, "filing_date": dt, "form": fm, "items": "", "year": int(dt[:4]), "report_date": rd} for a, c, fm, dt, rd in rows])
    fp = os.path.join(d, "f.parquet")
    f.to_parquet(fp, index=False)
    ep = os.path.join(d, "e.parquet")
    pd.DataFrame({"cik": [1, 2, 9], "sic": ["7372", "2834", "7372"]}).to_parquet(ep, index=False)
    rp = os.path.join(d, "r.parquet")
    pd.DataFrame({"accession": ["k1"], "year": [2022]}).to_parquet(rp, index=False)
    cp = os.path.join(d, "coverage.parquet")
    X.run(zp, fp, ep, rp, cp, os.path.join(d, "cov.md"), log=lambda m: None, every=0)
    return {"d": d, "zip": zp, "filings": fp, "cov": cp, "md": os.path.join(d, "cov.md")}


def go(w):
    buf = io.StringIO()
    out = R.run(w["zip"], w["cov"], w["filings"], w["md"], log=lambda m: print(m, file=buf), every=0)
    return out, buf.getvalue()


def row(t, **kw):
    m = pd.Series(True, index=t.index)
    for k, v in kw.items():
        m &= t[k] == v
    assert m.sum() == 1, kw
    return t[m].iloc[0]


def test_cik_counts_confirm_which_group_the_figure_describes():
    w = build()
    (cc, t2, t3, t4), log = go(w)
    assert cc == {"10-Ks": 3, "ciks all": 2, "ciks AI": 1, "ciks no AI": 2, "ciks in both": 1, "10-Ks AI": 1, "10-Ks no AI": 2}
    assert "counted the distinct ciks of ALL 3 operating-company 10-Ks" in log and "all 2; 10-Ks with AI sentences (1 10-Ks): 1" in log


def test_b_only_filed_later_share_and_median_gap():
    w = build()
    (cc, t2, t3, t4), _ = go(w)
    r = row(t2, indicator="R&D", has_ai=True, year=2022)
    assert (r["b only"], r["filed later"], r["share later"], r["median gap days"]) == (1, 1, 100.0, 365.0)
    r = row(t2, indicator="R&D", has_ai=False, year=2022)
    assert (r["b only"], r["filed later"], r["median gap days"]) == (1, 1, 375.0)       # 2023-03-11 minus 2022-03-01
    r = row(t2, indicator="Capex", has_ai=True, year=2022)
    assert (r["b only"], r["filed later"], r["share later"], r["median gap days"]) == (1, 0, 0.0, -393.0)   # filed 2021-02-01: earlier, signed gap
    r = row(t2, indicator="Revenue", has_ai=True, year=2022)
    assert r["b only"] == 0 and np.isnan(r["median gap days"])                           # a value in both versions is not b-only
    r = row(t2, indicator="R&D", has_ai=True, year="all")
    assert r["10-Ks"] == 1 and r["b only"] == 1


def test_values_that_differ_between_the_10k_and_the_latest_filing_of_the_period():
    w = build()
    (cc, t2, t3, t4), _ = go(w)
    r = row(t3, indicator="Revenue", has_ai=True, year=2022)
    assert (r["both"], r["values differ"], r["share differ"]) == (1, 1, 100.0)           # 100 in the 10-K, 110 in the later filing
    assert row(t3, indicator="Revenue", has_ai=False, year=2022)["values differ"] == 0 and row(t3, indicator="Revenue", has_ai=False, year=2022)["both"] == 1
    assert row(t3, indicator="Assets", has_ai=True, year=2022)["values differ"] == 0
    assert row(t3, indicator="NetIncome", has_ai=True, year=2022)["values differ"] == 0  # the same number twice
    assert row(t3, indicator="R&D", has_ai=True, year=2022)["both"] == 0                 # b only: no value in (a)
    assert row(t3, indicator="Revenue", has_ai=True, year=2023)["both"] == 0


def test_main_ratio_counts_in_version_a():
    w = build()
    (cc, t2, t3, t4), _ = go(w)
    a = row(t4, has_ai=True, year=2022)
    assert (a["10-Ks"], a["R&D (a)"], a["revenue (a)"], a["R&D and revenue (a)"]) == (1, 0, 1, 0)   # the R&D fact is from another accession
    b = row(t4, has_ai=False, year=2022)
    assert (b["10-Ks"], b["R&D (a)"], b["revenue (a)"], b["R&D and revenue (a)"]) == (1, 0, 1, 0)
    assert row(t4, has_ai=False, year=2023)["10-Ks"] == 1 and row(t4, has_ai=False, year="all")["10-Ks"] == 2


def test_evaluate_ties_and_tag_priority():
    rows = [(0, "T0", E21, "k", "10-K", "2022-03-01", 1), (0, "T0", E21, "k", "10-K", "2022-09-01", 2), (1, "T1", E21, "k", "10-K", "2022-03-01", 3),
            (1, "T1", E21, "k2", "10-K", "2024-01-01", 4)]
    e = R.evaluate(rows, "k", E21)
    assert e["a"] and e["b"] and e["val_a"] == 2 and e["val_b"] == 2 and e["b_filed"] == "2024-01-01"   # priority 0 tag: its latest filed fact, in both versions
    e = R.evaluate(rows, "none", E21)
    assert not e["a"] and e["b"] and e["val_a"] is None and e["b_filed"] == "2024-01-01"
    assert R.evaluate(rows, "k", "1999-12-31") == {"a": False, "b": False, "b_filed": None, "val_a": None, "val_b": None}


def test_the_section_goes_after_the_existing_ones_and_reruns_replace_only_itself():
    w = build()
    above = open(w["md"]).read()
    go(w)
    first = open(w["md"]).read()
    assert first.startswith(above.rstrip("\n")) and first.count(R.HEADING) == 1 and first.index(R.HEADING) > first.index("## Discovery")
    go(w)
    assert open(w["md"]).read() == first
    open(w["md"], "a").write("\n## A later section\n\nkept\n")
    go(w)
    final = open(w["md"]).read()
    assert final.count(R.HEADING) == 1 and final.endswith("## A later section\n\nkept\n") and final.startswith(above.rstrip("\n"))


def test_nothing_is_unzipped_no_sentence_text_and_stops():
    w = build()
    before = sorted(os.listdir(w["d"]))
    (cc, t2, t3, t4), log = go(w)
    assert sorted(os.listdir(w["d"])) == before                                          # no new file next to the inputs, the md is rewritten in place
    md = open(w["md"]).read()
    for part in ("### 1. Which group", "### 2. 10-Ks with a value in (b) but not in (a)", "### 3. 10-Ks with a value in both versions", "### 4. R&D and revenue",
                 "median gap days", "share differ", "R&D and revenue (a)"):
        assert part in md, part
    src = open("src/analysis/xbrl_restatement.py").read()
    assert '"sentence"' not in src and "extract" not in src
    try:
        R.run(os.path.join(w["d"], "nope.zip"), w["cov"], w["filings"], w["md"], log=lambda m: None)
    except R.StopRun as e:
        assert "cannot be read" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        R.run(w["zip"], os.path.join(w["d"], "nope.parquet"), w["filings"], w["md"], log=lambda m: None)
    except R.StopRun as e:
        assert "run xbrl_coverage.py first" in str(e)
    else:
        raise AssertionError("must stop")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
