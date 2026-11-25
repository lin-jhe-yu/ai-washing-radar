"""Tests for src/gap/main_test.py with synthetic data only, plus one regression test of the event functions on the real filings table
(the 12-month figures already recorded for the AI group; no gap is involved). main_test.py itself is never run on real outcomes here.
Run from the repo root: python tests/test_gap_main_test.py (or pytest)."""
import hashlib
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/gap")
sys.path.insert(0, "src/analysis")
import numpy as np
import pandas as pd

import event_counts as EC
import main_test as MT


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def world(n=3000, beta=1.5, intercept=-2.6, seed=1):
    """Synthetic 10-Ks (one per company, filed 2022 to 2024) with planted Item 4.02 events, plus edge-case 10-Ks."""
    rng = np.random.default_rng(seed)
    d = tempfile.mkdtemp()
    years = rng.choice([2022, 2023, 2024, 2025], n)
    gap = rng.uniform(-1, 1, n)
    logrev = rng.normal(18, 1.5, n)
    lin = intercept + beta * gap + 0.2 * (years == 2023) - 0.1 * (years == 2024) + 0.1 * (logrev - 18)
    y = rng.random(n) < 1 / (1 + np.exp(-lin))
    filings, table = [], []
    for i in range(n):
        cik, acc, date = 1000 + i, f"k{i}", f"{years[i]}-03-01"
        filings.append((cik, acc, date, "10-K", ""))
        table.append((acc, cik, int(years[i]), True, gap[i], logrev[i]))
        if y[i]:
            filings.append((cik, f"ev{i}", f"{years[i]}-09-01", "8-K", "2.02,4.02"))
    extra = {  # accession: (ciks of the 10-K, filing date, event rows (cik, date) of the 8-K or None)
        "inc": ([7000], "2025-12-31", [(7000, "2026-02-01")]),                      # window open: not in the test population
        "comp": ([7001], "2025-10-01", [(7001, "2026-01-01")]),                     # complete window ending 2026-10-01, with an event
        "y26": ([7002], "2026-01-15", [(7002, "2026-03-01")]),                      # filing year 2026: not a test year
        "coreg": ([5000, 5001], "2022-03-01", [(5001, "2022-08-01"), (5000, "2022-08-01")]),   # a joint 8-K lists both registrants; found for cik 5000
        "coreg2": ([6000, 6001], "2022-03-01", [(6001, "2022-08-01")]),             # the event row exists only for cik 6001: the 10-K's cik is 6000
    }
    for acc, (ciks, date, evs) in extra.items():
        for c in ciks:
            filings.append((c, acc, date, "10-K", ""))
        for j, (c, edate) in enumerate(evs):
            filings.append((c, f"e_{acc}", edate, "8-K", "4.02"))
        table.append((acc, min(ciks), int(date[:4]), True, 0.1, 18.0))
    filings.append((99999, "late", "2026-11-06", "8-K", "2.02"))
    f = pd.DataFrame([{"cik": c, "accession": a, "filing_date": dt, "form": fm, "items": it, "year": int(dt[:4]), "report_date": dt} for c, a, dt, fm, it in filings])
    fp = os.path.join(d, "f.parquet")
    f.to_parquet(fp, index=False)
    ep = os.path.join(d, "e.parquet")
    pd.DataFrame({"cik": sorted(set(f["cik"])), "sic": "7372"}).to_parquet(ep, index=False)
    accs = [t[0] for t in table]
    rp = os.path.join(d, "r.parquet")
    pd.DataFrame({"accession": accs, "year": [t[2] for t in table]}).to_parquet(rp, index=False)
    tp = os.path.join(d, "company_year.parquet")
    pd.DataFrame(table, columns=["accession", "cik", "filing_year", "main_population", "gap", "log_revenue"]).to_parquet(tp, index=False)
    return {"d": d, "table": tp, "routed": rp, "filings": fp, "entities": ep, "md": os.path.join(d, "out", "gap_main_test.md"), "planted": int(y.sum()), "n": n,
            "years": years, "y": y}


def go(w, counts_only=False, n_boot=60, expected=None):
    buf = io.StringIO()
    out = MT.run(counts_only, w["table"], w["routed"], w["filings"], w["entities"], w["md"], expected_sha=expected or sha(w["table"]), n_boot=n_boot,
                 log=lambda m: print(m, file=buf))
    return out, buf.getvalue()


