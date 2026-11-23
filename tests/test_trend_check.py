"""Tests for src/analysis/trend_check.py with small synthetic tables only (never touches data/).
Run from the repo root: python tests/test_trend_check.py (or pytest)."""
import io
import math
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import panel_check as PC
import test_panel_check as TPC
import trend_check as T

Y2 = (2022, 2026)


def m_example():
    rows = []
    add = lambda y, sec, t, s: rows.append({"year": y, "section": sec, "teacher": t, "student": s})
    for t, s in (("concrete", "concrete"), ("concrete", "vague"), ("vague", "vague"), ("risk", "risk")):
        add(2022, "Business", t, s)
    add(2022, "MD&A", "vague", "vague")
    add(2022, "MD&A", "vague", "vague")
    for t, s in (("concrete", "concrete"), ("vague", "vague"), ("vague", "vague"), ("vague", "vague")):
        add(2026, "Business", t, s)
    add(2026, "MD&A", "concrete", "concrete")
    add(2026, "MD&A", "concrete", "vague")
    return pd.DataFrame(rows)


def test_part1_shares_intervals_and_the_change_on_a_hand_made_example():
    r = T.part1(m_example(), years=Y2)
    t = r["table"].set_index(["year", "section"])
    both22, both26 = t.loc[(2022, "Business + MD&A")], t.loc[(2026, "Business + MD&A")]
    assert (both22["sentences"], both22["teacher concrete"], both22["teacher vague"]) == (6, 2, 3) and abs(both22["teacher share"] - 40.0) < 1e-9
    assert (both26["teacher concrete"], both26["teacher vague"]) == (3, 3) and abs(both26["teacher share"] - 50.0) < 1e-9
    assert abs(both22["student share"] - 20.0) < 1e-9 and abs(both26["student share"] - 100 * 2 / 6) < 1e-9
    assert abs(t.loc[(2022, "Business"), "teacher share"] - 100 * 2 / 3) < 1e-9 and t.loc[(2022, "MD&A"), "teacher concrete"] == 0
    lo, hi = T.wilson(2, 5)
    assert abs(both22["teacher low"] - 100 * lo) < 1e-9 and abs(both22["teacher high"] - 100 * hi) < 1e-9
    assert abs(r["change"]["teacher"][0] - 10.0) < 1e-9 and abs(r["change"]["student"][0] - (100 * 2 / 6 - 20.0)) < 1e-9
    # Newcombe interval against its formula
    (c1, n1, c0, n0) = (3, 6, 2, 5)
    l1, u1 = T.wilson(c1, n1)
    l0, u0 = T.wilson(c0, n0)
    d = c1 / n1 - c0 / n0
    assert abs(r["change"]["teacher"][1] - 100 * (d - math.sqrt((c1 / n1 - l1) ** 2 + (u0 - c0 / n0) ** 2))) < 1e-9
    assert abs(r["change"]["teacher"][2] - 100 * (d + math.sqrt((u1 - c1 / n1) ** 2 + (c0 / n0 - l0) ** 2))) < 1e-9
    assert abs(r["agreement"] - 10 / 12) < 1e-9 and r["n"] == 12


def batch1_files(n_per_year=3, invalid=0):
    d = tempfile.mkdtemp()
    ids, teach, stud = [], [], []
    k = 0
    for y in T.YEARS:
        for sec in ("Business", "MD&A", "Risk Factors"):
            for _ in range(n_per_year):
                k += 1
                ids.append({"sid": f"s{k}", "batch": 1, "year": y, "section": sec, "accession": f"a{k}", "cik": 1})
                teach.append({"sid": f"s{k}", "label": ("concrete", "vague", "risk")[k % 3]})
                stud.append({"sid": f"s{k}", "label": ("vague", "concrete", "risk")[k % 3]})
    for j in range(invalid):
        teach[j]["label"] = "invalid"
    ip, tp, sp = os.path.join(d, "ids.csv"), os.path.join(d, "t.parquet"), os.path.join(d, "s.parquet")
    pd.DataFrame(ids).to_csv(ip, index=False)
    pd.DataFrame(teach).to_parquet(tp, index=False)
    pd.DataFrame(stud).to_parquet(sp, index=False)
    return d, ip, tp, sp


def test_load_batch1_filters_counts_invalid_and_stops_on_thin_years():
    d, ip, tp, sp = batch1_files(n_per_year=3, invalid=2)
    m, n_invalid = T.load_batch1(ip, tp, sp, min_year_n=1)
    assert set(m["section"]) == {"Business", "MD&A"} and n_invalid == 2 and len(m) == 5 * 6 - 2
    try:
        T.load_batch1(ip, tp, sp)  # the default minimum is 100 per year
    except T.StopRun as e:
        assert "fewer than 100" in str(e) and "2022: 4" in str(e) and "2026: 6" in str(e)
    else:
        raise AssertionError("must stop")
    d2, ip2, tp2, sp2 = batch1_files()
    pd.read_parquet(tp2).iloc[:-4].to_parquet(tp2, index=False)
    try:
        T.load_batch1(ip2, tp2, sp2, min_year_n=1)
    except T.StopRun as e:
        assert "lack a teacher label" in str(e)
    else:
        raise AssertionError("must stop")


