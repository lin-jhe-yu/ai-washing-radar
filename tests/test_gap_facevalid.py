"""Tests for src/gap/facevalid_draw.py and facevalid_summary.py with synthetic data only (never touches data/).
Run from the repo root: python tests/test_gap_facevalid.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/gap")
sys.path.insert(0, "src/classify")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import facevalid_draw as FD
import facevalid_summary as FS
import teacher_sample as TS
import test_teacher as TT


def world(n_ciks=300, filings=500, seed=2):
    d, _ = TT.fixture(n_ciks=n_ciks, filings_per_year=filings, per_filing=4, seed=seed)
    sent = TS.load_sentences(d)
    labels = np.array(["concrete", "vague", "risk"])
    sent["final_label"] = labels[np.arange(len(sent)) % 3]
    routed = sent[["sid", "accession", "section", "final_label"]].assign(sentence="SECRET TEXT")
    rp = os.path.join(d, "routed.parquet")
    routed.to_parquet(rp, index=False)
    cv = sent[sent["section"].isin(FD.HARD) & sent["final_label"].isin(FD.CV)].groupby("accession").size()
    rng = np.random.default_rng(5)
    accs = sorted(cv.index)
    tab = pd.DataFrame({"accession": accs, "cik": [int(a[:10]) for a in accs], "filing_year": [2000 + int(a[11:13]) for a in accs]})
    tab["n"] = tab["accession"].map(cv)
    tab["gap"] = rng.uniform(-1, 1, len(tab))
    tab["rank_specificity"] = rng.uniform(0, 1, len(tab))
    tab["rank_rd_over_revenue"] = rng.uniform(0, 1, len(tab))
    tab["rd_over_revenue"] = rng.uniform(0, 3, len(tab))
    tab["main_population"] = True
    tab.loc[tab.index[::7], "main_population"] = False                      # some 10-Ks are not in the main population
    tp = os.path.join(d, "company_year.parquet")
    tab.to_parquet(tp, index=False)
    return {"d": d, "table": tp, "routed": rp, "tab": tab, "sent": sent}


def go(w, out=None):
    buf = io.StringIO()
    out = out or os.path.join(w["d"], "facevalid")
    res = FD.run(w["table"], w["routed"], w["d"], out, log=lambda m: print(m, file=buf))
    return res, out, buf.getvalue()


def test_the_draw_follows_the_registered_rule():
    w = world()
    (sel, to_read, key), out, log = go(w)
    main = w["tab"][w["tab"]["main_population"]]
    lo, hi = np.quantile(main["gap"], 0.10), np.quantile(main["gap"], 0.90)           # deciles over the WHOLE main population
    k = key.copy()
    assert len(k) == 30 and k["cik"].is_unique and set(k["accession"]) <= set(main["accession"])    # one 10-K per company, main population only
    assert (k["decile"] == 10).sum() == 15 and (k["decile"] == 1).sum() == 15
    assert (k.loc[k["decile"] == 10, "gap"] >= hi).all() and (k.loc[k["decile"] == 1, "gap"] <= lo).all()
    assert sorted(k["id"]) == list(range(1, 31)) and list(k["decile"]) != sorted(k["decile"]) and list(k["decile"]) != sorted(k["decile"], reverse=True)   # shuffled
    assert list(k.columns) == FD.KEY_COLUMNS
    assert abs(FD.cutoffs(main)[1] - hi) < 1e-12


def test_determinism_and_the_one_per_company_choice():
    w = world()
    a, da, _ = go(w, os.path.join(w["d"], "a"))
    b, db, _ = go(w, os.path.join(w["d"], "b"))
    for f in ("to_read.csv", "key.csv"):
        assert open(os.path.join(da, f)).read() == open(os.path.join(db, f)).read()
    main = w["tab"][w["tab"]["main_population"]]
    assert main.groupby("cik").size().max() > 1                                          # several 10-Ks per company exist, only one is drawn
    one = FD.one_per_company(main, __import__("random").Random(FD.SEED))
    assert one["cik"].is_unique and len(one) == main["cik"].nunique()


def test_to_read_has_the_sentences_and_the_raw_ratio_but_no_gap_rank_decile_or_label():
    w = world()
    (sel, to_read, key), out, _ = go(w)
    tr = pd.read_csv(os.path.join(out, "to_read.csv"), dtype=str, keep_default_na=False)
    assert list(tr.columns) == FD.TO_READ_COLUMNS
    assert not [c for c in tr.columns if any(b in c.lower() for b in ("gap", "rank", "decile", "label", "specificity", "accession", "cik"))]
    assert (tr["claims_vs_rd"] == "").all() and (tr["notes"] == "").all() and list(tr["id"]) == [str(i) for i in range(1, 31)]
    key = pd.read_csv(os.path.join(out, "key.csv"), dtype=str)
    sent = w["sent"].set_index("sid")
    lab = w["sent"].set_index(["accession", "sentence"])["final_label"]
    for r in tr.itertuples():
        acc = key.loc[key["id"] == r.id, "accession"].iloc[0]
        texts = [t for t in (r.sentence_1, r.sentence_2, r.sentence_3, r.sentence_4, r.sentence_5) if t]
        ok = w["sent"][(w["sent"]["accession"] == acc) & w["sent"]["section"].isin(FD.HARD) & w["sent"]["final_label"].isin(FD.CV)]
        assert 1 <= len(texts) <= 5 and len(texts) == min(5, len(ok)) and set(texts) <= set(ok["sentence"])      # Business or MD&A, concrete or vague only
        assert abs(float(r.rd_over_revenue) - float(w["tab"].set_index("accession").loc[acc, "rd_over_revenue"])) < 1e-9
        assert int(r.filing_year) == int(w["tab"].set_index("accession").loc[acc, "filing_year"])
    text = open(os.path.join(out, "to_read.csv")).read()
    assert "SECRET TEXT" not in text and not any(c in text.splitlines()[0] for c in ("gap", "rank", "decile"))


def test_aggregates_are_printed_and_no_sentence_text_reaches_the_terminal():
    w = world()
    (sel, to_read, key), out, log = go(w)
    for part in ("main population companies:", "highest decile:", "lowest decile:", "15 10-Ks drawn", "n = 1:", "cut-offs over all main-population 10-Ks"):
        assert part in log, part
    for t in list(w["sent"]["sentence"].head(200)) + list(to_read["sentence_1"]):
        assert t not in log
    assert "git-ignored" in log


def test_stops_when_a_decile_is_too_small_and_refuses_to_overwrite():
    w = world(n_ciks=60, filings=100)                                                    # about 60 companies: a decile has about 6
    buf = io.StringIO()
    try:
        FD.run(w["table"], w["routed"], w["d"], os.path.join(w["d"], "fv"), log=lambda m: print(m, file=buf))
    except FD.StopRun as e:
        assert "fewer than 15 companies" in str(e) and "highest decile" in str(e) and "lowest decile" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(os.path.join(w["d"], "fv"))
    w2 = world()
    out = os.path.join(w2["d"], "fv2")
    os.makedirs(out)
    open(os.path.join(out, "to_read.csv"), "w").write("my answers")
    try:
        go(w2, out)
    except FD.StopRun as e:
        assert "never overwritten" in str(e)
    else:
        raise AssertionError("must refuse")
    assert open(os.path.join(out, "to_read.csv")).read() == "my answers" and not os.path.exists(os.path.join(out, "key.csv"))


def test_summary_counts_by_decile_and_unsure_without_text():
    w = world()
    (sel, to_read, key), out, _ = go(w)
    tr = pd.read_csv(os.path.join(out, "to_read.csv"), dtype=str, keep_default_na=False)
    k = pd.read_csv(os.path.join(out, "key.csv"), dtype=str)
    ans = {}
    top = list(k.loc[k["decile"] == "10", "id"])
    bot = list(k.loc[k["decile"] == "1", "id"])
    for i, idn in enumerate(top):
        ans[idn] = "more" if i < 9 else ("unsure" if i < 11 else "equal")
    for i, idn in enumerate(bot):
        ans[idn] = "more" if i < 3 else ("less" if i < 13 else "")
    tr["claims_vs_rd"] = tr["id"].map(ans)
    tr["notes"] = "SECRET NOTE"
    p = os.path.join(out, "filled.csv")
    tr.to_csv(p, index=False)
    t = FS.summary(FS.load(p, os.path.join(out, "key.csv"))).set_index("decile")
    h, l = t.loc["highest gap decile"], t.loc["lowest gap decile"]
    assert (h["10-Ks"], h["more"], h["unsure"], h["equal"], h["not answered"]) == (15, 9, 2, 4, 0) and abs(h["share more % (unsure excluded)"] - 100 * 9 / 13) < 1e-9   # 9 of 13 substantive answers
    assert (l["10-Ks"], l["more"], l["less"], l["not answered"]) == (15, 3, 10, 2) and abs(l["share more % (unsure excluded)"] - 100 * 3 / 13) < 1e-9
    buf = io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(buf):
        assert FS.main(["--to-read", p, "--key", os.path.join(out, "key.csv")]) == 0
    assert "unsure answers in total: 2" in buf.getvalue() and "SECRET" not in buf.getvalue()
    tr.loc[0, "claims_vs_rd"] = "maybe"
    tr.to_csv(p, index=False)
    try:
        FS.load(p, os.path.join(out, "key.csv"))
    except FS.StopRun as e:
        assert "maybe" not in str(e) and "ids" in str(e)
    else:
        raise AssertionError("must stop")


def second_reader_world():
    """A key with extra columns and two answer files over the same 30 ids: the owner's (no extra columns) and a reader's (with a reason column)."""
    d = tempfile.mkdtemp()
    ids = [str(i) for i in range(1, 31)]
    key = pd.DataFrame({"id": ids, "accession": [f"acc{i}" for i in ids], "cik": 1000, "decile": ["10" if i % 2 else "1" for i in range(1, 31)],
                        "gap": [0.123456 + i / 1000 for i in range(30)], "rank_specificity": 0.777, "rank_rd_over_revenue": 0.333, "n": 4})
    kp = os.path.join(d, "key.csv")
    key.to_csv(kp, index=False)
    ans = ["more"] * 6 + ["equal"] * 4 + ["less"] * 3 + ["unsure"] * 2 + ["more"] * 3 + ["equal"] * 2 + ["unsure"] * 3 + ["less"] * 4 + ["more"] * 3
    own = pd.DataFrame({"id": ids, "claims_vs_rd": ans})
    op = os.path.join(d, "owner.csv")
    own.to_csv(op, index=False)
    ai = pd.DataFrame({"id": ids, "claims_vs_rd": list(reversed(ans)), "reason": "SECRET REASON TEXT about the claims"})
    ap = os.path.join(d, "ai_read.csv")
    ai.to_csv(ap, index=False)
    return {"d": d, "key": kp, "owner": op, "ai": ap, "key_df": key, "own": own, "ai_df": ai}


def run_main(args):
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = FS.main(args)
    return rc, buf.getvalue()


def test_the_default_answer_file_is_unchanged_and_the_old_option_name_still_works():
    assert FS.TO_READ == "data/facevalid/to_read.csv" and FS.make_parser().parse_args([]).answers == "data/facevalid/to_read.csv"
    assert FS.make_parser().parse_args(["--to-read", "x.csv"]).answers == "x.csv" and FS.make_parser().parse_args(["--answers", "y.csv"]).answers == "y.csv"
    w = second_reader_world()
    rc_old, out_old = run_main(["--to-read", w["owner"], "--key", w["key"]])
    rc_new, out_new = run_main(["--answers", w["owner"], "--key", w["key"]])
    assert rc_old == rc_new == 0 and out_old == out_new


def test_a_second_answer_file_with_a_reason_column_works_and_the_reason_never_appears():
    w = second_reader_world()
    rc, out = run_main(["--answers", w["ai"], "--key", w["key"]])
    assert rc == 0 and "SECRET REASON" not in out and "reason" not in out.lower()
    t = FS.summary(FS.load(w["ai"], w["key"])).set_index("decile")
    ai = w["ai_df"].merge(w["key_df"][["id", "decile"]], on="id")
    for dec, name in (("10", "highest gap decile"), ("1", "lowest gap decile")):
        g = ai[ai["decile"] == dec]["claims_vs_rd"]
        more, sub = int((g == "more").sum()), int(g.isin(["more", "equal", "less"]).sum())
        assert t.loc[name, "more"] == more and t.loc[name, "10-Ks"] == 15 and t.loc[name, "unsure"] == int((g == "unsure").sum())
        assert abs(t.loc[name, "share more % (unsure excluded)"] - 100 * more / sub) < 1e-9
    assert f"unsure answers in total: {int((w['ai_df']['claims_vs_rd'] == 'unsure').sum())}" in out


def test_unsure_is_excluded_from_the_denominator_and_no_score_or_gap_is_printed():
    w = second_reader_world()
    rc, out = run_main(["--answers", w["owner"], "--key", w["key"]])
    own = w["own"].merge(w["key_df"][["id", "decile"]], on="id")
    g = own[own["decile"] == "10"]["claims_vs_rd"]
    more, unsure, sub = int((g == "more").sum()), int((g == "unsure").sum()), int(g.isin(["more", "equal", "less"]).sum())
    assert unsure > 0 and sub == 15 - unsure
    assert f"{100 * more / sub:.1f}" in out and "share more % (unsure excluded)" in out
    for hidden in ("0.123", "0.777", "0.333", "acc1", "rank_", "SECRET"):
        assert hidden not in out, hidden


def test_a_bad_value_stops_the_run_and_lists_ids_only():
    w = second_reader_world()
    bad = w["ai_df"].copy()
    bad.loc[bad["id"].isin(["7", "21"]), "claims_vs_rd"] = "kind of more"
    bp = os.path.join(w["d"], "bad.csv")
    bad.to_csv(bp, index=False)
    rc, out = run_main(["--answers", bp, "--key", w["key"]])
    assert rc == 1 and "ids 7, 21" in out and "kind of more" not in out and "SECRET" not in out
    short = w["ai_df"].iloc[:-1]
    sp = os.path.join(w["d"], "short.csv")
    short.to_csv(sp, index=False)
    rc, out = run_main(["--answers", sp, "--key", w["key"]])
    assert rc == 1 and "differ" in out


def test_no_outcome_is_read():
    for f in ("src/gap/facevalid_draw.py", "src/gap/facevalid_summary.py"):
        src = open(f).read()
        assert "filings.parquet" not in src.split('"""', 2)[2] and "4.02" not in src.split('"""', 2)[2] and "event" not in src.split('"""', 2)[2].lower()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
