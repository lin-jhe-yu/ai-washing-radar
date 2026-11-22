"""Tests for src/classify/student.py with synthetic data only (fake encoder, no model download, no network, never touches data/).
Run from the repo root: python tests/test_student.py (or pytest)."""
import hashlib
import io
import os
import random
import sys
import tempfile

sys.path.insert(0, "src/classify")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import student as S
import teacher_label as TL
import teacher_sample as TS
import test_gold_compare as TGC
import test_teacher as TT

TARGETS = {"Business": 30, "MD&A": 20, "Risk Factors": 30}


class FakeEncoder:
    """Deterministic 16-dimensional vectors from the text; counts calls."""

    def __init__(self):
        self.calls = 0

    def encode(self, sentences):
        self.calls += 1
        out = []
        for s in sentences:
            seed = int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)
            v = np.random.default_rng(seed).normal(size=16)
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def label_of(sid):
    return ("concrete", "vague", "risk")[int(sid[:4], 16) % 3]


def world(batches=(1,), n_invalid=0):
    """Synthetic parse10k, teacher id files with labels, evaluation CSV, gold sheet and key. Returns a dict of paths."""
    d, _ = TT.fixture(filings_per_year=60, per_filing=8)
    out = os.path.join(d, "teacher")
    for b in batches:
        TS.make_batch(b, root=d, filings=os.path.join(d, "filings.parquet"), eval_path=os.path.join(d, "eval.csv"),
                      out_dir=out, targets=TARGETS, check_eval_size=False, log=lambda m: None)
        ids = pd.read_csv(TS.ids_path(b, out), dtype=str)
        lab = pd.DataFrame({"sid": ids["sid"], "label": [label_of(s) for s in ids["sid"]], "input_tokens": 1, "output_tokens": 1,
                            "thinking_tokens": 0, "cached": False, "attempts": 1})
        if b == 1 and n_invalid:
            lab.loc[:n_invalid - 1, "label"] = "invalid"
        lab.to_parquet(TL.labels_path(b, out), index=False)
    sp, kp, _ = TGC.make_files(d, TGC.owner_labels())
    rng = random.Random(3)
    ev = pd.DataFrame({"id": [100 + i for i in range(54)], "accession": "x", "cik": [str(i % 9) for i in range(54)], "company": "c",
                       "year": 2023, "section": "Business",
                       "sentence": [f"evalsentence{i} " + " ".join(f"q{rng.randrange(10 ** 6)}z" for _ in range(10)) for i in range(54)],
                       "label": ["concrete", "vague", "risk"] * 18, "notes": ""})
    ep = os.path.join(d, "student_eval.csv")
    ev.to_csv(ep, index=False)
    return {"d": d, "out": out, "sheet": sp, "key": kp, "eval": ep, "ev": ev}


def go(w, batches, **kw):
    buf, rep = io.StringIO(), os.path.join(w["d"], "student.md")
    enc = FakeEncoder()
    res = S.run(batches, out_dir=w["out"], root=w["d"], eval_path=w["eval"], sheet_path=w["sheet"], key_path=w["key"], encoder=enc,
                cache_dir=os.path.join(w["d"], "emb"), out_path=rep, gem=False, check_hash=None,
                log=lambda m: print(m, file=buf), n_boot=200, **kw)
    return res, buf.getvalue(), rep


def test_verdict_each_condition_failing_alone():
    assert S.verdict(75.0, 65.0)["accepted"] and S.verdict(90, 90)["accepted"]
    v = S.verdict(74.9, 80.0)
    assert not v["accepted"] and not v["a"] and v["b"]
    v = S.verdict(80.0, 64.9)
    assert not v["accepted"] and v["a"] and not v["b"]
    assert not S.verdict(10, 10)["accepted"]


def test_decision_lines_one_batch_is_informational_two_batches_decide():
    res = {"m234": {"macro_f1": 0.80}, "mgold": {"macro_f1": 0.70}, "n_gold": 52}
    one = "\n".join(S.decision_lines(res, [1]))
    assert S.INFO_LINE in one and "STUDENT DECISION" not in one
    two = "\n".join(S.decision_lines(res, [1, 2]))
    assert "STUDENT DECISION: ACCEPTED" in two and S.INFO_LINE not in two
    res["m234"]["macro_f1"] = 0.70
    assert "STUDENT DECISION: NOT ACCEPTED" in "\n".join(S.decision_lines(res, [1, 2]))
    res["m234"]["macro_f1"], res["mgold"]["macro_f1"] = 0.80, 0.60
    t = "\n".join(S.decision_lines(res, [1, 2]))
    assert "STUDENT DECISION: NOT ACCEPTED" in t and "(a)" in t and "-> met" in t and "-> NOT met" in t


def test_leak_assertion_fires_for_exact_and_near_duplicates():
    ev = ["alpha beta gamma delta epsilon zeta eta theta iota kappa", "second evaluation sentence about something else"]
    S.assert_no_eval_in_train(["completely different training text with other words entirely"], ev)
    for bad in (ev[0], ev[0] + " extra"):
        try:
            S.assert_no_eval_in_train(["unrelated sentence number one", bad], ev)
        except AssertionError as e:
            assert "LEAK" in str(e)
        else:
            raise AssertionError("must fire")


