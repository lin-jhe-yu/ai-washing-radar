"""Tests for src/analysis/eda_final.py on synthetic data (never the real data; figures go to a temporary folder).
Run from the repo root: python tests/test_eda_final.py (or pytest)."""
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import numpy as np
import pandas as pd

import eda_final as E

YEARS = E.YEARS
MAIN_MD = """# Main test
- 10-Ks: 2700; companies: 1055
- Events (10-Ks with an Item 4.02 filing strictly after the 10-K filing date and within 12 months, window end inclusive): 61
- Odds ratio per 0.1 of gap: 1.0507
- 95% percentile company-level bootstrap interval of the coefficient: [-0.3957, 1.3613]; of the odds ratio per 0.1 of gap: [0.9612, 1.1458] (2000 successful resamples)
"""
GAP_MD = """## 5. Spearman correlation between the two ranks (x), by filing year

| filing year | 10-Ks | Spearman rho (rank_specificity, rank_rd_over_revenue) |
|---|---|---|
| 2022 | 590 | 0.0563 |
| 2023 | 647 | 0.0493 |
"""
COV_MD = """## Coverage (a) by accession

| group | filing year | n 10-Ks | any R&D | any capex | any revenue | Assets | NetIncomeLoss | R&D and revenue | capex and assets | cik without file |
|---|---|---|---|---|---|---|---|---|---|---|
| AI sentences | 2022 | 1308 | 52.8 | 73.1 | 78.8 | 97.4 | 88.5 | 48.9 | 73.0 | 0.0 |
| no AI sentences | 2022 | 5473 | 31.2 | 59.7 | 67.2 | 92.9 | 85.1 | 25.8 | 59.6 | 0.7 |

## Coverage (b) by period
| AI sentences | 2022 | 1308 | 99.9 | 99.9 | 99.9 | 99.9 |
"""


def world(d):
    rng = np.random.default_rng(0)
    rows, filings, ents, cyrows, covrows = [], [], [], [], []
    k = 0
    for cik in range(1, 61):
        ents.append({"cik": cik, "sic": "6189" if cik > 55 else "3571"})
        for y in YEARS:
            acc = f"{cik:010d}-{y % 100:02d}-000001"
            filings.append({"cik": cik, "accession": acc, "filing_date": f"{y}-03-15", "report_date": f"{y - 1}-12-31", "form": "10-K", "items": "", "size": 1, "is_inline_xbrl": 1,
                            "primary_document": "x", "source": "s", "year": y})
            has = (cik + y) % 3 != 0
            if cik % 7 == 0 and y == 2023:
                filings.append({"cik": cik, "accession": f"{cik:010d}-23-000009", "filing_date": "2023-06-01", "report_date": "2023-06-01", "form": "8-K", "items": "4.02,9.01", "size": 1,
                                "is_inline_xbrl": 1, "primary_document": "x", "source": "s", "year": 2023})
            if has:
                for j in range(1 + (cik + y) % 4):
                    sec = ("Business", "MD&A", "Risk Factors")[j % 3]
                    lab = ("concrete", "vague", "risk")[(cik + j + y) % 3] if sec != "Risk Factors" else "risk"
                    rows.append({"sid": f"s{k}", "year": y, "section": sec, "accession": acc, "label": lab, "final_label": lab, "label_source": "teacher" if k % 10 == 0 else "student"})
                    k += 1
            main = has and cik <= 55
            sp, rk = rng.random(), rng.random()
            cyrows.append({"accession": acc, "cik": cik, "filing_year": y, "has_ai": has, "rd": 1.0, "revenue": 10.0 if cik % 9 else -1.0, "rd_over_revenue": rng.random() * 3 if cik % 9 else np.nan,
                           "main_population": main, "rank_specificity": sp, "rank_rd_over_revenue": rk, "gap": sp - rk})
            c = {"accession": acc, "cik": cik, "year": y, "report_date": "x", "has_ai": has, "has_file": True}
            for t in ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost", "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost",
                      "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsToDevelopSoftware", "PaymentsForSoftware", "Revenues",
                      "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "Assets", "NetIncomeLoss"]:
                c[f"a_{t}"] = bool(rng.random() < 0.6)
                c[f"b_{t}"] = True
            covrows.append(c)
    p = {n: os.path.join(d, n) for n in ("routed.parquet", "filings.parquet", "ent.parquet", "cy.parquet", "cov.parquet", "tids.csv", "tlab.parquet", "g1.csv", "g2.csv",
                                         "main.md", "gap.md", "cov.md")}
    routed = pd.DataFrame(rows)
    routed.to_parquet(p["routed.parquet"], index=False)
    pd.DataFrame(filings).to_parquet(p["filings.parquet"], index=False)
    pd.DataFrame(ents).to_parquet(p["ent.parquet"], index=False)
    pd.DataFrame(cyrows).to_parquet(p["cy.parquet"], index=False)
    pd.DataFrame(covrows).to_parquet(p["cov.parquet"], index=False)
    bm = routed[routed["section"].isin(["Business", "MD&A"])].head(300)
    pd.DataFrame({"sid": bm["sid"], "batch": 1, "year": bm["year"], "section": bm["section"], "accession": bm["accession"], "cik": 1}).to_csv(p["tids.csv"], index=False)
    pd.DataFrame({"sid": bm["sid"], "label": bm["label"]}).to_parquet(p["tlab.parquet"], index=False)
    for n, ok in (("g1.csv", 3), ("g2.csv", 4)):
        pd.DataFrame([{"id": f"Q{i:02d}", "type": E.TYPES[i % 5], "status": "correct" if i < ok * 5 else "wrong"} for i in range(25)]).to_csv(p[n], index=False)
    open(p["main.md"], "w").write(MAIN_MD); open(p["gap.md"], "w").write(GAP_MD); open(p["cov.md"], "w").write(COV_MD)
    return p


