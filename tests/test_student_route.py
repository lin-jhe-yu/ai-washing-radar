"""Tests for src/classify/student_route.py with a fake client and a small synthetic parquet: no network, no real key, never touches data/.
Run from the repo root: python tests/test_student_route.py (or pytest)."""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import student_apply as SA
import student_route as R
import teacher_label as TL
import teacher_sample as TS
import test_student as TS_
import test_teacher as TT


def build():
    """Synthetic parse10k and batch 1 files (test_student.world) plus a sentence_labels.parquet with hand-placed probabilities."""
    w = TS_.world()
    sent = TS.load_sentences(w["d"]).sort_values(["year", "pos"], kind="stable").reset_index(drop=True)
    b1 = pd.read_csv(TS.ids_path(1, w["out"]), dtype=str)
    texts = sent["sentence"].value_counts()
    dup_text = texts[texts >= 3].index[0]  # the planted text with three copies
    dup_idx = list(sent.index[sent["sentence"] == dup_text])[:3]
    used = set(dup_idx)
    free = [i for i in sent.index if i not in used and sent.loc[i, "sid"] not in set(b1["sid"]) and texts[sent.loc[i, "sentence"]] == 1]
    pick = lambda k: [free.pop(0) for _ in range(k)]
    unique_routed, p049, p050, cached_i, bad_i = pick(6), pick(1), pick(2), pick(1), pick(1)
    b1_i = [i for i in sent.index if sent.loc[i, "sid"] == b1["sid"].iloc[0]]
    probs = np.tile(np.array([0.9, 0.05, 0.05], dtype=np.float32), (len(sent), 1))
    for i in dup_idx + unique_routed + cached_i + bad_i + b1_i:
        probs[i] = [0.4, 0.35, 0.25]
    for i in p049:
        probs[i] = [0.49, 0.30, 0.21]
    for i in p050:
        probs[i] = [0.5, 0.3, 0.2]  # exactly 0.5 in float32
    cls = ["concrete", "risk", "vague"]
    df = pd.DataFrame({"sid": sent["sid"], "year": sent["year"], "section": sent["section"], "accession": sent["accession"],
                       "label": [cls[int(np.argmax(p))] for p in probs], "p_concrete": probs[:, 0], "p_risk": probs[:, 1],
                       "p_vague": probs[:, 2], "in_train": sent["sid"].isin(set(b1["sid"])).to_numpy()})
    w.update(sent=sent, df=df, in_path=os.path.join(w["d"], "sl.parquet"), out_parquet=os.path.join(w["d"], "routed.parquet"),
             out_md=os.path.join(w["d"], "routing.md"), cache=os.path.join(w["d"], "cache"),
             idx=dict(dup=dup_idx, uniq=unique_routed, p049=p049, p050=p050, cached=cached_i, bad=bad_i, b1=b1_i))
    df.to_parquet(w["in_path"], index=False)
    # one routed text already has a label in the teacher cache
    prompt, _ = TL.check_prompt()
    cl = TL.make_classifier(prompt, 0.0, cache_dir=w["cache"])
    p = cl._cache_path(sent.loc[cached_i[0], "sentence"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"label": "risk", "usage": {"input": 1, "output": 1, "thinking": 0}}, open(p, "w"))
    w["bad_text"] = sent.loc[bad_i[0], "sentence"]
    w["b1_label"] = pd.read_parquet(TL.labels_path(1, w["out"])).set_index("sid").loc[b1["sid"].iloc[0], "label"]
    return w


def go(w, stub, do_run=True, key=True, **kw):
    buf = io.StringIO()
    env = TT.Env() if (do_run and key) else TT.Env(None)  # the fake key is set for real runs only; dry runs never see a key
    with env:
        res = _go(w, stub, do_run, buf, kw)
    return res, buf.getvalue()


def _go(w, stub, do_run, buf, kw):
    return R.run(do_run, in_path=w["in_path"], out_parquet=w["out_parquet"], out_md=w["out_md"], root=w["d"], teacher_dir=w["out"],
                cache_dir=w["cache"], transport=stub, sleep=lambda s: None, log=lambda m: print(m, file=buf), today="2026-11-22", **kw)


def stub_for(w, **kw):
    bad = w["bad_text"]
    return TT.Stub(label_for=lambda s: "garbage" if s == bad else "vague", **kw)


