"""Tests for src/analysis/event_counts.py with small synthetic tables only (never touches data/).
Run from the repo root: python tests/test_event_counts.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import pandas as pd

import event_counts as EC

LATEST = "2026-11-06"


def files(rows, ai=(), sic=None, extra_events=()):
    """rows: (accession, cik, form, filing_date, items). ai: accessions with AI sentences."""
    d = tempfile.mkdtemp()
    f = pd.DataFrame([{"cik": c, "accession": a, "filing_date": dt, "form": fm, "items": it, "year": int(dt[:4])} for a, c, fm, dt, it in rows])
    fp = os.path.join(d, "f.parquet")
    f.to_parquet(fp, index=False)
    r = pd.DataFrame({"accession": list(ai), "year": [int(f[f.accession == a].filing_date.iloc[0][:4]) if (f.accession == a).any() else 2022 for a in ai]})
    rp = os.path.join(d, "r.parquet")
    r.to_parquet(rp, index=False)
    ciks = sorted(set(f.cik))
    ent = pd.DataFrame({"cik": ciks, "sic": [(sic or {}).get(c, "7372") for c in ciks]})
    ep = os.path.join(d, "e.parquet")
    ent.to_parquet(ep, index=False)
    return rp, fp, ep


def base_rows():
    R = []
    R.append(("k1", 1, "10-K", "2022-03-01", ""))            # cik 1: AI 10-K
    R.append(("e1", 1, "8-K", "2022-09-01", "4.02,9.01"))     # 6 months after: inside 12 and 24
    R.append(("n1", 1, "NT 10-K", "2023-03-01", ""))          # exactly 12 months after: inside (window end inclusive)
    R.append(("a1", 1, "10-K/A", "2024-03-02", ""))           # 24 months and 1 day after: outside both
    R.append(("k2", 2, "10-K", "2022-03-01", ""))            # cik 2: AI 10-K
    R.append(("x2", 2, "8-K", "2022-03-01", "4.02"))          # same day: not strictly after, no event
    R.append(("y2", 2, "8-K", "2023-03-02", "4.02"))          # 12 months + 1 day: outside 12, inside 24
    R.append(("k3", 3, "10-K", "2022-04-01", ""))            # cik 3: no AI sentences
    R.append(("z3", 3, "10-K/A", "2022-05-01", ""))           # inside both
    R.append(("o3", 3, "8-K", "2022-06-01", "2.02,14.02"))    # items that only look similar: not an event
    R.append(("k4", 4, "10-K", "2025-12-31", ""))            # window not complete for either (ends 2026-12-31 and later)
    R.append(("k5", 5, "10-K", "2025-10-01", ""))            # 12-month window ended 2026-10-01 (complete), 24 not
    R.append(("n5", 5, "NT 10-K", "2026-02-01", ""))
    R.append(("k6", 6, "10-K", "2022-03-01", ""))            # SIC 6189: removed
    R.append(("k7", 7, "10-K", "2022-03-01", ""))            # cik 7 has no SIC value: kept
    R.append(("late", 9, "8-K", LATEST, "2.02"))             # sets the latest filing_date
    return R


def test_event_type_matches_the_exact_item_and_forms():
    assert EC.event_type("8-K", "4.02") == "a" and EC.event_type("8-K", "2.02, 4.02,9.01") == "a" and EC.event_type("8-K", "14.02") is None
    assert EC.event_type("8-K", "2.02,14.02") is None and EC.event_type("NT 10-K", "") == "b" and EC.event_type("10-K/A", None) == "c"
    assert EC.event_type("10-K", "4.02") is None and EC.event_type("8-K/A", "4.02") is None


def test_windows_strictly_after_inclusive_end_and_the_hand_made_counts():
    rp, fp, ep = files(base_rows(), ai=["k1", "k2", "k4", "k5"], sic={6: "6189", 7: None})
    d = EC.load(rp, fp, ep)
    assert str(d["latest"].date()) == LATEST
    op, n_abs, n_nosic = EC.operating(d["tenk"])
    assert n_abs == 1 and n_nosic == 1 and "k6" not in set(op["accession"]) and "k7" in set(op["accession"])
    w12 = EC.window_flags(op, d["events"], d["latest"], 12).set_index("accession")
    assert w12.loc["k1", ["a", "b", "c"]].tolist() == [True, True, False]    # 6 months and exactly 12 months inside; the 10-K/A is 2 years later
    assert w12.loc["k2", ["a", "b", "c"]].tolist() == [False, False, False]  # same-day 8-K is not strictly after; the next one is 12 months + 1 day
    assert w12.loc["k3", ["a", "b", "c"]].tolist() == [False, False, True] and w12.loc["k5", ["b"]].tolist() == [True]
    w24 = EC.window_flags(op, d["events"], d["latest"], 24).set_index("accession")
    assert w24.loc["k1", ["a", "b", "c"]].tolist() == [True, True, False]    # the 10-K/A is 24 months + 1 day after
    assert w24.loc["k2", ["a", "b", "c"]].tolist() == [True, False, False]
    assert bool(w12.loc["k1", "complete"]) and not bool(w12.loc["k4", "complete"]) and bool(w12.loc["k5", "complete"]) and not bool(w24.loc["k5", "complete"])


def test_tables_have_the_right_counts_exclusions_and_the_base_rate():
    rp, fp, ep = files(base_rows(), ai=["k1", "k2", "k4", "k5"], sic={6: "6189", 7: None})
    buf = io.StringIO()
    out = EC.run(rp, fp, ep, log=lambda m: print(m, file=buf))
    t = out[(True, 12)].set_index("filing year")
    # AI 10-Ks: 2022 k1 and k2 (both complete), 2025 k4 (open) and k5 (complete for 12 months)
    assert t.loc[2022, "10-Ks"] == 2 and t.loc[2022, "eligible"] == 2 and t.loc[2022, "8-K Item 4.02 n"] == 1  # only k1: the 8-K of k2 is the same day or too late
    assert t.loc[2022, "NT 10-K n"] == 1 and t.loc[2022, "10-K/A n"] == 0 and abs(t.loc[2022, "NT 10-K %"] - 50.0) < 1e-9
    assert t.loc[2025, "10-Ks"] == 2 and t.loc[2025, "excluded (window open)"] == 1 and t.loc[2025, "eligible"] == 1 and t.loc[2025, "NT 10-K n"] == 1
    t24 = out[(True, 24)].set_index("filing year")
    assert t24.loc[2022, "8-K Item 4.02 n"] == 2 and t24.loc[2025, "excluded (window open)"] == 2 and t24.loc["total", "eligible"] == 2
    base = out[(False, 12)].set_index("filing year")  # without AI sentences: k3 and k7 (k6 is removed, k9 is not a 10-K)
    assert base.loc[2022, "10-Ks"] == 2 and base.loc[2022, "10-K/A n"] == 1 and base.loc[2022, "eligible"] == 2
    c = out["counts"].set_index("filing year")
    assert c.loc[2022, "operating-company 10-Ks"] == 4 and c.loc[2022, "with AI sentences"] == 2 and abs(c.loc[2022, "share %"] - 50.0) < 1e-9
    assert c.loc["total", "operating-company 10-Ks"] == 6 and c.loc["total", "with AI sentences"] == 4
    s1 = out["step1"].set_index("filing year")
    assert s1.loc[2022, "accessions"] == 2 and s1.loc[2025, "accessions"] == 2 and s1.loc["total", "accessions"] == 4 and s1.loc["total", "ciks"] == 4
    assert "latest filing_date" in buf.getvalue() and "SIC 6189 removed: 1" in buf.getvalue()


def test_co_registrants_events_and_the_cik_of_a_joint_10k():
    R = [("k1", 5, "10-K", "2022-03-01", ""), ("k1", 3, "10-K", "2022-03-01", ""),  # a joint 10-K: the smallest cik (3) is the company
         ("j1", 3, "8-K", "2022-06-01", "4.02"), ("j1", 8, "8-K", "2022-06-01", "4.02"), ("late", 9, "8-K", LATEST, "2.02")]
    rp, fp, ep = files(R, ai=["k1"])
    d = EC.load(rp, fp, ep)
    assert list(d["tenk"]["cik"]) == [3] and len(d["events"]) == 2  # every (cik, accession) event row counts
    w = EC.window_flags(d["tenk"], d["events"], d["latest"], 12)
    assert bool(w.loc[0, "a"])


def test_stops_when_the_cik_is_missing_for_more_than_one_percent():
    rp, fp, ep = files(base_rows(), ai=["k1", "k2", "ghost"])  # an accession of the routed file that is not in filings
    try:
        EC.load(rp, fp, ep)
    except EC.StopRun as e:
        assert "33.33%" in str(e) and "above 1%" in str(e)
    else:
        raise AssertionError("must stop")


def test_no_sentence_text_and_nothing_is_written():
    rp, fp, ep = files(base_rows(), ai=["k1"])
    before = sorted(os.listdir(os.path.dirname(rp)))
    buf = io.StringIO()
    EC.run(rp, fp, ep, log=lambda m: print(m, file=buf))
    assert sorted(os.listdir(os.path.dirname(rp))) == before
    src = open("src/analysis/event_counts.py").read()
    assert '"sentence"' not in src and "to_parquet" not in src and "to_csv" not in src and "open(" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
