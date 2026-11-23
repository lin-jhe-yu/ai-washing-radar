"""Tests for src/analysis/sample_check.py and sample_check_summary.py with synthetic data only (never touches data/).
Run from the repo root: python tests/test_sample_check.py (or pytest)."""
import io
import math
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
sys.path.insert(0, "src/analysis")
sys.path.insert(0, "tests")
import pandas as pd

import sample_check as SC
import sample_check_summary as SM
import teacher_sample as TS
import test_teacher as TT


def world(filings=250):
    d, planted = TT.fixture(filings_per_year=filings, per_filing=6)
    out = os.path.join(d, "teacher")
    TS.make_batch(1, root=d, filings=os.path.join(d, "filings.parquet"), eval_path=os.path.join(d, "eval.csv"), out_dir=out,
                  targets={"Business": 10, "MD&A": 5, "Risk Factors": 10}, check_eval_size=False, log=lambda m: None)
    sent = TS.load_sentences(d)
    ev = pd.read_csv(os.path.join(d, "eval.csv"))
    t22 = sent[(sent["year"] == 2022) & (sent["section"] == "Business")]["sentence"].iloc[7]
    t26 = sent[(sent["year"] == 2026) & (sent["section"] == "MD&A")]["sentence"].iloc[7]
    extra = pd.DataFrame({"id": [31, 32], "accession": "x", "cik": "1", "company": "c", "year": 2023, "section": "Business",
                          "sentence": [t22, t26 + " and more"], "label": "concrete", "notes": ""})
    pd.concat([ev, extra], ignore_index=True).to_csv(os.path.join(d, "eval.csv"), index=False)
    planted = {**planted, "in_pool_exact": t22, "in_pool_near_source": t26}
    routed = pd.DataFrame({"sid": sent["sid"], "final_label": [("concrete", "risk", "vague")[i % 3] for i in range(len(sent))],
                           "label_source": ["student" if i % 5 else "teacher" for i in range(len(sent))]})
    rp = os.path.join(d, "routed.parquet")
    routed.to_parquet(rp, index=False)
    return {"d": d, "out": out, "eval": os.path.join(d, "eval.csv"), "routed": rp, "planted": planted, "sent": sent}


def go(w, out_dir=None, **kw):
    buf = io.StringIO()
    out_dir = out_dir or os.path.join(w["d"], "samplecheck")
    s = SC.run(root=w["d"], teacher_dir=w["out"], eval_path=w["eval"], routed_path=w["routed"], out_dir=out_dir, check_eval_size=False,
               log=lambda m: print(m, file=buf), **kw)
    return s, out_dir, buf.getvalue()


def test_quotas_one_per_accession_and_exclusions():
    w = world()
    s, out_dir, log = go(w)
    assert len(s) == 120 and set(s["year"]) == {2022, 2026}
    tab = pd.crosstab(s["year"], s["section"])
    for y in (2022, 2026):
        assert dict(tab.loc[y]) == {"Business": 20, "MD&A": 15, "Risk Factors": 25}
    assert s["accession"].is_unique
    train = TS.pd.read_csv(TS.ids_path(1, w["out"]), dtype=str)
    texts = dict(zip(w["sent"]["sid"], w["sent"]["sentence"]))
    train_texts = {texts[x] for x in train["sid"]}
    assert not set(s["sentence"]) & train_texts and not set(s["sentence"]) & set(w["planted"]["eval"])
    assert w["planted"]["in_pool_exact"] not in set(s["sentence"]) and w["planted"]["in_pool_near_source"] not in set(s["sentence"])
    n_train = int(log.split("excluded, text is a training sentence: ")[1].split("\n")[0])
    assert n_train > 0 and "text is an evaluation sentence: 1" in log  # training sentences of 2022 and 2026 were really removed
    assert "candidates skipped as near-duplicates of an evaluation sentence while drawing: " in log


def test_near_duplicates_of_evaluation_sentences_are_skipped_while_drawing():
    w = world()
    pool = SC.sentence_pool(w["d"], SC.YEARS)
    ev_text = pool[(pool["year"] == 2026) & (pool["section"] == "MD&A")]["sentence"].iloc[3]
    bad = SC.near_eval([ev_text])
    assert bad(ev_text + " and more") and bad(ev_text) and not bad("completely unrelated words " * 5)
    s0, _, _, skipped0 = SC.draw(pool, is_bad=None)
    # reject every candidate of one year and section: the draw must then be short there, with the skipped candidates counted
    s1, avail, short, skipped = SC.draw(pool, is_bad=lambda t: t in set(pool[(pool["year"] == 2026) & (pool["section"] == "MD&A")]["sentence"]))
    assert skipped > 0 and (2026, "MD&A") in short and short[(2026, "MD&A")][0] == 0
    # a single rejected text is replaced by another candidate of the same stratum and accession rule
    s2, _, short2, skipped2 = SC.draw(pool, is_bad=lambda t: t == s0["sentence"].iloc[0])
    assert not short2 and skipped2 <= 1 and s0["sentence"].iloc[0] not in set(s2["sentence"]) and len(s2) == 120