def test_the_columns_are_the_real_ones_written_by_student_apply():
    assert set(R.REQUIRED) <= set(SA.OUT_COLUMNS) and [c for c in SA.OUT_COLUMNS if c.startswith("p_")] == ["p_concrete", "p_risk", "p_vague"]
    w = build()
    df, pcols = R.read_labels(w["in_path"])
    assert pcols == ["p_concrete", "p_risk", "p_vague"] and list(df.columns) == SA.OUT_COLUMNS


def test_dry_run_makes_no_call_reads_no_key_and_writes_nothing():
    w = build()
    stub = stub_for(w)
    with TT.Env(None):
        res, log = go(w, stub, do_run=False)
    assert res is None and stub.calls == 0
    assert not os.path.exists(w["out_parquet"]) and not os.path.exists(w["out_md"])
    ix = w["idx"]
    n_routed = len(ix["dup"]) + len(ix["uniq"]) + len(ix["p049"]) + len(ix["cached"]) + len(ix["bad"]) + len(ix["b1"])
    assert f"strictly below 0.5: {n_routed} " in log
    assert f"unique texts after exact-duplicate removal: {n_routed - 2}" in log  # three copies of one text
    assert "already labeled: 2 (" in log and "cache: 1" in log and "batch 1: 1" in log
    to_send = n_routed - 2 - 2
    assert f"would be sent: {to_send}" in log and f"{to_send * 0.000714:.2f} USD" in log and "cap 10.0 USD" in log
    for part in ("by year", "by section", "by in_train"):
        assert part in log


def test_only_strictly_below_half_is_routed_and_exactly_half_is_not():
    w = build()
    out, log = go(w, stub_for(w))
    ix, df = w["idx"], w["df"]
    for i in ix["p050"]:  # exactly 0.5: not routed
        assert out.loc[i, "label_source"] == "student" and out.loc[i, "final_label"] == out.loc[i, "label"]
    for i in ix["p049"] + ix["uniq"] + ix["dup"]:
        assert out.loc[i, "label_source"] in ("teacher", "student_invalid")
    confident = df.index.difference(sum(ix.values(), []))
    assert (out.loc[confident, "label_source"] == "student").all() and (out.loc[confident, "final_label"] == out.loc[confident, "label"]).all()
    assert R.routed_mask(df, ["p_concrete", "p_risk", "p_vague"]).sum() == len(sum([ix[k] for k in ("dup", "uniq", "p049", "cached", "bad", "b1")], []))


def test_cached_and_batch1_labels_cause_no_call_and_are_used():
    w = build()
    sent, ix = w["sent"], w["idx"]
    stub = stub_for(w)
    out, _ = go(w, stub)
    assert sent.loc[ix["cached"][0], "sentence"] not in stub.seen and sent.loc[ix["b1"][0], "sentence"] not in stub.seen
    assert out.loc[ix["cached"][0], "final_label"] == "risk" and out.loc[ix["cached"][0], "label_source"] == "teacher"
    assert out.loc[ix["b1"][0], "final_label"] == w["b1_label"] and out.loc[ix["b1"][0], "label_source"] == "teacher"


def test_duplicates_cost_one_call_and_the_label_goes_to_every_copy():
    w = build()
    stub = stub_for(w)
    out, _ = go(w, stub)
    ix, sent = w["idx"], w["sent"]
    assert len(ix["dup"]) == 3 and stub.seen[sent.loc[ix["dup"][0], "sentence"]] == 1
    assert len(set(out.loc[ix["dup"], "final_label"])) == 1 and (out.loc[ix["dup"], "label_source"] == "teacher").all()
    assert max(c for t, c in stub.seen.items() if t != w["bad_text"]) == 1
    assert stub.calls == 1 + len(ix["uniq"]) + len(ix["p049"]) + 2  # dup text once, the uniques, the 0.49 row, the invalid text twice


def test_invalid_teacher_output_keeps_the_student_label_and_is_counted():
    w = build()
    stub = stub_for(w)
    out, log = go(w, stub)
    i = w["idx"]["bad"][0]
    assert stub.seen[w["bad_text"]] == 2  # retried once, then recorded as invalid
    assert out.loc[i, "label_source"] == "student_invalid" and out.loc[i, "final_label"] == out.loc[i, "label"]
    assert (out["label_source"] == "student_invalid").sum() == 1
    md = open(w["out_md"]).read()
    assert "Invalid teacher outputs (student label kept): 1" in md and "student_invalid: 1" in md


