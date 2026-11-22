"""Tests for src/classify/student_apply.py with a fake encoder only: no model download, no network, never touches data/.
Run from the repo root: python tests/test_student_apply.py (or pytest)."""
import hashlib
import io
import json
import os
import sys
import tempfile
import types

sys.path.insert(0, "src/classify")
sys.path.insert(0, "tests")
import numpy as np
import pandas as pd

import student_apply as A
import student_encoders as SE
import teacher_sample as TS
import test_student as TS_
import test_teacher as TT

MODEL = "fake/selected-model"


class Fake:
    """Deterministic 16-dim vectors with a label signal (the fake knows the labels of the training sentences); counts calls and
    can fail after a number of calls (an interrupted run)."""

    def __init__(self, fail_after=None, prompt="task: classification | query: "):
        self.model_id, self.prompt, self.prompt_name, self.n_params = MODEL, prompt, "Classification", 1
        self.calls, self.fail_after, self.label_of = 0, fail_after, {}

    def encode(self, sentences):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise KeyboardInterrupt("simulated interruption")
        out = []
        for s in sentences:
            v = np.random.default_rng(int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)).normal(size=16)
            lab = self.label_of.get(s)
            if lab:
                v[("concrete", "vague", "risk").index(lab)] += 3.0
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def setup(select=True):
    w = TS_.world()
    ext = os.path.join(w["d"], "ext.json")
    if select:
        json.dump({"selected": MODEL}, open(ext, "w"))
    train, _, _ = A.S.load_training([1], w["out"], w["d"])
    w["labels"] = dict(zip(train["sentence"], train["label"]))
    w["ext"], w["student"] = ext, os.path.join(w["d"], "student")
    w["emb"] = os.path.join(w["d"], "emb")
    return w


def go(w, enc=None, limit=None, chunk=200, **kw):
    enc = enc or Fake()
    enc.label_of = w["labels"]
    buf = io.StringIO()
    res = A.run(limit=limit, chunk_size=chunk, out_dir=w["student"], root=w["d"], teacher_dir=w["out"], eval_path=w["eval"],
                ext_json=w["ext"], emb_cache_dir=w["emb"], loader=lambda name: enc, log=lambda m: print(m, file=buf), progress=False, **kw)
    return res, buf.getvalue(), enc


def test_missing_or_empty_selection_file_stops_the_run():
    w = setup(select=False)
    try:
        go(w)
    except A.StopRun as e:
        assert "never hard-coded" in str(e)
    else:
        raise AssertionError("must stop")
    json.dump({"other": 1}, open(w["ext"], "w"))
    try:
        go(w)
    except A.StopRun:
        pass
    else:
        raise AssertionError("must stop")
    assert not os.path.exists(A.out_path(w["student"]))


def test_the_selected_encoder_is_read_from_the_file_not_hard_coded():
    w = setup()
    seen = []
    enc = Fake()
    enc.label_of = w["labels"]
    A.run(chunk_size=300, out_dir=w["student"], root=w["d"], teacher_dir=w["out"], eval_path=w["eval"], ext_json=w["ext"],
          emb_cache_dir=w["emb"], loader=lambda name: (seen.append(name), enc)[1], log=lambda m: None, progress=False)
    assert seen == [MODEL]
    assert "Alibaba" not in open("src/classify/student_apply.py").read().split('"""')[2]  # no model id in the code body


def test_output_columns_counts_and_no_text():
    w = setup()
    res, log, _ = go(w)
    sent = TS.load_sentences(w["d"])
    assert list(res.columns) == A.OUT_COLUMNS and len(res) == len(sent)
    assert res["label"].value_counts().sum() == len(sent) and set(res["label"]) <= {"concrete", "vague", "risk"}
    p = res[["p_concrete", "p_risk", "p_vague"]].to_numpy()
    assert np.allclose(p.sum(axis=1), 1.0, atol=1e-5)
    assert (res["label"] == np.array(["concrete", "risk", "vague"])[p.argmax(axis=1)]).all()
    assert set(res["sid"]) == set(sent["sid"]) and res["sid"].is_unique
    assert int(res["in_train"].sum()) == 80
    disk = pd.read_parquet(A.out_path(w["student"]))
    assert list(disk.columns) == A.OUT_COLUMNS and not any("sentence" == c or "text" in c for c in disk.columns)
    blob = log + disk.to_csv()
    for t in list(sent["sentence"].head(60)) + list(pd.read_csv(w["eval"])["sentence"]):
        assert t not in blob
    for part in ("counts by label", "labels by section", "labels by filing year", "maximum probability below 0.5: ", "0.6: ", "0.7: ",
                 "projected total encoding time", "elapsed:"):
        assert part in log, part


def test_registered_student_equals_student_py_predictions():
    w = setup()
    res, _, enc = go(w)
    train, _, _ = A.S.load_training([1], w["out"], w["d"])
    sent = TS.load_sentences(w["d"]).sort_values(["year", "pos"], kind="stable").reset_index(drop=True)
    test = pd.DataFrame({"sentence": sent["sentence"].head(200)})
    key = SE.cache_key(enc.model_id, enc.prompt)
    lookup = {**A.E.embed_sentences(list(train["sentence"]), enc, model_name=key, cache_dir=w["emb"]),
              **A.E.embed_sentences(list(test["sentence"]), enc, model_name=key, cache_dir=os.path.join(w["d"], "e2"))}
    ref = A.S.fit_predict(train, test, lookup)  # student.py's own function and settings
    assert list(res["label"].head(200)) == list(ref)


