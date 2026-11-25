"""Tests for src/gap/build_company_year.py with a small synthetic world (never touches data/, never unzips to disk).
Run from the repo root: python tests/test_gap_build.py (or pytest)."""
import hashlib
import io
import json
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, "src/gap")
import numpy as np
import pandas as pd

import build_company_year as B

S, E = "2021-01-01", "2021-12-31"
S3, E3 = "2022-01-01", "2022-12-31"


def fact(accn, val, start=S, end=E, filed="2022-03-01"):
    return {"start": start, "end": end, "val": val, "accn": accn, "fy": 2021, "fp": "FY", "form": "10-K", "filed": filed}


def tag(entries):
    return {"label": "x", "description": "y", "units": {"USD": entries}}


def member(gaap):
    return json.dumps({"cik": 0, "entityName": "x", "facts": {"us-gaap": gaap}})


RD, RD2 = "ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"
REV, REV2 = "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"

# accession: (cik, filing date, report date, sentences [(section, label)], R&D facts, revenue facts)
W = {
    "k1": (1, "2022-03-01", E, [("Business", "concrete")], {RD: 10}, {REV: 100, REV2: 999}),                     # n = 1; Revenues is the first revenue tag
    "k2": (2, "2022-03-01", E, [("MD&A", "concrete")] * 2 + [("MD&A", "vague")] * 2, {RD2: 10}, {REV: 100}),      # the second R&D tag; ties with k1 in R&D over revenue
    "k3": (3, "2022-03-01", E, [("Business", "vague")] * 3, {RD: 0}, {REV2: 50}),                                  # zero R&D; the second revenue tag
    "k4": (4, "2022-03-01", E, [("Business", "concrete"), ("Business", "vague")], {RD: -5}, {REV: 100}),            # negative R&D
    "k5": (5, "2022-03-01", E, [("Business", "concrete")], {RD: 3}, {REV: 0}),                                      # zero revenue
    "k6": (6, "2022-03-01", E, [("Business", "risk")], {RD: 3}, {REV: 100}),                                        # n = 0 but a Business AI sentence
    "k7": (7, "2022-03-01", E, [("Risk Factors", "concrete")], {RD: 3}, {REV: 100}),                                # n = 0, only Risk Factors
    "k8": (8, "2022-03-01", E, [("Business", "concrete")] * 3, {}, {REV: 100}),                                     # a 10-K with no R&D
    "k9": (9, "2022-03-01", E, [("Business", "concrete")], {RD: 5}, {}),                                            # no revenue
    "k10": (10, "2022-03-01", E, None, {RD: 5}, {REV: 100}),                                                        # not in the routed file: non-AI group
    "k11": (11, "2022-03-01", E, [("Business", "concrete")], {RD: 5}, {REV: 100}),                                  # SIC 6189
    "k12": (1, "2023-03-01", E3, [("Business", "concrete")], {RD: 20}, {REV: 100}),
    "k13": (2, "2023-03-01", E3, [("MD&A", "vague")], {RD: 5}, {REV: 100}),
}


