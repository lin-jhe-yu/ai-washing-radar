"""Tests for src/gap/gap_duckdb.py with synthetic data only (never touches data/, never estimates the main model).
Run from the repo root: python tests/test_gap_duckdb.py (or pytest)."""
import hashlib
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, "src/gap")
sys.path.insert(0, "src/analysis")
sys.path.insert(0, "tests")
import duckdb
import numpy as np
import pandas as pd

import build_company_year as B
import gap_duckdb as G
import main_test as MT
import test_gap_build as TGB


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def pandas_world():
    """The synthetic world of tests/test_gap_build.py with the company-year table built by the pandas script (the reference)."""
    w = TGB.world()
    B.run(w["routed"], w["zip"], w["filings"], w["entities"], w["pq"], w["md"], min_main=3, log=lambda m: None, every=0)
    w["md_duck"] = os.path.join(w["d"], "duck", "duckdb_check.md")
    return w


def go(w, expected=None, out=None, **kw):
    buf = io.StringIO()
    res = G.run(w["routed"], w["filings"], w["entities"], w["pq"], out or w["md_duck"], expected=expected, log=lambda m: print(m, file=buf), **kw)
    return res, buf.getvalue()


def test_average_ranks_with_ties_are_built_explicitly_and_match_pandas():
    rng = np.random.default_rng(4)
    n = 400
    t = pd.DataFrame({"accession": [f"a{i}" for i in range(n)], "filing_year": rng.choice([2022, 2023, 2024], n), "v": rng.integers(0, 12, n).astype(float)})
    con = duckdb.connect()
    con.register("t", t)
    got = con.execute(G.rank_pct_sql("t", "v")).df().merge(t, on="accession")
    for y, g in got.groupby("filing_year"):
        want = (g["v"].rank(method="average") - 1) / (len(g) - 1)
        assert np.allclose(g["rank_v"].to_numpy(), want.to_numpy(), atol=1e-12, rtol=0), y
    # the built-in rank() alone gives the lowest rank of a tie, so a percentile built from it differs when ties exist
    naive = con.execute("SELECT accession, (rank() OVER (PARTITION BY filing_year ORDER BY v) - 1) / (count(*) OVER (PARTITION BY filing_year) - 1) AS r FROM t").df().merge(got, on="accession")
    assert (np.abs(naive["r"] - naive["rank_v"]) > 1e-9).any()
    # a small hand-made table: values 1, 2, 2, 3 -> ranks 1, 2.5, 2.5, 4 -> (rank - 1) / 3
    h = pd.DataFrame({"accession": list("abcd"), "filing_year": 2022, "v": [1.0, 2.0, 2.0, 3.0]})
    con.register("h", h)
    r = con.execute(G.rank_pct_sql("h", "v")).df().set_index("accession")["rank_v"]
    assert np.allclose(r.loc[list("abcd")].to_numpy(), [0.0, 0.5, 0.5, 1.0])


def test_score_steps_agree_with_the_pandas_build_on_the_synthetic_world():
    w = pandas_world()
    (cmp_, counts, timing), log = go(w)
    assert cmp_["rows"] == 12 and cmp_["only in DuckDB"] == 0 and cmp_["only in the reference"] == 0
    for col, r in cmp_["columns"].items():
        assert r["rows differing"] == 0 and r["max abs difference"] <= 1e-9, (col, r)
    assert cmp_["columns"]["specificity"]["values compared"] == 5 and cmp_["columns"]["gap"]["values compared"] == 5          # the main population has 5 10-Ks
    ref = pd.read_parquet(w["pq"]).set_index("accession")
    con = duckdb.connect()
    G.build_scores(con, w["routed"], w["filings"], w["entities"], w["pq"])
    s = con.execute("SELECT * FROM scored").df().set_index("accession")
    assert set(s.index) == set(ref.index) and "k11" not in s.index                                                            # SIC 6189 is not in the population
    assert sorted(s.index[s["main_population"]]) == sorted(["k1", "k2", "k3", "k12", "k13"])
    p0_22 = 3 / 8                                                                                                             # the exclusions k4 to k9 and the non-AI k10 leave k1, k2, k3
    assert abs(s.loc["k1", "specificity"] - (1 + 2 * p0_22) / 3) < 1e-12 and abs(s.loc["k2", "specificity"] - (2 + 2 * p0_22) / 6) < 1e-12
    assert [s.loc[k, "rank_specificity"] for k in ("k1", "k2", "k3")] == [1.0, 0.5, 0.0] and [s.loc[k, "rank_rd_over_revenue"] for k in ("k1", "k2", "k3")] == [0.75, 0.75, 0.0]
    assert [s.loc[k, "gap"] for k in ("k1", "k2", "k3")] == [0.25, -0.25, 0.0]
    assert s.loc[["k4", "k5", "k6", "k7", "k8", "k9", "k10"], ["specificity", "rank_specificity", "gap"]].isna().all().all()  # no score outside the main population
    assert s.loc["k3", "rd_over_revenue"] == 0.0 and np.isnan(s.loc["k4", "rd_over_revenue"]) and np.isnan(s.loc["k5", "rd_over_revenue"])   # zero R&D allowed, negative R&D and zero revenue not
    assert s.loc["k10", "has_ai"] is False or not bool(s.loc["k10", "has_ai"])


