"""Tests for src/analysis/xbrl_coverage.py with a small synthetic companyfacts.zip (never touches data/, never unzips to disk).
Run from the repo root: python tests/test_xbrl_coverage.py (or pytest)."""
import io
import json
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, "src/analysis")
import pandas as pd

import xbrl_coverage as X


def fact(end, accn, form="10-K", start=None, val=100):
    e = {"end": end, "val": val, "accn": accn, "fy": 2021, "fp": "FY", "form": form, "filed": "2022-03-01"}
    if start:
        e["start"] = start
    return e


def tag(units):
    return {"label": "x", "description": "y", "units": units}


def cik_json(cik, gaap, extra_taxonomies=None):
    facts = {"dei": {}, "us-gaap": gaap}
    facts.update(extra_taxonomies or {})
    return json.dumps({"cik": cik, "entityName": f"Company {cik}", "facts": facts})


def build(extra_members=None, members=None):
    d = tempfile.mkdtemp()
    gaap1 = {
        "ResearchAndDevelopmentExpense": tag({"USD": [fact("2021-12-31", "k1", start="2021-01-01")]}),                   # a and b
        "Revenues": tag({"USD": [fact("2021-12-31", "other-acc", start="2021-01-01")]}),                              # b only (another accession)
        "PaymentsToAcquirePropertyPlantAndEquipment": tag({"USD": [fact("2021-12-31", "k1", start="2021-10-01")]}),    # 91 days: not a year
        "PaymentsForSoftware": tag({"USD": [fact("2021-12-31", "k1", start="2020-12-25")]}),                          # 371 days: inside 350 to 380
        "PaymentsToAcquireProductiveAssets": tag({"USD": [fact("2021-12-31", "k1", form="10-Q", start="2021-01-01")]}),  # a only (form 10-Q)
        "Assets": tag({"USD": [fact("2021-12-31", "k1")]}),                                                           # instant: a and b
        "NetIncomeLoss": tag({"EUR": [fact("2021-12-31", "k1", start="2021-01-01")]}),                                # wrong unit
        "ResearchAndDevelopmentInProcess": tag({"USD": [fact("2021-12-31", "k1", start="2021-01-01")]}),              # not a counted tag, found by discovery
    }
    gaap2 = {"ResearchAndDevelopmentExpense": tag({"USD": [fact("2019-12-31", "old", start="2019-01-01")]}),
             "Assets": tag({"USD": [fact("2022-12-31", "k2", start="2022-01-01")]}),                                  # has a start: not an instant
             "Revenues": tag({"USD": [fact("2022-12-31", "k2", start="2022-01-02")]})}                                 # 363 days: ok
    members = members or {"CIK0000000001.json": cik_json(1, gaap1, {"ecd": {"ResearchAndDevelopmentOther": tag({"USD": []})}}),
                          "CIK0000000002.json": cik_json(2, gaap2), "CIK0000000004.json": cik_json(4, {})}
    members = {**members, **(extra_members or {})}
    zp = os.path.join(d, "companyfacts.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    rows = [("k1", 1, "10-K", "2022-03-01", "2021-12-31"), ("k2", 2, "10-K", "2023-03-01", "2022-12-31"), ("k3", 3, "10-K", "2024-03-01", "2023-12-31"),
            ("k4", 4, "10-K", "2022-03-01", "2021-12-31"), ("late", 9, "8-K", "2026-11-06", "2026-11-06")]
    f = pd.DataFrame([{"cik": c, "accession": a, "filing_date": dt, "form": fm, "items": "", "year": int(dt[:4]), "report_date": rd} for a, c, fm, dt, rd in rows])
    fp = os.path.join(d, "f.parquet")
    f.to_parquet(fp, index=False)
    ep = os.path.join(d, "e.parquet")
    pd.DataFrame({"cik": [1, 2, 3, 4, 9], "sic": ["7372", "2834", "3674", "6189", "7372"]}).to_parquet(ep, index=False)
    rp = os.path.join(d, "r.parquet")
    pd.DataFrame({"accession": ["k1", "k3"], "year": [2022, 2024]}).to_parquet(rp, index=False)
    return {"d": d, "zip": zp, "filings": fp, "entities": ep, "routed": rp}