def test_company_weighted_means_exclude_companies_without_a_share():
    c4 = np.zeros((3, 2, 4))
    c4[0, 0] = [2, 1, 2, 1]      # company 0, first year: 2/3 before and after
    c4[1, 0] = [0, 2, 1, 1]      # company 1: 0 before, 0.5 after
    c4[2, 0] = [0, 0, 0, 0]      # company 2 has no concrete or vague sentence that year
    c4[:, 1] = [[1, 1, 0, 2], [2, 1, 2, 1], [3, 0, 3, 0]]
    sh = T.company_shares(c4)
    assert np.isnan(sh[2, 0]).all()
    means, n = T.weighted_means(sh)
    assert list(n[0]) == [2, 2] and list(n[1]) == [3, 3]
    assert abs(means[0, 0] - 100 * (2 / 3 + 0) / 2) < 1e-9 and abs(means[0, 1] - 100 * (2 / 3 + 0.5) / 2) < 1e-9
    assert abs(means[1, 0] - 100 * (0.5 + 2 / 3 + 1) / 3) < 1e-9
    w = np.array([2, 0, 1])  # a bootstrap draw: company 0 twice, company 1 never, company 2 once
    m2, _ = T.weighted_means(sh, w)
    assert abs(m2[1, 0] - 100 * (2 * 0.5 + 1 * 1.0) / 3) < 1e-9 and abs(m2[0, 0] - 100 * 2 * (2 / 3) / 2) < 1e-9


def test_part2_hand_example_and_a_reproducible_company_level_bootstrap():
    f = TPC.files()
    df, _ = PC.load(f["routed"], f["filings"], f["entities"])
    r = T.part2(df, min_panel=2, n_boot=200)
    assert r["panel"] == [1, 2]
    assert abs(r["means"][0, 0] - 100 / 3) < 1e-9 and abs(r["means"][4, 0] - 100 * (0.5 + 2 / 3) / 2) < 1e-9
    assert abs(r["means"][0, 1] - 100 * (2 / 3 + 0.5) / 2) < 1e-9 and abs(r["means"][4, 1] - 100 / 3) < 1e-9
    assert abs(r["boot"]["before"][0] - 25.0) < 1e-9 and abs(r["boot"]["after"][0] + 25.0) < 1e-9
    assert abs(r["pooled"].loc[2022, "before share"] - 40.0) < 1e-9 and r["sentences_per_company_median"][2022] == 3.0
    again = T.part2(df, min_panel=2, n_boot=200)
    assert again["boot"] == r["boot"]
    # brute force check of the interval on a larger random panel with some undefined shares
    rng = np.random.default_rng(7)
    n = 30
    c4 = rng.integers(0, 5, (n, 5, 4)).astype(float)
    sh = T.company_shares(c4)
    got = T.bootstrap_change(sh, n_boot=200, seed=0)
    rr = np.random.default_rng(0)
    w = rr.multinomial(n, np.full(n, 1.0 / n), size=200)
    d = []
    for row in w:
        mm, _ = T.weighted_means(sh, row)
        d.append(mm[4] - mm[0])
    d = np.array(d)
    assert abs(got["before"][1] - np.nanpercentile(d[:, 0], 2.5)) < 1e-9 and abs(got["after"][2] - np.nanpercentile(d[:, 1], 97.5)) < 1e-9
    assert abs(got["before"][0] - (T.weighted_means(sh)[0][4, 0] - T.weighted_means(sh)[0][0, 0])) < 1e-9
    same = np.tile(sh[:1], (20, 1, 1))  # identical companies: every resample equals the sample
    z = T.bootstrap_change(same, n_boot=50)
    assert abs(z["before"][1] - z["before"][0]) < 1e-9 and abs(z["before"][2] - z["before"][0]) < 1e-9
    try:
        T.part2(df)  # the default minimum is 100 companies
    except T.StopRun as e:
        assert "2 companies, under 100" in str(e)
    else:
        raise AssertionError("must stop")


def make_run_inputs():
    f = TPC.files()
    d, ip, tp, sp = batch1_files(n_per_year=150)
    return f, ip, tp, sp


def test_the_section_goes_after_the_panel_section_and_reruns_replace_only_itself():
    f, ip, tp, sp = make_run_inputs()
    md = os.path.join(f["d"], "r.md")
    above = "# Student routing\n\ntext\n\n## Post-routing summary\n\nrows\n"
    open(md, "w").write(above)
    PC.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: None)
    buf = io.StringIO()
    T.run(ip, tp, sp, f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: print(m, file=buf))
    first = open(md).read()
    assert first.index(PC.HEADING) < first.index(T.HEADING) and first.count(T.HEADING) == 1 and first.startswith(above.rstrip("\n"))
    T.run(ip, tp, sp, f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: None)
    assert open(md).read() == first
    PC.run(f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: None)  # the panel section is rewritten
    assert open(md).read() == first  # and ours, which follows it, stays
    assert "appended to:" in buf.getvalue()


def test_output_has_the_required_parts_and_no_sentence_text():
    f, ip, tp, sp = make_run_inputs()
    md = os.path.join(f["d"], "r.md")
    buf = io.StringIO()
    T.run(ip, tp, sp, f["routed"], f["filings"], f["entities"], md, min_panel=2, n_boot=100, log=lambda m: print(m, file=buf))
    text = open(md).read() + buf.getvalue()
    assert "secret" not in text
    for part in ("### Part 1.", "### Part 2.", "IN-SAMPLE", "Wilson", "Newcombe", "Business + MD&A", "teacher interval", "student interval",
                 "company-weighted before", "company-weighted after", "pooled before", "company-level bootstrap", "2,000 resamples", "seed 0",
                 "left out of that year's mean"):
        assert part in text, part


def test_the_other_scripts_are_not_changed_or_imported_for_writing():
    src = open("src/analysis/trend_check.py").read()
    assert "student_route_summary" not in src.replace("student_routing.md", "") and "import student_route" not in src
    assert src.count("import panel_check as PC") == 1  # panel_check is only used for its functions, never edited


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
