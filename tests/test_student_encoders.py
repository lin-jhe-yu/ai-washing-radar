"""Tests for src/classify/student_encoders.py with fake encoders only: no model download, no network, never touches data/.
Run from the repo root: python tests/test_student_encoders.py (or pytest)."""
import hashlib
import io
import json
import os
import sys
import tempfile
import types

sys.path.insert(0, "src/classify")
import numpy as np
import pandas as pd

import student_encoders as SE

LABELS = ("concrete", "vague", "risk")
FILE = "src/classify/student_encoders.py"


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeEnc:
    """Deterministic vectors from the text, plus a label signal of the given strength (the fake knows the labels)."""

    def __init__(self, model_id, signal, label_of, clock, per_s=0.002, prompt=None, n_params=1000, prompt_name=None):
        self.model_id, self.signal, self.label_of, self.clock, self.per_s = model_id, signal, label_of, clock, per_s
        self.prompt, self.prompt_name, self.n_params = prompt, prompt_name or ("Classification" if prompt else None), n_params
        self.calls = 0

    def encode(self, sentences):
        self.calls += 1
        self.clock.t += self.per_s * len(sentences)
        out = []
        for s in sentences:
            seed = int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)
            v = np.random.default_rng(seed).normal(size=16)
            v[LABELS.index(self.label_of[s])] += self.signal
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def data(n_train=150, n_eval=72, n_gold=18):
    train = pd.DataFrame({"sentence": [f"trainsent{i} alpha{i * 7} beta{i * 13} gamma{i}" for i in range(n_train)],
                          "label": [LABELS[i % 3] for i in range(n_train)], "sid": [f"t{i}" for i in range(n_train)]})
    ev = pd.DataFrame({"id": [100 + i for i in range(n_eval)], "cik": [str(i % 9) for i in range(n_eval)],
                       "sentence": [f"evalsent{i} zeta{i * 11} eta{i * 17} theta{i}" for i in range(n_eval)],
                       "label": [LABELS[(i // 2) % 3] for i in range(n_eval)]})
    owner = [LABELS[(i // 2 + 1) % 3] for i in range(n_gold)]
    owner[0] = owner[1] = "not_ai"
    gold = pd.DataFrame({"eval_id": [100 + 4 * i for i in range(n_gold)], "cik": [str(4 * i % 9) for i in range(n_gold)],
                         "owner_label": owner})
    label_of = {**dict(zip(train["sentence"], train["label"])), **dict(zip(ev["sentence"], ev["label"]))}
    return train, ev, gold, label_of


def loader_for(specs, label_of, clock, unavailable=()):
    """specs: {model_id: dict(signal=..., per_s=..., prompt=..., n_params=...)}."""
    def loader(mid):
        if mid in unavailable:
            raise SE.Unavailable("gated or not downloadable without access")
        return FakeEnc(mid, label_of=label_of, clock=clock, **specs[mid])
    return loader


IDS = ("ref/a", "cand/b", "cand/c", "cand/d")
SPECS = {"ref/a": dict(signal=0.0), "cand/b": dict(signal=1.0, prompt="task: classification | query: "),
         "cand/c": dict(signal=6.0), "cand/d": dict(signal=3.0), "res/r": dict(signal=2.0)}


def go(train, ev, gold, label_of, specs=SPECS, unavailable=(), gold_json=None, **kw):
    d = tempfile.mkdtemp()
    clock, buf = Clock(), io.StringIO()
    res = SE.compare(train, ev, gold, loader=loader_for(specs, label_of, clock, unavailable), candidates=IDS, reserve="res/r",
                     cache_dir=os.path.join(d, "emb"), clock=clock, n_boot=100, gold_json=gold_json or os.path.join(d, "g.json"),
                     log=lambda m: print(m, file=buf), **kw)
    return res, buf.getvalue(), d


def test_selection_uses_only_non_gold_sentences():
    train, ev, gold, lab = data()
    r1, _, _ = go(train, ev, gold, lab)
    sel1 = {r["id"]: r["macro_f1_select"] for r in r1["recs"] if "macro_f1_select" in r}
    assert r1["selected"] == "cand/c" and r1["n_select"] == 72 - 18  # the strongest fake wins; 18 gold rows are not in the selection set
    # change every owner gold label: the selection must not change, the gold result must
    g2 = gold.copy()
    g2["owner_label"] = ["risk" if x != "risk" else "concrete" for x in g2["owner_label"]]
    r2, _, _ = go(train, ev, g2, lab)
    sel2 = {r["id"]: r["macro_f1_select"] for r in r2["recs"] if "macro_f1_select" in r}
    assert sel1 == sel2 and r2["selected"] == r1["selected"]
    assert r1["gold"]["macro_f1_gold"] != r2["gold"]["macro_f1_gold"]
    # changing the existing labels of the gold rows (not part of the selection set) does not change the selection either
    ev3 = ev.copy()
    mask = ev3["id"].isin(gold["eval_id"])
    ev3.loc[mask, "label"] = "vague"
    lab3 = {**lab, **dict(zip(ev3["sentence"], ev3["label"]))}
    r3, _, _ = go(train, ev3, gold, lab3)
    assert {r["id"]: r["macro_f1_select"] for r in r3["recs"] if "macro_f1_select" in r} == sel1


def test_gold_step_runs_once_and_a_rerun_is_refused():
    train, ev, gold, lab = data()
    r, _, d = go(train, ev, gold, lab)
    gj = os.path.join(d, "g.json")
    saved = json.load(open(gj))
    assert saved["selected"] == "cand/c" and saved["n_gold"] == 16 and "force_reason" not in saved
    for kw in ({}, {"force": True}, {"force": True, "reason": "  "}):
        try:
            go(train, ev, gold, lab, gold_json=gj, **kw)
        except SE.StopRun as e:
            assert "--force" in str(e)
        else:
            raise AssertionError("rerun must be refused")
    assert json.load(open(gj)) == saved  # the stored result was not touched
    r2, _, _ = go(train, ev, gold, lab, gold_json=gj, force=True, reason="owner asked after a data fix")
    new = json.load(open(gj))
    assert new["force_reason"] == "owner asked after a data fix" and new["superseded"]["selected"] == "cand/c"
    assert "repeated with --force" in SE.build_report(r2) or "force_reason" in new


def test_trust_remote_code_is_never_enabled():
    seen = {}

    class FakeST:
        prompts = {"query": "q: ", "Classification": "task: classification | query: "}

        def __init__(self, model_id, device=None, trust_remote_code=None):
            seen.update(model_id=model_id, trust=trust_remote_code)
            if model_id == "needs/remote":
                raise ValueError("Loading this model requires you to execute code: set trust_remote_code=True")
            if model_id == "gated/model":
                raise OSError("401 Client Error: gated repo")

        def parameters(self):
            return [types.SimpleNamespace(numel=lambda: 10), types.SimpleNamespace(numel=lambda: 5)]

        def encode(self, sentences, **kw):
            seen["kw"] = kw
            return np.ones((len(sentences), 4))

    mod = types.ModuleType("sentence_transformers")
    mod.SentenceTransformer = FakeST
    old = sys.modules.get("sentence_transformers")
    sys.modules["sentence_transformers"] = mod
    try:
        enc = SE.load_encoder("ok/model")
        assert seen["trust"] is False and enc.n_params == 15
        assert enc.prompt_name == "Classification" and enc.prompt == "task: classification | query: "
        enc.encode(["a", "b"])
        assert seen["kw"]["prompt"] == "task: classification | query: " and seen["kw"]["normalize_embeddings"] is True
        try:
            SE.load_encoder("ok/model", trust_remote_code=True)
        except ValueError as e:
            assert "never enabled" in str(e)
        else:
            raise AssertionError("must refuse")
        for mid, part in (("needs/remote", "remote code"), ("gated/model", "gated")):
            try:
                SE.load_encoder(mid)
            except SE.Unavailable as e:
                assert part in str(e) and seen["trust"] is False
            else:
                raise AssertionError("must be unavailable")
        FakeST.prompts = {"query": "q: ", "document": "d: "}  # retrieval prompts only: no prefix, nothing guessed
        e2 = SE.load_encoder("ok/model")
        assert e2.prompt is None and e2.prompt_name is None
        e2.encode(["a"])
        assert "prompt" not in seen["kw"]
    finally:
        if old is None:
            del sys.modules["sentence_transformers"]
        else:
            sys.modules["sentence_transformers"] = old
    src = open(FILE).read()
    assert "trust_remote_code=True" not in src and "trust_remote_code=False" in src


def test_cache_key_contains_model_id_and_prompt():
    assert SE.cache_key("m/a", None) == "m/a" == SE.cache_key("m/a", "")
    assert SE.cache_key("m/a", "p1") != SE.cache_key("m/a", "p2") != SE.cache_key("m/a", None)
    assert SE.cache_key("m/a", "p1") != SE.cache_key("m/b", "p1")
    assert SE.cache_key(SE.MINILM, None) == SE.E.MODEL_NAME  # the existing MiniLM cache stays valid
    train, ev, gold, lab = data()
    d, clock = tempfile.mkdtemp(), Clock()
    for prompt in (None, "p1", "p2"):
        SE.fit_all(FakeEnc("m/a", 1.0, lab, clock, prompt=prompt), train, ev, d)
    assert len(os.listdir(d)) == 6  # three keys, train and evaluation sentences each
    SE.fit_all(FakeEnc("m/a", 1.0, lab, clock, prompt="p1"), train, ev, d)
    assert len(os.listdir(d)) == 6  # the same model and prompt reuse the cache


def test_speed_rule_excludes_a_slow_candidate():
    train, ev, gold, lab = data()
    specs = {**SPECS, "cand/c": dict(signal=9.0, per_s=0.2)}  # the best fake, but 0.2 s per sentence: 8.1 h projected
    r, log, _ = go(train, ev, gold, lab, specs=specs, speed_n=100)
    rec = {x["id"]: x for x in r["recs"]}
    assert rec["cand/c"]["status"] == "excluded (too slow)" and abs(rec["cand/c"]["projected_seconds"] - 0.2 * 145414) < 1e-6
    assert "macro_f1_select" not in rec["cand/c"] and r["selected"] == "cand/d"
    assert "projected for 145414 sentences 8.08 h" in log
    assert rec["cand/b"]["speed"]["n"] == 100 and abs(rec["cand/b"]["speed"]["projected_seconds"] - 0.002 * 145414) < 1e-6


def test_reserve_only_when_a_candidate_is_unavailable():
    train, ev, gold, lab = data()
    r, _, _ = go(train, ev, gold, lab)
    assert [x["id"] for x in r["recs"]] == list(IDS)
    r, log, _ = go(train, ev, gold, lab, unavailable=("cand/b",))
    assert [x["id"] for x in r["recs"]] == list(IDS) + ["res/r"] and r["recs"][1]["status"] == "unavailable"
    assert r["recs"][-1]["reserve"] and "cand/b: unavailable (gated" in log
    r, _, _ = go(train, ev, gold, lab, unavailable=("ref/a",))  # the reference itself missing does not call the reserve
    assert "res/r" not in [x["id"] for x in r["recs"]]


def test_ties_go_to_the_smaller_model():
    train, ev, gold, lab = data()
    specs = {"ref/a": dict(signal=2.0, n_params=500), "cand/b": dict(signal=2.0, n_params=300), "cand/c": dict(signal=2.0, n_params=900),
             "cand/d": dict(signal=2.0, n_params=None), "res/r": dict(signal=0.0)}
    r, _, _ = go(train, ev, gold, lab, specs=specs)
    assert len({x["macro_f1_select"] for x in r["recs"] if "macro_f1_select" in x}) == 1  # identical vectors: a real tie
    assert r["selected"] == "cand/b"
    assert SE.select([{"macro_f1_select": .5, "n_params": None, "projected_seconds": 9},
                      {"macro_f1_select": .5, "n_params": None, "projected_seconds": 3}])["projected_seconds"] == 3


def test_no_sentence_text_in_any_output_and_report_contents():
    train, ev, gold, lab = data()
    r, log, d = go(train, ev, gold, lab)
    text = log + SE.build_report(r) + open(os.path.join(d, "g.json")).read()
    for s in list(train["sentence"]) + list(ev["sentence"]):
        assert s not in text
    for k in ("trainsent", "evalsent"):
        assert k not in text
    rep = SE.build_report(r)
    assert "cand/b" in rep and "task: classification | query: " in rep and "no prefix" in rep and "ENCODER VERDICT" in rep
    assert "SELECTED: cand/c" in log and "Gold step" in rep


def test_allowed_encoder_gate_and_leak_assertion():
    train, ev, gold, lab = data()
    d = tempfile.mkdtemp()
    gj = os.path.join(d, "g.json")
    assert SE.allowed_encoder(SE.MINILM, gj) and not SE.allowed_encoder("cand/c", gj)  # no comparison yet: no other encoder
    go(train, ev, gold, lab, gold_json=gj)
    assert SE.allowed_encoder("cand/c", gj) and not SE.allowed_encoder("cand/b", gj)
    bad = train.copy()
    bad.loc[0, "sentence"] = ev["sentence"].iloc[3]
    try:
        go(bad, ev, gold, lab)
    except AssertionError as e:
        assert "LEAK" in str(e)
    else:
        raise AssertionError("must fire")


def test_classification_prompt_reads_only_the_named_entry():
    assert SE.classification_prompt({"Classification": "c: "}) == ("Classification", "c: ")
    assert SE.classification_prompt({"classification": "c: "})[1] == "c: "
    assert SE.classification_prompt({"query": "q", "document": "d"}) == (None, None)
    assert SE.classification_prompt(None) == (None, None) and SE.classification_prompt({"classification": " "}) == (None, None)


def test_progress_output_has_no_text_and_changes_no_result():
    train, ev, gold, lab = data()
    res, logs = {}, {}
    for flag in (False, True):
        r, log, d = go(train, ev, gold, lab, progress=flag, wall=Clock())
        res[flag] = {k: v for k, v in r.items()}
        for rec in res[flag]["recs"]:  # the fake clock adds up chunks in a different order: equal up to float rounding
            if "speed" in rec:
                rec["speed"] = {k: round(v, 6) for k, v in rec["speed"].items()}
                rec["projected_seconds"] = round(rec["projected_seconds"], 6)
        logs[flag] = log
        res[flag]["gold_file"] = json.load(open(os.path.join(d, "g.json")))
    assert res[False] == res[True]  # same recs (speed, scores), same selection, same stored gold result
    plain, prog = logs[False], logs[True]
    assert SE.OVERVIEW in prog and SE.OVERVIEW not in plain
    for part in ("candidate 1 of 4: ref/a", "candidate 4 of 4: cand/d", "  load:", "  speed test, 150 sentences", "  encode 150 training sentences",
                 "  encode 72 evaluation sentences", "  train and predict:", "  score non-gold:", "select: cand/c", "gold once (cand/c)", "total elapsed:"):
        assert part in prog, part
    assert prog.startswith(SE.OVERVIEW) and prog.count("candidate ") >= 4
    assert [l for l in prog.splitlines() if l in plain.splitlines()] == plain.splitlines()  # the plain output is a subset, unchanged
    for sent in list(train["sentence"]) + list(ev["sentence"]):
        assert sent not in prog
    for k in ("trainsent", "evalsent", "hf_"):
        assert k not in prog


def test_progress_proxy_chunks_and_keeps_the_cache_key():
    train, ev, gold, lab = data()
    said = []
    base = FakeEnc("m/a", 1.0, lab, Clock(), prompt="p1")
    prox = SE._Progress(base, said.append, chunk=40)
    prox.label = "encoding training"
    sents = list(train["sentence"])
    plain = FakeEnc("m/a", 1.0, lab, Clock(), prompt="p1").encode(sents)
    out = prox.encode(sents)
    assert np.array_equal(plain, out) and base.calls == 4  # 150 sentences in chunks of 40
    assert prox.model_id == "m/a" and prox.prompt == "p1"  # forwarded: the cache key is unchanged
    d1, d2 = tempfile.mkdtemp(), tempfile.mkdtemp()
    SE.fit_all(FakeEnc("m/a", 1.0, lab, Clock(), prompt="p1"), train, ev, d1)
    SE.fit_all(SE._Progress(FakeEnc("m/a", 1.0, lab, Clock(), prompt="p1"), said.append), train, ev, d2)
    assert sorted(os.listdir(d1)) == sorted(os.listdir(d2))  # same cache file names with and without progress


def test_real_encoder_uses_the_library_bar_only_while_progress_is_on():
    seen = []

    class FakeST:
        prompts = {}

        def parameters(self):
            return []

        def encode(self, sentences, **kw):
            seen.append(kw["show_progress_bar"])
            return np.ones((len(sentences), 3))

    enc = SE.PromptEncoder(FakeST(), "m/x")
    enc.encode(["a"])
    SE._Progress(enc, print).encode(["a", "b"])
    enc.encode(["a"])
    assert seen == [False, True, False]


# ---------------------------------------------------------------- extension run (Amendment 1)
def ext_files(select_mini=79.6, select_gemma=84.6):
    """Stored results of the first comparison and a decisions file with the amendment, in a temp dir."""
    d = tempfile.mkdtemp()
    rep = os.path.join(d, "student_encoders.md")
    open(rep, "w").write("# Student encoder comparison\n\n| candidate | status | prompt | parameters | encoding time, 1,000 sentences | projected | macro-F1 |\n|---|---|---|---|---|---|---|\n"
                         f"| {SE.MINILM} | eligible | no prefix | 22713216 | 2.7 s | 0.11 h | {select_mini} |\n"
                         f"| {SE.GTE} | excluded (too slow) | no prefix | 149014272 | 83.4 s | 3.37 h | n/a |\n"
                         f"| {SE.GEMMA} | eligible | Classification | 307581696 | 24.9 s | 1.01 h | {select_gemma} |\n"
                         "| Qwen/Qwen3-Embedding-0.6B | excluded (too slow) | no prefix | 595776512 | 426.9 s | 17.24 h | n/a |\n")
    gj = os.path.join(d, "student_encoders_gold.json")
    json.dump({"selected": SE.GEMMA, "macro_f1_234": 0.8791, "macro_f1_gold": 0.7545, "interval_234": [0.8338, 0.9196],
               "interval_gold": [0.6092, 0.8624]}, open(gj, "w"))
    dec = os.path.join(d, "decisions.md")
    open(dec, "w").write("# Decisions\n\n## 2026-11-22 " + SE.AMENDMENT_HEADING + "\nbody\n")
    return {"d": d, "rep": rep, "gj": gj, "dec": dec, "ext": os.path.join(d, "ext.json")}


def run_ext(f, train, ev, gold, lab, signal=9.0, per_s=0.002, decisions=None, **kw):
    clock, buf = Clock(), io.StringIO()
    stored = SE.read_stored(f["rep"], f["gj"])
    loads = []

    def loader(mid):
        loads.append(mid)
        return FakeEnc(mid, signal, lab, clock, per_s=per_s, n_params=149014272)

    res = SE.extend(train, ev, gold, stored, loader=loader, cache_dir=os.path.join(f["d"], "emb"), clock=clock, wall=Clock(), n_boot=100,
                    speed_n=100, decisions_path=decisions or f["dec"], ext_json=f["ext"], log=lambda m: print(m, file=buf), **kw)
    return res, buf.getvalue(), loads


def test_extension_refuses_without_the_amendment_entry():
    train, ev, gold, lab = data()
    f = ext_files()
    nodec = os.path.join(f["d"], "other.md")
    open(nodec, "w").write("# Decisions\n\n## 2026-11-22 Student encoder comparison: pre-registration\n")
    try:
        run_ext(f, train, ev, gold, lab, decisions=nodec)
    except SE.StopRun as e:
        assert "register the amendment first" in str(e)
    else:
        raise AssertionError("must refuse")
    assert not os.path.exists(f["ext"])
    try:
        run_ext(f, train, ev, gold, lab, decisions=os.path.join(f["d"], "missing.md"))
    except SE.StopRun:
        pass
    else:
        raise AssertionError("must refuse")


def test_extension_runs_once_and_a_rerun_needs_force_and_a_reason():
    train, ev, gold, lab = data()
    f = ext_files()
    res, log, loads = run_ext(f, train, ev, gold, lab)
    assert loads == [SE.GTE] and res["selected"] == SE.GTE and os.path.exists(f["ext"])
    saved = json.load(open(f["ext"]))
    for kw in ({}, {"force": True}, {"force": True, "reason": " "}):
        try:
            run_ext(f, train, ev, gold, lab, **kw)
        except SE.StopRun as e:
            assert "--force" in str(e)
        else:
            raise AssertionError("must refuse")
    assert json.load(open(f["ext"])) == saved
    res2, _, _ = run_ext(f, train, ev, gold, lab, force=True, reason="data fix")
    new = json.load(open(f["ext"]))
    assert new["force_reason"] == "data fix" and new["superseded"]["selected"] == SE.GTE
    assert "repeated with --force" in SE.build_extension_report(res2)


def test_extension_selection_ignores_the_gold_labels_and_follows_the_180_score():
    train, ev, gold, lab = data()
    flipped = gold.copy()
    flipped["owner_label"] = ["risk" if x != "risk" else "concrete" for x in flipped["owner_label"]]
    outs = []
    for g in (gold, flipped):
        f = ext_files()
        res, _, _ = run_ext(f, train, ev, g, lab, signal=9.0)
        outs.append(res)
    a, b = outs
    assert a["selected"] == b["selected"] == SE.GTE and a["gte"]["select"] == b["gte"]["select"] and a["gte"]["select"] > 84.6
    assert a["candidates"][SE.GTE]["gold"] != b["candidates"][SE.GTE]["gold"]  # gold is reported, so it differs; the choice does not
    assert a["candidates"][SE.GTE]["234"] == b["candidates"][SE.GTE]["234"]
    weak, _, _ = run_ext(ext_files(), train, ev, gold, lab, signal=0.0)  # a weak gte: EmbeddingGemma stays selected
    assert weak["selected"] == SE.GEMMA and weak["gte"]["select"] < 84.6
    assert weak["accepted"] and weak["candidates"][SE.GEMMA]["234"][0] == 87.9 and weak["candidates"][SE.GEMMA]["gold"][0] == 75.4
    assert SE.select_amended({"a": {"select": 80.04, "n_params": 5}, "b": {"select": 79.96, "n_params": 3}}) == "b"  # one-decimal tie: the smaller


def test_extension_does_not_modify_earlier_results_and_uses_the_amended_speed_rule():
    train, ev, gold, lab = data()
    f = ext_files()
    before = {k: open(f[k], "rb").read() for k in ("rep", "gj", "dec")}
    res, log, _ = run_ext(f, train, ev, gold, lab, per_s=3.37 * 3600 / 145414)  # about 3.37 h projected: allowed under the 4 h rule
    assert res["gte"]["status"] == "eligible" and "3.4 h" in log
    assert before == {k: open(f[k], "rb").read() for k in ("rep", "gj", "dec")}
    f2 = ext_files()
    res, log, _ = run_ext(f2, train, ev, gold, lab, per_s=0.1)  # 4.04 h projected: excluded, nothing selected from it
    assert res["gte"]["status"] == "excluded (too slow)" and res["selected"] == SE.GEMMA and SE.GTE not in res["candidates"]
    assert json.load(open(f2["ext"]))["gte"]["status"] == "excluded (too slow)"


def test_extension_refuses_other_models_and_changed_stored_values():
    train, ev, gold, lab = data()
    f = ext_files()
    try:
        run_ext(f, train, ev, gold, lab, name="Qwen/Qwen3-Embedding-0.6B")
    except SE.StopRun as e:
        assert "registered list" in str(e)
    else:
        raise AssertionError("must refuse")
    for kw in ({"select_mini": 79.7}, {"select_gemma": 84.5}):
        try:
            SE.read_stored(ext_files(**kw)["rep"], f["gj"])
        except SE.StopRun as e:
            assert "differs from Amendment 1" in str(e)
        else:
            raise AssertionError("must refuse")
    st = SE.read_stored(f["rep"], f["gj"])
    assert st[SE.GEMMA]["234"] == (87.9, 83.4, 92.0) and st[SE.MINILM]["gold"] == (55.3, 40.2, 68.8) and st[SE.GEMMA]["n_params"] == 307581696
    assert SE.GTE not in st and SE.allowed_encoder(SE.GEMMA, f["gj"]) and not SE.allowed_encoder(SE.GTE, f["gj"])
    json.dump({"selected": SE.GTE}, open(f["ext"], "w"))
    assert SE.final_selected(f["gj"], f["ext"]) == SE.GTE and SE.allowed_encoder(SE.GTE, f["gj"], f["ext"]) and not SE.allowed_encoder(SE.GEMMA, f["gj"], f["ext"])


def test_extension_outputs_contain_no_sentence_text_and_mark_gold_report_only():
    train, ev, gold, lab = data()
    f = ext_files()
    res, log, _ = run_ext(f, train, ev, gold, lab, progress=True)
    rep = SE.build_extension_report(res)
    text = log + rep + open(f["ext"]).read()
    for s in list(train["sentence"]) + list(ev["sentence"]):
        assert s not in text
    for k in ("trainsent", "evalsent", "hf_"):
        assert k not in text
    assert "REPORT ONLY" in rep and rep.count("| ") > 6 and SE.MINILM in rep and SE.GEMMA in rep and SE.GTE in rep
    assert "extension run (Amendment 1)" in log and "total elapsed" in log and "ENCODER VERDICT for" in log


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