def test_a_known_coefficient_is_recovered():
    rng = np.random.default_rng(3)
    n = 40000
    t = pd.DataFrame({"gap": rng.uniform(-1, 1, n), "filing_year": rng.choice([2022, 2023, 2024, 2025], n), "log_revenue": rng.normal(18, 1.5, n)})
    lin = -3 + 0.8 * t["gap"] + 0.3 * (t["filing_year"] == 2023) - 0.2 * (t["filing_year"] == 2025) + 0.15 * (t["log_revenue"] - 18)
    t["event"] = (rng.random(n) < 1 / (1 + np.exp(-lin))).astype(int)
    X = MT.design(t)
    assert list(X.columns) == ["const", "gap", "year_2023", "year_2024", "year_2025", "log_revenue"]      # 2022 is the base
    b = MT.fit_logit(X, t["event"])
    assert abs(b[1] - 0.8) < 0.12 and abs(b[2] - 0.3) < 0.15 and abs(b[4] + 0.2) < 0.15 and abs(b[5] - 0.15) < 0.05, b


def test_failed_fits_and_resamples_are_dropped_counted_and_flagged():
    rng = np.random.default_rng(0)
    x = rng.normal(size=200)
    assert MT.fit_logit(np.column_stack([np.ones(200), x]), (x > 0).astype(int)) is None                      # perfect separation
    assert MT.fit_logit(np.column_stack([np.ones(200), x]), np.zeros(200)) is None                           # no event
    assert MT.fit_logit(np.column_stack([np.ones(200), x]), np.ones(200)) is None                            # no non-event
    assert MT.fit_logit(np.column_stack([np.ones(200), x, x]), (rng.random(200) < .3).astype(int)) is None  # rank-deficient design
    # 30 companies, only two with an event: many resamples contain no event company
    t = pd.DataFrame({"cik": np.repeat(np.arange(30), 4), "gap": rng.uniform(-1, 1, 120), "filing_year": 2022, "log_revenue": rng.normal(18, 1, 120)})
    t["event"] = 0
    t.loc[t["cik"].isin([3, 17]), "event"] = [1, 0, 1, 0, 0, 1, 0, 0]
    X = MT.design(t).drop(columns=[])
    coefs, failed = MT.bootstrap(t, X, n_boot=400, seed=0)
    assert failed > 0 and len(coefs) + failed == 400 and np.isfinite(coefs).all()
    again = MT.bootstrap(t, X, n_boot=400, seed=0)
    assert again[1] == failed and np.array_equal(again[0], coefs)                                            # seed 0: reproducible
    est = MT.fit_logit(X, t["event"])
    c = {"10-Ks": 120, "events": 3, "companies": 30, "companies with an event": 2, "by_year": t.groupby("filing_year").agg(tenks=("event", "size"), events=("event", "sum"))}
    rep = MT.build_report(c, est, {"coefs": coefs, "failed": failed, "n": 400}, pd.Timestamp("2026-11-06"))
    assert "FLAG: above 5%" in rep and f"{failed} of 400" in rep
    rep2 = MT.build_report(c, est, {"coefs": coefs, "failed": 4, "n": 400}, pd.Timestamp("2026-11-06"))
    assert "FLAG" not in rep2


def test_incomplete_windows_other_years_and_coregistrants_in_the_test_population():
    w = world()
    t, latest = MT.build_population(w["table"], w["routed"], w["filings"], w["entities"])
    acc = set(t["accession"])
    assert "inc" not in acc and "y26" not in acc and "comp" in acc                  # open window and year 2026 are out; a complete 2025 window is in
    ev = t.set_index("accession")["event"]
    assert ev["comp"] == 1 and ev["coreg"] == 1 and ev["coreg2"] == 0               # the co-registrant rule of event_counts: the 10-K's cik is its smallest cik
    assert str(latest.date()) == "2026-11-06"
    assert len(t) == w["n"] + 3 and int(ev.drop(["comp", "coreg", "coreg2"]).sum()) == w["planted"]    # every planted event is found, none is invented
    c = MT.counts(t)
    assert c["events"] == w["planted"] + 2 and c["companies with an event"] == w["planted"] + 2 and c["10-Ks"] == w["n"] + 3


def test_counts_are_printed_before_any_model_and_counts_only_writes_nothing():
    w = world()
    out, log = go(w, counts_only=True)
    assert log.startswith("test population:") and f"{w['planted'] + 2} events" in log and "counts only: nothing was estimated and nothing was written" in log
    assert not os.path.exists(w["md"]) and not os.path.exists(os.path.dirname(w["md"]))
    sys.modules["statsmodels.api"] = None                                           # a missing statsmodels does not matter for the counts
    try:
        go(w, counts_only=True)
    finally:
        del sys.modules["statsmodels.api"]
    os.makedirs(os.path.dirname(w["md"]))
    open(w["md"], "w").write("existing")
    go(w, counts_only=True)                                                          # no output is produced, so an existing file does not matter
    assert open(w["md"]).read() == "existing"