def go(w, **kw):
    buf = io.StringIO()
    out = X.run(w["zip"], w["filings"], w["entities"], w["routed"], os.path.join(w["d"], "out", "coverage.parquet"), os.path.join(w["d"], "out", "cov.md"),
                log=lambda m: print(m, file=buf), every=0, **kw)
    return out, buf.getvalue()


def test_step0_prints_the_keys_and_stops_when_they_differ():
    w = build()
    (df, t, disc), log = go(w)
    for part in ("Step 0: 3 members", "top-level keys of CIK0000000001.json: ['cik', 'entityName', 'facts']", "keys of a duration fact entry", "start"):
        assert part in log, part
    bad = json.dumps({"cik": 1, "entityName": "x", "facts": {"us-gaap": {"Assets": tag({"USD": [{"end": "2021-12-31", "val": 1}]})}}})
    w2 = build(members={"CIK0000000001.json": bad})
    try:
        go(w2)
    except X.StopRun as e:
        assert "keys differ" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        X.run(os.path.join(w["d"], "nope.zip"), w["filings"], w["entities"], w["routed"], log=lambda m: None)
    except X.StopRun as e:
        assert "cannot be read" in str(e)
    else:
        raise AssertionError("must stop")


def test_join_a_by_accession_b_by_period_and_the_period_rules():
    w = build()
    (df, t, disc), _ = go(w)
    r = df.set_index("accession")
    k1 = r.loc["k1"]
    assert k1["a_ResearchAndDevelopmentExpense"] and k1["b_ResearchAndDevelopmentExpense"]
    assert not k1["a_Revenues"] and k1["b_Revenues"]                         # another accession: only the period join finds it
    assert not k1["a_PaymentsToAcquirePropertyPlantAndEquipment"] and not k1["b_PaymentsToAcquirePropertyPlantAndEquipment"]  # 91 days
    assert k1["a_PaymentsForSoftware"] and k1["b_PaymentsForSoftware"]       # 371 days is inside 350 to 380
    assert k1["a_PaymentsToAcquireProductiveAssets"] and not k1["b_PaymentsToAcquireProductiveAssets"]  # form 10-Q: a only
    assert k1["a_Assets"] and k1["b_Assets"]                                 # an instant at report_date
    assert not k1["a_NetIncomeLoss"] and not k1["b_NetIncomeLoss"]           # unit EUR
    k2 = r.loc["k2"]
    assert not k2["a_Assets"] and not k2["b_Assets"]                         # a duration fact is not a stock item
    assert k2["a_Revenues"] and k2["b_Revenues"]                             # 363 days
    assert not k2["a_ResearchAndDevelopmentExpense"] and not k2["b_ResearchAndDevelopmentExpense"]  # another period
    assert "k4" not in r.index                                               # SIC 6189 is not in the population
    assert X.days("2021-01-01", "2021-12-31") == 364


def test_duration_boundaries():
    g = {"Revenues": tag({"USD": [fact("2021-12-31", "kx", start=s) for s in ("2021-01-17", "2021-01-16", "2020-12-17", "2020-12-16")]})}
    # durations: 348, 349, 379 (end minus start 2020-12-17 is 379), 380 (2020-12-16)
    sets = X.tag_sets(g)["Revenues"]
    assert ("kx", "2021-12-31") in sets[0]
    only = lambda s: X.tag_sets({"Revenues": tag({"USD": [fact("2021-12-31", "kx", start=s)]})})["Revenues"][0]
    assert ("kx", "2021-12-31") not in only("2021-01-17") and ("kx", "2021-12-31") not in only("2021-01-16")   # 348 and 349 days
    assert X.days("2021-01-15", "2021-12-31") == 350 and ("kx", "2021-12-31") in only("2021-01-15")
    assert X.days("2020-12-16", "2021-12-31") == 380 and ("kx", "2021-12-31") in only("2020-12-16")
    assert X.days("2020-12-15", "2021-12-31") == 381 and ("kx", "2021-12-31") not in only("2020-12-15")