def test_leak_assertion_fires_inside_a_run():
    w = world()
    ev = pd.read_csv(w["eval"])
    sent = TS.load_sentences(w["d"])
    ids = pd.read_csv(TS.ids_path(1, w["out"]), dtype=str)
    # overwrite one evaluation sentence with a text that is in the training set
    train_text = sent[sent["sid"] == ids["sid"].iloc[0]]["sentence"].iloc[0]
    ev.loc[7, "sentence"] = train_text
    ev.to_csv(w["eval"], index=False)
    try:
        go(w, [1])
    except AssertionError as e:
        assert "LEAK" in str(e)
    else:
        raise AssertionError("a training sentence that is an evaluation sentence must stop the run")


def test_nested_subsets():
    s = S.nested_subsets(1500)
    assert list(s) == [500, 1000, 1500] and [len(v) for v in s.values()] == [500, 1000, 1500]
    assert set(s[500]) <= set(s[1000]) <= set(s[1500]) and len(set(s[1500])) == 1500
    t = S.nested_subsets(3000)
    assert list(t) == [500, 1000, 1500, 2000, 3000]
    assert set(t[1500]) <= set(t[2000]) and all((a == b).all() for a, b in zip(S.nested_subsets(1500).values(), s.values()))
    assert list(S.nested_subsets(1480)) == [500, 1000, 1480]  # invalid labels dropped: the full set closes the curve
    assert list(S.nested_subsets(90, sizes=(30, 60, 90))) == [30, 60, 90]


def test_run_is_deterministic_and_reports_all_parts():
    w = world()
    r1, log1, rep1 = go(w, [1])
    txt1 = open(rep1).read()
    r2, log2, rep2 = go(w, [1])
    assert r1["m234"] == r2["m234"] and r1["mgold"] == r2["mgold"] and r1["curve"] == r2["curve"] and r1["boot"] == r2["boot"]
    assert open(rep2).read() == txt1 and log1 == log2
    assert r1["n_train"] == 80 and r1["n_eval"] == 54 and r1["n_gold"] == 52
    assert [c["size"] for c in r1["curve"]] == [80]  # 80 sentences: below the smallest registered size, only the full set
    assert S.INFO_LINE in log1 and "STUDENT DECISION" not in log1
    for part in ("training labels by section", "training labels by filing year", "learning curve", "owner gold (52)"):
        assert part in log1
    assert "### Learning curve" in txt1 and "sha256" in txt1 and "## Batches 1\n" in txt1


def test_two_batches_decide_and_the_report_keeps_both_sections():
    w = world(batches=(1, 2))
    _, log_a, rep = go(w, [1])
    res, log_b, rep = go(w, [1, 2])
    assert res["n_train"] == 160 and "STUDENT DECISION:" in log_b
    txt = open(rep).read()
    assert "## Batches 1\n" in txt and "## Batches 1 and 2\n" in txt and txt.count("# Student") == 1
    go(w, [1])  # a rerun replaces its own section only
    txt2 = open(rep).read()
    assert txt2 == txt


def test_invalid_labels_are_dropped_and_counted():
    w = world(n_invalid=5)
    res, log, rep = go(w, [1])
    assert res["n_train"] == 75 and "5 invalid labels dropped of 80" in log
    assert "5 invalid dropped" in open(rep).read()


def test_incomplete_labels_and_missing_files_stop():
    w = world()
    lp = TL.labels_path(1, w["out"])
    pd.read_parquet(lp).iloc[:-3].to_parquet(lp, index=False)
    try:
        go(w, [1])
    except S.StopRun as e:
        assert "INCOMPLETE" in str(e)
    else:
        raise AssertionError("must stop")
    os.remove(lp)
    try:
        go(w, [1])
    except S.StopRun as e:
        assert "teacher_label.py" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        go(world(), [2])
    except S.StopRun as e:
        assert "--batches must be" in str(e)
    else:
        raise AssertionError("must stop")


def test_no_sentence_text_in_any_output():
    w = world()
    res, log, rep = go(w, [1])
    text = open(rep).read() + log
    sent = TS.load_sentences(w["d"])
    for t in list(sent["sentence"].head(40)) + list(pd.read_csv(w["eval"])["sentence"]):
        assert t not in text and t[:30] not in text
    for k in ("evalsentence", "synthetic"):
        assert k not in text


def test_gemini_agreement_and_invalid_dropped():
    w = world()
    d = w["d"]
    enc = FakeEncoder()
    train, counts, _ = S.load_training([1], w["out"], d)
    ev, _ = S.H.load_eval_data(w["eval"])
    gold = S.GCmp.load_gold(w["sheet"], w["key"], ev, check_hash=None)
    gem = {int(i): "concrete" for i in ev["id"]}
    gem[100] = "invalid"
    res = S.analyse(train, ev, gold, gem, enc, os.path.join(d, "emb2"), 200)
    a = res["agree"]
    assert a["invalid_gemini"] == 1 and a["n"] == 53 and 0 <= a["accuracy"] <= 1 and "agree" in res["boot"]
    assert "Agreement with the cached Gemini" in S.build_section(res, [1], counts, {"x": "y"})
    assert S.analyse(train, ev, gold, None, enc, os.path.join(d, "emb2"), 200)["agree"] is None


def test_student_uses_only_text_and_the_registered_settings():
    assert S.B.LOGREG_SETTINGS == {"class_weight": "balanced", "C": 1.0, "max_iter": 2000, "random_state": 0}
    assert S.MIN_MACRO_F1_234 == 75.0 and S.MIN_MACRO_F1_GOLD == 65.0 and S.CURVE_SEED == 0


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