def world():
    d = tempfile.mkdtemp()
    rows = []
    for a, (cik, fd, rd, sent, r, v) in W.items():
        rows.append({"cik": cik, "accession": a, "filing_date": fd, "report_date": rd, "form": "10-K", "items": "", "year": int(fd[:4])})
    rows += [{"cik": 1, "accession": "ev1", "filing_date": "2022-09-01", "report_date": "2022-09-01", "form": "8-K", "items": "4.02", "year": 2022},
             {"cik": 2, "accession": "ev2", "filing_date": "2022-09-01", "report_date": "2022-06-30", "form": "NT 10-K", "items": "", "year": 2022},
             {"cik": 3, "accession": "ev3", "filing_date": "2022-09-01", "report_date": "2021-12-31", "form": "10-K/A", "items": "", "year": 2022}]
    fp = os.path.join(d, "f.parquet")
    pd.DataFrame(rows).to_parquet(fp, index=False)
    ep = os.path.join(d, "e.parquet")
    pd.DataFrame({"cik": list(range(1, 12)), "sic": ["7372"] * 10 + ["6189"]}).to_parquet(ep, index=False)
    recs = [{"accession": a, "year": int(fd[:4]), "section": s, "final_label": lab, "sentence": "SECRET TEXT", "label": "x"}
            for a, (cik, fd, rd, sent, r, v) in W.items() if sent for s, lab in sent]
    rp = os.path.join(d, "r.parquet")
    pd.DataFrame(recs).to_parquet(rp, index=False)
    zp = os.path.join(d, "cf.zip")
    by_cik = {}
    for a, (cik, fd, rd, sent, r, v) in W.items():
        g = by_cik.setdefault(cik, {})
        start, end = (S, E) if rd == E else (S3, E3)
        for tg, val in r.items():
            g.setdefault(tg, tag([]))["units"]["USD"].append(fact(a, val, start, end))
        for tg, val in v.items():
            g.setdefault(tg, tag([]))["units"]["USD"].append(fact(a, val, start, end))
    by_cik[1].setdefault("Revenues", tag([]))["units"]["USD"].append(fact("other-accession", 777))   # another accession: join (b) would find it, (a) does not
    with zipfile.ZipFile(zp, "w") as z:
        for cik, g in by_cik.items():
            z.writestr(f"CIK{cik:010d}.json", member(g))
    return {"d": d, "routed": rp, "zip": zp, "filings": fp, "entities": ep, "pq": os.path.join(d, "gap", "cy.parquet"), "md": os.path.join(d, "gap.md")}


def go(w, min_main=3):
    buf = io.StringIO()
    out = B.run(w["routed"], w["zip"], w["filings"], w["entities"], w["pq"], w["md"], min_main=min_main, log=lambda m: print(m, file=buf), every=0)
    return out, buf.getvalue()


def test_edge_cases_exclusion_reasons_and_the_population():
    w = world()
    (out, t, info), log = go(w)
    r = t.set_index("accession")
    assert set(r.index) == {f"k{i}" for i in range(1, 14)} - {"k11"}                  # SIC 6189 is not in the population
    assert info["removed_6189"] == 1
    reason = r["reason"].to_dict()
    assert reason["k4"] == "R&D negative" and reason["k5"] == "revenue not positive" and reason["k6"] == B.REASONS[0] and reason["k7"] == B.REASONS[0]
    assert reason["k8"] == "no R&D value" and reason["k9"] == "no revenue value" and reason["k10"] == "non-AI group"
    assert sorted(k for k, v in reason.items() if v == "") == sorted(["k1", "k2", "k3", "k12", "k13"])
    assert r.loc[["k1", "k2", "k3", "k12", "k13"], "main_population"].all() and not r.loc[["k4", "k5", "k6", "k7", "k8", "k9", "k10"], "main_population"].any()
    ex = B.exclusion_table(t).set_index("filing year")
    e22 = ex.loc[2022]
    assert (e22["operating-company 10-Ks"], e22["non-AI group"], e22["AI group"], e22[B.REASONS[0]], e22["of which no Business or MD&A AI sentence at all"]) == (10, 1, 9, 2, 1)
    assert (e22["no R&D value"], e22["no revenue value"], e22["revenue not positive"], e22["R&D negative"], e22["main population"]) == (1, 1, 1, 1, 3)
    assert ex.loc["all", "main population"] == 5 and ex.loc[2023, "operating-company 10-Ks"] == 2