def test_to_label_and_key_files():
    w = world()
    s, out_dir, log = go(w)
    tl = pd.read_csv(os.path.join(out_dir, "to_label.csv"), dtype=str, keep_default_na=False)
    key = pd.read_csv(os.path.join(out_dir, "key.csv"), dtype=str, keep_default_na=False)
    assert list(tl.columns) == ["id", "year", "section", "sentence", "is_ai_related", "is_complete_sentence"]
    assert (tl["is_ai_related"] == "").all() and (tl["is_complete_sentence"] == "").all() and list(tl["id"]) == [str(i) for i in range(1, 121)]
    assert list(key.columns) == ["id", "sid", "year", "section", "final_label", "label_source"] and list(key["id"]) == list(tl["id"])
    r = pd.read_parquet(w["routed"]).set_index("sid")
    assert all(r.loc[a, "final_label"] == b and r.loc[a, "label_source"] == c for a, b, c in zip(key["sid"], key["final_label"], key["label_source"]))
    assert not any("label" in c and c not in ("is_ai_related",) for c in tl.columns if c in ("final_label", "label", "label_source"))  # no student label in to_label
    texts = dict(zip(w["sent"]["sid"], w["sent"]["sentence"]))
    assert [texts[x] for x in key["sid"]] == list(tl["sentence"])  # the key rows are the to_label rows
    years = list(tl["year"])
    assert years != sorted(years) and years != sorted(years, reverse=True)  # shuffled: the year is not visible in the order


def test_deterministic_and_never_overwrites_the_owners_file():
    w = world()
    a, da, log_a = go(w, out_dir=os.path.join(w["d"], "a"))
    b, db, log_b = go(w, out_dir=os.path.join(w["d"], "b"))
    assert open(os.path.join(da, "to_label.csv")).read() == open(os.path.join(db, "to_label.csv")).read()
    assert open(os.path.join(da, "key.csv")).read() == open(os.path.join(db, "key.csv")).read()
    p = os.path.join(da, "to_label.csv")
    filled = open(p).read().replace(",,\n", ",yes,yes\n", 1)
    open(p, "w").write(filled)
    try:
        go(w, out_dir=da)
    except SC.StopRun as e:
        assert "not overwritten" in str(e)
    else:
        raise AssertionError("must refuse")
    assert open(p).read() == filled
    go(w, out_dir=da, force=True)
    assert open(p).read() != filled


def test_a_short_stratum_stops_and_reports_counts_without_writing():
    w = world(filings=12)  # too few accessions for 25 Risk Factors sentences per year
    try:
        go(w)
    except SC.StopRun as e:
        assert "too few" in str(e)
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(os.path.join(w["d"], "samplecheck"))


def test_output_and_log_contain_counts_only():
    w = world()
    s, out_dir, log = go(w)
    for t in list(w["sent"]["sentence"].head(300)) + list(s["sentence"]):
        assert t not in log
    assert "sampled sentences by year and section" in log and "sha256 of the id list" in log and "accessions: 120" in log


def test_the_summary_prints_wilson_intervals_per_year_and_section():
    assert abs(SM.wilson(8, 10)[0] - 0.4902) < 1e-3 and abs(SM.wilson(8, 10)[1] - 0.9433) < 1e-3
    lo, hi = SM.wilson(0, 20)
    assert lo == 0.0 and abs(hi - 0.1611) < 1e-3
    assert all(math.isnan(x) for x in SM.wilson(0, 0))
    d = tempfile.mkdtemp()
    rows = []
    for i in range(1, 13):
        y, s = (2022 if i <= 6 else 2026), ("Business" if i % 2 else "Risk Factors")
        rows.append({"id": i, "year": y, "section": s, "sentence": f"secret text {i}", "is_ai_related": "Yes" if i % 3 else "no",
                     "is_complete_sentence": "y" if i != 4 else "N"})
    p = os.path.join(d, "t.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    df = SM.load(p)
    buf = io.StringIO()
    out = SM.summary(df, log=lambda m: print(m, file=buf))
    t = out[("is_ai_related", "year")].set_index("group")
    assert t.loc["2022", "yes"] == 4 and t.loc["2022", "answered"] == 6 and abs(t.loc["2022", "share"] - 4 / 6) < 1e-12
    lo, hi = SM.wilson(4, 6)
    assert abs(t.loc["2022", "low"] - lo) < 1e-12 and abs(t.loc["2022", "high"] - hi) < 1e-12
    c = out[("is_complete_sentence", "all sentences" if False else None)].set_index("group")
    assert c.loc["all", "yes"] == 11 and c.loc["all", "answered"] == 12
    assert ("is_ai_related", "section") in out and "Wilson 95% interval" in buf.getvalue() and "secret" not in buf.getvalue()


def test_the_summary_handles_blank_answers_and_stops_on_other_values():
    d = tempfile.mkdtemp()
    base = pd.DataFrame({"id": ["1", "2", "3", "4"], "year": ["2022", "2022", "2026", "2026"], "section": ["Business"] * 4,
                         "sentence": ["a", "b", "c", "d"], "is_ai_related": ["yes", "", "no", "yes"], "is_complete_sentence": ["yes", "yes", "", ""]})
    p = os.path.join(d, "t.csv")
    base.to_csv(p, index=False)
    out = SM.summary(SM.load(p), log=lambda m: None)
    t = out[("is_ai_related", "year")].set_index("group")
    assert t.loc["2022", "answered"] == 1 and t.loc["2022", "blank"] == 1 and t.loc["2026", "yes"] == 1
    bad = base.copy()
    bad.loc[2, "is_ai_related"] = "maybe"
    bad.to_csv(p, index=False)
    try:
        SM.load(p)
    except SM.StopRun as e:
        assert "ids 3" in str(e) and "maybe" not in str(e)
    else:
        raise AssertionError("must stop")
    buf = io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(buf):
        assert SM.main(["--path", p]) == 1
    assert "STOP" in buf.getvalue()


def test_no_existing_file_is_touched_by_the_new_scripts():
    src = open("src/analysis/sample_check.py").read()
    assert "parse_lib" not in src and "open(" not in src.replace("os.path", "")  # reads and writes only through pandas


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