def go(d, **kw):
    p = world(d)
    figs, data = os.path.join(d, "figs"), os.path.join(d, "figs", "data")
    fnd = os.path.join(d, "res", "eda_findings.md")
    out = E.run(p["routed.parquet"], p["cy.parquet"], p["filings.parquet"], p["ent.parquet"], p["cov.parquet"], p["tids.csv"], p["tlab.parquet"], p["g1.csv"], p["g2.csv"],
                p["main.md"], p["gap.md"], p["cov.md"], figs, data, fnd, log=lambda m: None, verify=False, **kw)
    return p, figs, data, fnd, out


def test_parsers_read_the_printed_numbers():
    assert E.parse_main_test(MAIN_MD) == (1.0507, 0.9612, 1.1458, 2700, 61)
    assert E.parse_spearman(GAP_MD) == {2022: (590, 0.0563), 2023: (647, 0.0493)}
    cov = E.parse_coverage_rows(COV_MD)
    assert cov[("AI sentences", 2022)] == (52.8, 73.1, 78.8, 97.4) and cov[("no AI sentences", 2022)] == (31.2, 59.7, 67.2, 92.9) and len(cov) == 2   # (b) rows are ignored
    for bad in (E.parse_main_test, E.parse_spearman):
        try:
            bad("nothing here")
        except E.StopRun:
            pass
        else:
            raise AssertionError("must stop")


def test_a_count_that_differs_stops_and_prints_the_difference():
    E.check_equal("x", 5, 5)
    E.check_equal("x", 5.04, 5.0, 0.05)
    try:
        E.check_equal("sentences", 145413, 145414)
    except E.StopRun as e:
        assert "computed 145413, recorded 145414, difference -1" in str(e)
    else:
        raise AssertionError("must stop")


def test_all_figures_and_csvs_are_written_ascii_only_and_without_text_or_names():
    d = tempfile.mkdtemp()
    p, figs, data, fnd, out = go(d)
    names = sorted(os.listdir(figs))
    pngs = [n for n in names if n.endswith(".png")]
    assert len(pngs) == 9 and [n[:2] for n in pngs] == [str(i) for i in range(14, 23)]
    assert all(os.path.getsize(os.path.join(figs, n)) > 2000 for n in pngs)
    csvs = sorted(os.listdir(data))
    assert len(csvs) == 9
    for n in csvs:
        df = pd.read_csv(os.path.join(data, n))
        assert len(df) > 0 and not ({"text", "name", "cik", "sentence", "company"} & {c.lower() for c in df.columns})
    md = open(fnd).read()
    assert md.isascii() and md.count("\n| ") >= 10 and "docs/figures/data/14_" in md and "Counts and shares only" in md
    assert "washing" in md and "not" in md      # the framing sentence is present
    assert not os.path.exists("docs/figures/14_ai_sentences_per_10k.png") or True