def test_values_tags_zero_rd_and_ratios():
    w = world()
    (out, t, info), _ = go(w)
    r = t.set_index("accession")
    assert (r.loc["k1", "rd"], r.loc["k1", "revenue"], r.loc["k1", "rd_tag"], r.loc["k1", "revenue_tag"]) == (10.0, 100.0, RD, REV)   # join (a): the 777 of another accession is ignored; the first revenue tag wins
    assert r.loc["k2", "rd_tag"] == RD2 and r.loc["k3", "revenue_tag"] == REV2
    assert r.loc["k3", "rd"] == 0.0 and r.loc["k3", "rd_over_revenue"] == 0.0 and r.loc["k3", "main_population"]                # zero R&D is allowed
    assert np.isnan(r.loc["k4", "rd_over_revenue"]) and np.isnan(r.loc["k5", "rd_over_revenue"]) and np.isnan(r.loc["k5", "log_revenue"]) and np.isnan(r.loc["k8", "rd"])
    assert abs(r.loc["k1", "log_revenue"] - np.log(100)) < 1e-12 and r.loc["k1", "rd_over_revenue"] == r.loc["k2", "rd_over_revenue"] == 0.1
    assert r.loc["k10", "rd_over_revenue"] == 0.05 and not r.loc["k10", "main_population"]                                      # computed for the non-AI group, never in the main population
    assert r.loc["k1", "fiscal_period_end"] == E and r.loc["k12", "fiscal_period_end"] == E3 and r.loc["k12", "filing_year"] == 2023


def test_p0_specificity_ties_ranks_gap_and_spearman_by_hand():
    w = world()
    (out, t, info), log = go(w)
    r = t.set_index("accession")
    assert (r.loc["k1", "c"], r.loc["k1", "n"], r.loc["k2", "c"], r.loc["k2", "n"], r.loc["k3", "c"], r.loc["k3", "n"]) == (1, 1, 2, 4, 0, 3)    # a company with n = 1
    p0_22 = 3 / 8
    assert abs(r.loc["k1", "specificity"] - (1 + 2 * p0_22) / 3) < 1e-12 and abs(r.loc["k2", "specificity"] - (2 + 2 * p0_22) / 6) < 1e-12
    assert abs(r.loc["k3", "specificity"] - 2 * p0_22 / 5) < 1e-12
    assert [r.loc[k, "rank_specificity"] for k in ("k1", "k2", "k3")] == [1.0, 0.5, 0.0]
    assert [r.loc[k, "rank_rd_over_revenue"] for k in ("k1", "k2", "k3")] == [0.75, 0.75, 0.0]                  # a tie takes the mean rank
    assert [r.loc[k, "gap"] for k in ("k1", "k2", "k3")] == [0.25, -0.25, 0.0]
    assert abs(r.loc["k12", "specificity"] - (1 + 2 * 0.5) / 3) < 1e-12 and abs(r.loc["k13", "specificity"] - (0 + 2 * 0.5) / 3) < 1e-12   # p0 of 2023 is 1 / 2
    assert [r.loc[k, "rank_specificity"] for k in ("k12", "k13")] == [1.0, 0.0] and r.loc["k12", "gap"] == 0.0
    assert r.loc[["k4", "k5", "k6", "k10"], ["specificity", "rank_specificity", "gap"]].isna().all().all()    # no score outside the main population
    sp = B.spearman_table(t).set_index("filing year")
    assert abs(sp.loc[2022, "Spearman rho (rank_specificity, rank_rd_over_revenue)"] - 1.5 / np.sqrt(2 * 1.5)) < 1e-12
    q = B.quantile_table(t, "gap").set_index("filing year")
    assert q.loc[2022, "min"] == -0.25 and q.loc[2022, "50%"] == 0.0 and q.loc[2022, "max"] == 0.25 and q.loc[2022, "10-Ks"] == 3
    ns = B.n_share_table(t).set_index("filing year")
    assert (ns.loc[2022, "n = 1"], ns.loc[2022, "n = 2"], ns.loc[2022, "n = 3 to 4"], ns.loc[2022, "n = 5 or more"]) == (1, 0, 2, 0)