def test_groups_pairs_differences_and_the_missing_file_share():
    w = build()
    (df, t, disc), _ = go(w)
    d = X.with_groups(df).set_index("accession")
    assert d.loc["k1", ["a_any_R&D", "a_any_Capex", "a_any_Revenue", "a_any_Assets", "a_any_NetIncome"]].tolist() == [True, True, False, True, False]
    assert d.loc["k1", ["b_any_R&D", "b_any_Capex", "b_any_Revenue", "b_any_Assets", "b_any_NetIncome"]].tolist() == [True, True, True, True, False]
    assert not d.loc["k1", "a_rd_revenue"] and d.loc["k1", "b_rd_revenue"] and d.loc["k1", "a_capex_assets"] and d.loc["k1", "b_capex_assets"]
    assert not d.loc["k3", "has_file"] and not d.loc["k3", ["a_Assets", "b_Assets"]].any()    # no file: no values
    assert t["n"][(True, 2022)] == 1 and t["n"][(True, 2024)] == 1 and t["n"][(False, 2023)] == 1 and t["n"][(True, "all")] == 2 and t["n"][(False, "all")] == 1
    assert t["nofile"][(True, 2024)] == 100.0 and t["nofile"][(True, 2022)] == 0.0 and t["nofile"][(True, "all")] == 50.0 and t["nofile"][(False, 2023)] == 0.0
    assert t["diff"][(True, 2022)] == {"R&D": 0, "Capex": 0, "Revenue": 1, "Assets": 0, "NetIncome": 0, "any of the five": 1}
    assert t["diff"][(True, "all")]["any of the five"] == 1 and t["diff"][(False, 2023)]["any of the five"] == 0
    assert t["group"][(True, 2022, "b")]["b_any_Revenue"] == 100.0 and t["group"][(True, "all", "a")]["a_any_R&D"] == 50.0
    assert t["tag"][(True, "all", "a")]["a_Assets"] == 50.0 and t["tag"][(False, 2023, "b")]["b_Revenues"] == 100.0


def test_discovery_counts_ciks_across_taxonomies_and_ignores_unlisted_tags_in_coverage():
    w = build()
    (df, t, disc), _ = go(w)
    assert disc["us-gaap:ResearchAndDevelopmentExpense"] == 2 and disc["us-gaap:ResearchAndDevelopmentInProcess"] == 1 and disc["ecd:ResearchAndDevelopmentOther"] == 1
    assert disc.most_common(1)[0] == ("us-gaap:ResearchAndDevelopmentExpense", 2)
    assert "ResearchAndDevelopmentInProcess" not in X.ALL_TAGS and not [c for c in df.columns if c.endswith("ResearchAndDevelopmentInProcess")]


def test_nothing_is_unzipped_and_the_outputs_are_aggregates_only():
    w = build()
    before = sorted(os.listdir(w["d"]))
    (df, t, disc), log = go(w)
    assert sorted(os.listdir(w["d"])) == sorted(before + ["out"]) and sorted(os.listdir(os.path.join(w["d"], "out"))) == ["cov.md", "coverage.parquet"]
    saved = pd.read_parquet(os.path.join(w["d"], "out", "coverage.parquet"))
    assert len(saved) == 3 and not any(c in saved.columns for c in ("sentence", "text")) and saved.shape[1] < 40
    md = open(os.path.join(w["d"], "out", "cov.md")).read()
    for part in ("## Coverage (a) by accession", "## Coverage (b) by period", "## 10-Ks whose coverage differs between (a) and (b)", "## Discovery",
                 "company-specific (custom) tags", "350 to 380 days", "any R&D", "R&D and revenue", "capex and assets", "cik without file", "A)"):
        assert part in md, part
    assert "expected number is 29900" in md and "population: 3 operating-company 10-Ks" in log


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