def test_stops_below_30_events_after_printing_the_counts():
    w = world(n=300, intercept=-5.5, beta=0.0)
    assert w["planted"] + 2 < 30
    buf = io.StringIO()
    try:
        MT.run(False, w["table"], w["routed"], w["filings"], w["entities"], w["md"], expected_sha=sha(w["table"]), log=lambda m: print(m, file=buf))
    except MT.StopRun as e:
        assert "fewer than 30" in str(e) and "the owner decides" in str(e)
    else:
        raise AssertionError("must stop")
    assert buf.getvalue().startswith("test population:") and not os.path.exists(w["md"])


def test_a_hash_mismatch_stops_first_and_an_existing_output_is_refused_untouched():
    w = world(n=400)
    try:
        MT.run(False, w["table"], os.path.join(w["d"], "no_routed.parquet"), os.path.join(w["d"], "no_filings.parquet"), w["entities"], w["md"], log=lambda m: None)  # the registered sha256
    except MT.StopRun as e:
        assert "not the registered" in str(e) and MT.EXPECTED_SHA256 in str(e)       # stops before it looks at any other file
    else:
        raise AssertionError("must stop")
    os.makedirs(os.path.dirname(w["md"]))
    open(w["md"], "w").write("previous run")
    try:
        go(w)
    except MT.StopRun as e:
        assert "has no option to run it again" in str(e)
    else:
        raise AssertionError("must refuse")
    assert open(w["md"]).read() == "previous run"
    try:
        MT.main(["--force"])
    except SystemExit as e:
        assert e.code == 2                                                           # there is no --force option
    else:
        raise AssertionError("no such option")


def test_a_full_run_on_synthetic_data_reports_the_registered_quantities_once():
    w = world(n=3000, beta=1.5)
    (c, est, coefs, failed), log = go(w, n_boot=100)
    assert est[1] > 0.5 and len(coefs) + failed == 100                               # the planted effect is positive and large
    md = open(w["md"]).read()
    for part in ("## Test population", "## Registered quantities", "Coefficient of the gap", "Odds ratio per 0.1 of gap", "95% percentile company-level bootstrap interval",
                 "Failed bootstrap resamples", "description only", "two-sided", f"sha256 {MT.EXPECTED_SHA256}", "no sentence text"):
        assert part in md, part
    for banned in ("p-value", "AUC", "accuracy", "R-squared", "SECRET"):
        assert banned not in md
    try:
        go(w, n_boot=100)
    except MT.StopRun as e:
        assert "run once" in str(e)
    else:
        raise AssertionError("a second run must be refused")
    assert open(w["md"]).read() == md


def test_a_missing_statsmodels_stops_the_main_run_without_writing():
    w = world(n=1500)
    sys.modules["statsmodels.api"] = None
    try:
        try:
            go(w)
        except MT.StopRun as e:
            assert "statsmodels is not installed" in str(e) and "nothing was installed" in str(e)
        else:
            raise AssertionError("must stop")
    finally:
        del sys.modules["statsmodels.api"]
    assert not os.path.exists(w["md"])


def test_the_event_logic_is_reused_and_not_reimplemented():
    src = open("src/gap/main_test.py").read()
    assert "EC.window_flags(" in src and "EC.load(" in src and "merge_asof" not in src and "searchsorted" not in src
    assert "--force" not in src.split('"""', 2)[2] and 'open(out_md, "x"' in src


def test_regression_the_real_ai_group_figures_of_the_12_month_window_are_reproduced():
    if not all(os.path.exists(p) for p in (EC.FILINGS, EC.ROUTED, EC.ENTITIES)):
        print("skipped: the real tables are not available")
        return
    d = EC.load(EC.ROUTED, EC.FILINGS, EC.ENTITIES)
    op, _, _ = EC.operating(d["tenk"][d["tenk"]["year"].isin(EC.YEARS)])
    ai = op[op["has_ai"]]
    f = MT.outcome_flags(ai, d["events"], d["latest"])                               # the wrapper used by the main test, applied to the AI group
    done = f[f["complete"]]
    assert (len(done), int(done["a"].sum()), int(done["b"].sum()), int(done["c"].sum())) == (8342, 174, 553, 905)
    out = EC.run(log=lambda m: None)[(True, 12)].set_index("filing year").loc["total"]   # and the existing script itself
    assert (out["eligible"], out["8-K Item 4.02 n"], out["NT 10-K n"], out["10-K/A n"]) == (8342, 174, 553, 905)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