def test_the_registered_stops_and_nothing_is_written_when_one_triggers():
    w = world()
    try:
        go(w, min_main=2000)
    except B.StopRun as e:
        assert "under 2000" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(w["pq"]) and not os.path.exists(w["md"])
    pop, _ = B.load_population(w["filings"], w["entities"])
    t = pd.DataFrame({"accession": ["a", "b"], "main_population": [True, True], "rank_specificity": [0.0, 1.2], "rank_rd_over_revenue": [0.0, 1.0]})
    try:
        B.checks(t, 2)
    except B.StopRun as e:
        assert "outside [0, 1]" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        B.checks(pd.DataFrame({"accession": ["a", "a"], "main_population": [True, True], "rank_specificity": [0.0, 1.0], "rank_rd_over_revenue": [0.0, 1.0]}), 2)
    except B.StopRun as e:
        assert "twice" in str(e)
    else:
        raise AssertionError("must stop")
    assert pop["accession"].is_unique


def test_no_outcome_rows_and_no_sentence_text_are_read_and_no_event_column_exists():
    w = world()
    calls = []
    orig = pd.read_parquet

    def spy(path, *a, **k):
        res = orig(path, *a, **k)
        calls.append((os.path.basename(path), k.get("columns"), k.get("filters"), None if "form" not in res.columns else set(res["form"])))
        return res

    pd.read_parquet = spy
    try:
        (out, t, info), log = go(w)
    finally:
        pd.read_parquet = orig
    fil = [c for c in calls if c[0] == "f.parquet"]
    assert len(fil) == 1 and fil[0][2] == [("form", "==", "10-K")] and fil[0][3] == {"10-K"}                   # only 10-K rows ever reached memory
    rou = [c for c in calls if c[0] == "r.parquet"]
    assert len(rou) == 1 and rou[0][1] == ["accession", "section", "final_label"]
    assert list(out.columns) == B.COLUMNS and not [c for c in out.columns if "event" in c.lower() or "4.02" in c or "nt_" in c.lower()]
    saved = pd.read_parquet(w["pq"])
    assert list(saved.columns) == B.COLUMNS and len(saved) == 12 and saved["accession"].is_unique
    md = open(w["md"]).read()
    assert "SECRET" not in md + log and "4.02" not in md.replace("Item 4.02, NT 10-K and 10-K/A rows were not read", "")


def test_report_has_all_six_parts_and_the_sha256_of_the_file():
    w = world()
    (out, t, info), log = go(w)
    md = open(w["md"]).read()
    for part in ("## 1. Population and exclusions", "## 2. p0", "## 3. Quantiles", "specificity:", "rd_over_revenue:", "gap:", "## 4. Share of 10-Ks by n",
                 "## 5. Spearman correlation", "## 6. File"):
        assert part in md, part
    sha = hashlib.sha256(open(w["pq"], "rb").read()).hexdigest()
    assert f"sha256 of data/gap/company_year.parquet: {sha}" in md
    assert "p0" in md and "0.3750" in md                                                                          # p0 of 2022 = 3 / 8


def test_pick_takes_the_latest_filed_fact_and_flags_ambiguity():
    g = {RD: tag([fact("k", 1, filed="2022-03-01"), fact("k", 2, filed="2022-05-01")]), REV: tag([fact("k", 7, filed="2022-03-01"), fact("k", 7, filed="2022-04-01")])}
    assert B.pick(g, "R&D", "k", E) == (RD, 2.0, True)                      # two values: the latest filed, flagged
    assert B.pick(g, "Revenue", "k", E) == (REV, 7.0, False)                # the same value twice: not ambiguous
    assert B.pick(g, "R&D", "other", E)[1] != B.pick(g, "R&D", "other", E)[1]  # no fact for another accession (NaN)
    short = {RD: tag([fact("k", 5, start="2021-10-01")])}                  # a quarter is not a year
    assert B.pick(short, "R&D", "k", E)[0] is None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