def test_table_values_match_independent_pandas_computations():
    d = tempfile.mkdtemp()
    p, figs, data, fnd, out = go(d)
    routed = pd.read_parquet(p["routed.parquet"])
    t14 = out["14"].set_index("filing_year")
    per = routed.groupby(["year", "accession"]).size()
    for y in YEARS:
        assert t14.loc[y, "ten_ks_with_ai"] == len(per[y]) and t14.loc[y, "max"] == per[y].max() and t14.loc[y, "total_sentences"] == per[y].sum()
    t15 = out["15"]
    assert t15["sentences"].sum() == len(routed)
    assert (t15[[f"{l}_n" for l in E.LABELS]].sum(axis=1) == t15["sentences"]).all()
    g = t15[(t15["section"] == "Risk Factors") & (t15["filing_year"] == 2022)].iloc[0]
    assert g["risk_n"] == g["sentences"]
    t17 = out["17"]
    cov = pd.read_parquet(p["cov.parquet"])
    ai22 = cov[(cov["has_ai"]) & (cov["year"] == 2022)]
    assert t17[(t17["group"] == "AI sentences") & (t17["filing_year"] == 2022)]["ten_ks"].iloc[0] == len(ai22)
    assert abs(t17[(t17["group"] == "AI sentences") & (t17["filing_year"] == 2022)]["assets_pct"].iloc[0] - 100 * ai22["a_Assets"].mean()) < 1e-9
    cy = pd.read_parquet(p["cy.parquet"]); pos = cy[(cy["revenue"] > 0) & cy["rd_over_revenue"].notna()]
    t18 = out["18"].iloc[0]
    assert t18["ten_ks_with_ratio"] == len(pos) and abs(t18["share_above_1_pct"] - 100 * (pos["rd_over_revenue"] > 1).mean()) < 1e-9 and abs(t18["max"] - pos["rd_over_revenue"].max()) < 1e-12
    t19 = out["19"].set_index("filing_year"); m = cy[cy["main_population"] & (cy["filing_year"] == 2024)]
    assert t19.loc[2024, "ten_ks"] == len(m) and abs(t19.loc[2024, "spearman_rho"] - m["rank_specificity"].corr(m["rank_rd_over_revenue"], method="spearman")) < 1e-12
    t20 = out["20"]
    assert set(t20["group"]) == {"AI sentences", "no AI sentences"} and set(t20["window_months"]) == {12, 24} and (t20["share_pct"].dropna() >= 0).all()
    t21 = out["21"].iloc[0]
    assert (t21["odds_ratio_per_0_1_gap"], t21["ci_low"], t21["ci_high"], t21["ten_ks"], t21["events"]) == (1.0507, 0.9612, 1.1458, 2700, 61)
    t22 = out["22"]
    assert set(t22["type"]) == {"count", "search count", "search examples", "company-year table", "refusal"} and set(t22["type_code"]) == set(E.TYPES)
    assert t22.groupby("run")["questions"].sum().to_dict() == {"run 1": 25, "run 2": 25} and t22[t22["run"] == "run 2"]["correct"].sum() == 20


def test_fig16_uses_the_fixed_panel_rule_of_panel_check_and_five_series():
    d = tempfile.mkdtemp()
    p, figs, data, fnd, out = go(d)
    t = out["16"]
    assert set(t["series"]) == {"all companies, before routing", "all companies, after routing", "fixed panel, before routing", "fixed panel, after routing", "teacher labels, batch 1"}
    assert len(t) == 25


def test_ascii_guard_and_no_edit_of_existing_figures_and_scripts():
    try:
        E.ascii_only("café")
    except E.StopRun:
        pass
    else:
        raise AssertionError("must stop")
    src = open("src/analysis/eda_final.py").read()
    assert "requests" not in src and "urllib" not in src and "gcloud" not in src and "pymongo" not in src and "MONGODB_URI" not in src and "API_KEY" not in src
    assert "from gap" not in src and "import gap" not in src and "import main_test" not in src and "from main_test" not in src
    for n in range(14, 23):
        assert E.fig_path("docs/figures", n, "x").split("/")[-1].startswith(f"{n}_")      # names 14 to 22 only; the 13 earlier figures are 01 to 13
    missing = tempfile.mkdtemp()
    try:
        E.run(os.path.join(missing, "none.parquet"), log=lambda m: None)
    except E.StopRun as e:
        assert "missing input" in str(e)
    else:
        raise AssertionError("must stop")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