def test_chunking_and_resume_give_the_same_output():
    w = setup()
    full, _, enc_full = go(w, chunk=200)
    n_chunks = -(-len(full) // 200)
    other = setup()
    other["labels"] = w["labels"]
    broken = Fake(fail_after=3)
    try:
        go(other, enc=broken, chunk=200)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("the simulated interruption must propagate")
    assert not os.path.exists(A.out_path(other["student"]))  # no partial output
    cached = sum(len(f) for _, _, f in os.walk(os.path.join(other["student"], "emb_cache")))
    assert cached == 2  # the third call (the one that failed) counts: two chunks were finished
    # tmp files are never left behind and never counted as chunks
    assert not [f for _, _, fs in os.walk(other["student"]) for f in fs if f.endswith(".tmp.npy")]
    resumed, log, enc2 = go(other, chunk=200)
    pd.testing.assert_frame_equal(resumed, full)
    assert f"chunks encoded in this run: {n_chunks - 2}, read from the cache: 2" in log
    again, log2, enc3 = go(other, chunk=200)
    assert enc3.calls <= 2 and "chunks encoded in this run: 0" in log2  # only the training embeddings may need a call, no chunk
    pd.testing.assert_frame_equal(again, full)
    # another chunk size gives the same labels (the chunks differ, the sentences do not)
    other_size, _, _ = go(setup(), chunk=333)
    assert list(other_size["sid"]) == list(full["sid"])


def test_limit_writes_a_different_file_and_the_first_sentences_only():
    w = setup()
    res, log, _ = go(w, limit=250, chunk=100)
    assert len(res) == 250 and os.path.exists(A.out_path(w["student"], 250)) and not os.path.exists(A.out_path(w["student"]))
    assert os.path.basename(A.out_path(w["student"], 250)) == "sentence_labels_limit250.parquet"
    full, _, _ = go(w, chunk=100)
    assert list(full["sid"].head(250)) == list(res["sid"])


def test_the_cache_key_contains_the_model_id_and_the_prompt():
    a = A.chunk_path("c", SE.cache_key("m/a", None), ["s1", "s2"])
    assert a != A.chunk_path("c", SE.cache_key("m/b", None), ["s1", "s2"])
    assert a != A.chunk_path("c", SE.cache_key("m/a", "p"), ["s1", "s2"])
    assert a != A.chunk_path("c", SE.cache_key("m/a", None), ["s1", "s3"])
    assert a == A.chunk_path("c", SE.cache_key("m/a", None), ["s1", "s2"])
    w = setup()
    go(w, enc=Fake(prompt="p1"), chunk=300)
    go(w, enc=Fake(prompt="p2"), chunk=300)
    assert len(os.listdir(os.path.join(w["student"], "emb_cache"))) == 2  # one directory per model and prompt


def test_leak_assertion_fires():
    w = setup()
    ev = pd.read_csv(w["eval"])
    ids = pd.read_csv(TS.ids_path(1, w["out"]), dtype=str)
    sent = TS.load_sentences(w["d"])
    ev.loc[3, "sentence"] = sent[sent["sid"] == ids["sid"].iloc[0]]["sentence"].iloc[0]
    ev.to_csv(w["eval"], index=False)
    try:
        go(w)
    except AssertionError as e:
        assert "LEAK" in str(e)
    else:
        raise AssertionError("must fire")
    assert not os.path.exists(A.out_path(w["student"]))


def test_trust_remote_code_is_never_enabled_by_the_default_loader():
    seen = {}

    class FakeST:
        prompts = {"Classification": "task: classification | query: "}

        def __init__(self, model_id, device=None, trust_remote_code=None):
            seen.update(model_id=model_id, trust=trust_remote_code)

        def parameters(self):
            return []

        def encode(self, sentences, **kw):
            return np.ones((len(sentences), 4))

    mod = types.ModuleType("sentence_transformers")
    mod.SentenceTransformer = FakeST
    old = sys.modules.get("sentence_transformers")
    sys.modules["sentence_transformers"] = mod
    try:
        assert A.run.__defaults__ is not None
        import inspect
        assert inspect.signature(A.run).parameters["loader"].default is SE.load_encoder
        enc = SE.load_encoder(MODEL)
        assert seen["trust"] is False and enc.prompt_name == "Classification"
    finally:
        if old is None:
            del sys.modules["sentence_transformers"]
        else:
            sys.modules["sentence_transformers"] = old
    src = open("src/classify/student_apply.py").read()
    assert "trust_remote_code=True" not in src and "trust_remote_code" not in src.split('"""', 2)[2]


def test_main_rejects_bad_options():
    buf = io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(buf):
        assert A.main(["--chunk-size", "0"]) == 1 and A.main(["--limit", "0"]) == 1
    assert "must be positive" in buf.getvalue()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