def test_cost_cap_refuses_to_start_and_stops_a_run_cleanly():
    w = build()
    stub = stub_for(w)
    try:
        go(w, stub, max_usd=0.001)  # 9 texts at 0.000714 is above 0.001
    except R.StopRun as e:
        assert "above the cap" in str(e) and stub.calls == 0
    else:
        raise AssertionError("must refuse")
    assert not os.path.exists(w["out_parquet"])
    heavy = TT.Stub(label_for=lambda s: "vague", tin=1_000_000, tout=0, think=0)  # 0.30 USD per call: the real cost passes the cap
    out, log = go(w, heavy, workers=1, max_usd=1.0)
    assert out is None and "INCOMPLETE" in log and "STOP: cost cap reached" in log and heavy.calls == 4
    assert not os.path.exists(w["out_parquet"]) and not os.path.exists(w["out_md"])  # nothing partial is written
    model_dir = os.path.join(w["cache"], TL.G.PRIMARY)
    assert len(os.listdir(model_dir)) == 4 + 1  # four new entries and the one seeded entry: the cache is kept
    again = stub_for(w)
    out2, _ = go(w, again, workers=1, max_usd=100.0)
    assert out2 is not None and os.path.exists(w["out_parquet"]) and again.calls == 9 - 4 + 1  # only the missing texts (and the invalid retry)


def test_outputs_have_the_original_columns_plus_two_and_no_sentence_text():
    w = build()
    out, log = go(w, stub_for(w))
    disk = pd.read_parquet(w["out_parquet"])
    assert list(disk.columns) == SA.OUT_COLUMNS + ["final_label", "label_source"] and len(disk) == len(w["df"])
    assert set(disk["label_source"]) <= {"student", "teacher", "student_invalid"}
    assert list(disk["sid"]) == list(w["df"]["sid"]) and (disk[SA.OUT_COLUMNS[:-1]].drop(columns=["label"]).equals(w["df"][SA.OUT_COLUMNS[:-1]].drop(columns=["label"])))
    md = open(w["out_md"]).read()
    blob = log + md + disk.to_csv()
    for t in list(w["sent"]["sentence"]):
        assert t not in blob
    for k in ("trainsent", "evalsent", "hf_", "FAKE-KEY"):
        assert k not in blob
    for part in ("Student routing", "Label source by year", "Label before (student) and after (final)", "Routed sentences by year"):
        assert part in md
    assert TT.FAKE_KEY not in blob


def test_a_real_run_needs_the_key_and_the_dry_run_is_the_default():
    w = build()
    stub = stub_for(w)
    if True:
        try:
            go(w, stub, key=False)
        except TS.StopRun as e:
            assert "GEMINI_API_KEY" in str(e) and stub.calls == 0
        else:
            raise AssertionError("must stop")
    assert not os.path.exists(w["out_parquet"])
    import contextlib
    import functools
    buf = io.StringIO()
    orig = R.run
    # main() reads the default paths; point them at the synthetic files so that the test never touches data/
    R.run = functools.partial(orig, in_path=w["in_path"], out_parquet=w["out_parquet"], out_md=w["out_md"], root=w["d"],
                              teacher_dir=w["out"], cache_dir=w["cache"])
    try:
        with TT.Env(None), contextlib.redirect_stdout(buf):
            assert R.main([], transport=stub) == 0  # no --run: a dry run
    finally:
        R.run = orig
    assert stub.calls == 0 and "DRY RUN" in buf.getvalue() and not os.path.exists(w["out_parquet"])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert R.main(["--workers", "8", "--pace-s", "0.1"]) == 1
    assert "1,000 requests per minute" in buf.getvalue()


def test_missing_input_or_columns_stop():
    w = build()
    for bad in (w["df"].drop(columns=["in_train"]), w["df"].drop(columns=["p_risk", "p_vague"])):
        bad.to_parquet(w["in_path"], index=False)
        try:
            go(w, stub_for(w), do_run=False)
        except R.StopRun as e:
            assert "expected columns" in str(e)
        else:
            raise AssertionError("must stop")
    try:
        R.read_labels(os.path.join(w["d"], "nope.parquet"))
    except R.StopRun as e:
        assert "student_apply.py" in str(e)
    else:
        raise AssertionError("must stop")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