def edge_world():
    d = tempfile.mkdtemp()
    rows = []
    def tenk(acc, cik, date): rows.append((cik, acc, date, "10-K", ""))
    for acc, cik, date in (("a", 1, "2022-03-01"), ("b", 2, "2022-03-01"), ("c", 3, "2022-03-01"), ("d", 4, "2022-03-01"), ("e", 5, "2022-03-01"),
                           ("f", 6, "2022-03-01"), ("g", 7, "2022-03-01"), ("h", 8, "2025-12-31"), ("i", 9, "2022-03-01"), ("j", 10, "2022-03-01")):
        tenk(acc, cik, date)
    ev = [(1, "ev_a", "2022-03-01", "8-K", "4.02"),           # on the filing date: not strictly after
          (2, "ev_b", "2023-03-01", "8-K", "4.02"),           # exactly at the window end: counted
          (3, "ev_c", "2023-03-02", "8-K", "4.02"),           # one day after the window end: not counted
          (4, "ev_d", "2022-06-01", "8-K", "4.02"), (5, "ev_d", "2022-06-01", "8-K", "4.02"),   # a joint 8-K lists both registrants: found for each
          (6, "ev_f", "2022-07-01", "8-K", "2.02, 4.02,9.01"),   # the item list is split on commas and trimmed
          (7, "ev_g", "2022-07-01", "8-K", "2.02,14.02"),         # 14.02 is not 4.02
          (8, "ev_h", "2026-01-15", "8-K", "4.02"),                # the 10-K's window is not complete
          (9, "ev_i", "2022-05-01", "NT 10-K", "4.02"),            # another form: not an Item 4.02 event
          (10, "ev_j", "2022-05-01", "10-K/A", "4.02"),
          (99, "late", "2026-11-06", "8-K", "2.02")]
    rows += ev
    f = pd.DataFrame([{"cik": c, "accession": a, "filing_date": dt, "form": fm, "items": it} for c, a, dt, fm, it in rows])
    fp = os.path.join(d, "f.parquet")
    f.to_parquet(fp, index=False)
    return d, fp


def test_event_rules_on_the_filing_date_the_window_end_co_registrants_and_forms():
    d, fp = edge_world()
    con = duckdb.connect()
    tenk = pd.DataFrame([("a", 1, "2022-03-01"), ("b", 2, "2022-03-01"), ("c", 3, "2022-03-01"), ("d", 4, "2022-03-01"), ("e", 5, "2022-03-01"), ("f", 6, "2022-03-01"),
                         ("g", 7, "2022-03-01"), ("h", 8, "2025-12-31"), ("i", 9, "2022-03-01"), ("j", 10, "2022-03-01"), ("k", 11, "2022-03-01")],
                        columns=["accession", "cik", "filing_date"])
    tenk["filing_year"] = tenk["filing_date"].str[:4].astype(int)
    tenk["main_population"] = tenk["accession"] != "k"                                                     # k is not in the main population
    con.register("scored", tenk)
    con.execute("CREATE TABLE scored2 AS SELECT * FROM scored")
    con.execute("DROP VIEW IF EXISTS scored")
    con.execute("ALTER TABLE scored2 RENAME TO scored")
    n = G.build_events(con, fp)
    got = con.execute("SELECT accession, event FROM test_pop ORDER BY accession").df().set_index("accession")["event"].to_dict()
    assert "h" not in got and "k" not in got and n == 9                                                    # the open window and the non-main 10-K are out
    assert [a for a, e in got.items() if e] == ["b", "d", "e", "f"], got
    assert not got["a"] and not got["c"] and not got["g"] and not got["i"] and not got["j"]
    c = G.event_counts(con)
    assert c["10-Ks"] == 9 and c["events"] == 4 and c["companies with an event"] == 4 and c["companies"] == 9 and c["by_year"] == {2022: (9, 4)}


def test_the_duckdb_indicator_equals_main_test_build_population_on_the_synthetic_world():
    w = pandas_world()
    con = duckdb.connect()
    G.build_scores(con, w["routed"], w["filings"], w["entities"], w["pq"])
    G.build_events(con, w["filings"])
    duck = con.execute("SELECT accession, event FROM test_pop").df().set_index("accession")["event"].astype(int)
    t, latest = MT.build_population(w["pq"], w["routed"], w["filings"], w["entities"])
    pand = t.set_index("accession")["event"]
    assert set(duck.index) == set(pand.index) and (duck.loc[pand.index] == pand).all()
    assert len(duck) == 3 and int(duck.sum()) == 1                                                         # k1, k2, k3 of 2022; the planted 4.02 of cik 1 follows k1


def test_a_difference_from_the_reference_or_the_registered_counts_stops_without_writing():
    w = pandas_world()
    try:
        go(w, expected=G.REGISTERED)                                                                       # the synthetic counts differ from the registered ones
    except G.StopRun as e:
        assert "difference from the registered outputs" in str(e) and "10-Ks:" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(w["md_duck"])
    ref = pd.read_parquet(w["pq"])
    bad = ref.copy()
    bad.loc[bad["accession"] == "k1", "gap"] += 1e-6
    bp = os.path.join(w["d"], "bad_reference.parquet")
    bad.to_parquet(bp, index=False)
    buf = io.StringIO()
    try:
        G.run(w["routed"], w["filings"], w["entities"], bp, w["md_duck"], expected=None, log=lambda m: print(m, file=buf))
    except G.StopRun as e:
        assert "gap: 1 rows differ" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(w["md_duck"])


def test_safeguards_no_overwrite_no_force_no_writing_of_the_table_and_no_text():
    w = pandas_world()
    before = sha(w["pq"])
    (cmp_, counts, timing), log = go(w)
    assert sha(w["pq"]) == before and os.path.exists(w["md_duck"])
    md = open(w["md_duck"]).read()
    for part in ("## Row-by-row comparison", "maximum absolute difference", "rows differing by more than 1e-9", "## Timing (one run each, n = 1)",
                 "not measured", "All compared columns agree", "specificity", "rank_rd_over_revenue", "gap"):
        assert part in md, part
    assert "SECRET" not in md + log
    try:
        go(w)
    except G.StopRun as e:
        assert "not overwritten" in str(e) and "no option to force" in str(e)
    else:
        raise AssertionError("must refuse")
    assert open(w["md_duck"]).read() == md
    assert G.main(["--force"]) == 1
    assert sorted(os.listdir(os.path.join(w["d"], "duck"))) == ["duckdb_check.md"]
    src = open("src/gap/gap_duckdb.py").read()
    assert "to_parquet" not in src and "COPY" not in src and "SELECT sentence" not in src and "text" not in [x.strip() for x in src.split(",")]  # no table written, no text column read


def test_a_missing_duckdb_stops_and_installs_nothing():
    sys.modules["duckdb"] = None
    try:
        try:
            G.connect()
        except G.StopRun as e:
            assert "duckdb is not installed" in str(e) and "nothing was installed" in str(e)
        else:
            raise AssertionError("must stop")
    finally:
        sys.modules["duckdb"] = duckdb


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
