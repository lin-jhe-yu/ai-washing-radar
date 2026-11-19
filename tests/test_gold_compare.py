"""Tests for src/classify/gold_compare.py with synthetic data only (never touches data/gold). Run: python tests/test_gold_compare.py"""
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score, f1_score

import gold_compare as GCmp

C3 = GCmp.CLASSES3


def test_stats_match_sklearn():
    rng = np.random.default_rng(1)
    t = rng.choice(GCmp.CLASSES4, 60)
    p = rng.choice(GCmp.CLASSES4, 60)
    s = GCmp.point_stats(t, p, GCmp.CLASSES4)
    assert abs(s["kappa"] - cohen_kappa_score(t, p, labels=GCmp.CLASSES4)) < 1e-12
    assert abs(s["accuracy"] - (t == p).mean()) < 1e-12
    assert abs(s["macro_f1"] - f1_score(t, p, labels=GCmp.CLASSES4, average="macro", zero_division=0)) < 1e-12


def test_bootstrap_resamples_whole_companies_and_is_reproducible():
    t = np.array(["concrete", "vague", "risk"] * 8, dtype=object)
    p = t.copy()
    p[::5] = "vague"
    groups = [str(i // 3) for i in range(24)]
    a, _ = GCmp.cluster_boot(groups, {"x": (t, p)}, C3, n_boot=200)
    b, _ = GCmp.cluster_boot(groups, {"x": (t, p)}, C3, n_boot=200)
    assert a == b
    pt, lo, hi = a["x"]["accuracy"]
    assert lo <= pt <= hi or abs(pt - lo) < 0.2
    # one company only: every resample equals the sample, so the interval collapses to the point value
    one, _ = GCmp.cluster_boot(["a"] * 24, {"x": (t, p)}, C3, n_boot=50)
    assert one["x"]["accuracy"][1] == one["x"]["accuracy"][2] == one["x"]["accuracy"][0]


def make_files(d, owner, n=54, bad_eval_id=False, bad_hash=False):
    sheet = pd.DataFrame({"gold_id": range(1, n + 1), "section": "Business", "sentence": "synthetic", "label": owner, "note": ""})
    key = pd.DataFrame({"gold_id": range(1, n + 1), "eval_id": [100 + i for i in range(n)], "cik": [str(i % 9) for i in range(n)],
                        "existing_label": ["concrete", "vague", "risk"] * (n // 3), "provenance": "claude_only"})
    if bad_eval_id:
        key.loc[3, "eval_id"] = 99999
    sp, kp = os.path.join(d, "sheet.csv"), os.path.join(d, "key.csv")
    sheet.to_csv(sp, index=False)
    key.to_csv(kp, index=False)
    ev = pd.DataFrame({"id": [100 + i for i in range(n)], "cik": key["cik"], "label": key["existing_label"]})
    return sp, kp, ev


def owner_labels(n=54):
    lab = ["concrete", "vague", "risk"] * (n // 3)
    lab[0], lab[1] = "not_ai", "not_ai"
    lab[5] = "vague"  # one real disagreement (existing risk -> owner vague)
    return lab


def test_load_gold_joins_and_stops_on_missing_eval_id():
    with tempfile.TemporaryDirectory() as d:
        sp, kp, ev = make_files(d, owner_labels())
        g = GCmp.load_gold(sp, kp, ev, check_hash=None)
        assert len(g) == 54 and list(g["gold_id"]) == list(range(1, 55))
        a = GCmp.analyse(g, {int(i): "concrete" for i in ev["id"]}, {s: np.array(["vague"] * 54, dtype=object) for s in range(10)}, ev)
        assert a["n3"] == 52 and a["disagree_n"] == 3  # two not_ai rows and one real disagreement
        assert a["disagree_pairs"][("vague", "not_ai")] == [2] and a["disagree_pairs"][("concrete", "not_ai")] == [1]
        text = GCmp.build_report(a)
        assert "synthetic" not in text and "GOLD RULE" in text
        sp2, kp2, ev2 = make_files(d, owner_labels(), bad_eval_id=True)
        try:
            GCmp.load_gold(sp2, kp2, ev2, check_hash=None)
        except GCmp.StopRun as e:
            assert "not in the evaluation set" in str(e)
        else:
            raise AssertionError("should stop")
        try:
            GCmp.load_gold(sp, kp, ev, check_hash="0" * 64)
        except GCmp.StopRun as e:
            assert "sha256" in str(e)
        else:
            raise AssertionError("should stop")


def test_rule_flags_a_big_drop():
    with tempfile.TemporaryDirectory() as d:
        sp, kp, ev = make_files(d, owner_labels())
        g = GCmp.load_gold(sp, kp, ev, check_hash=None)
        perfect = {int(r.eval_id): r.existing_label for r in g.itertuples()}  # Gemini equals the existing labels
        b = {s: np.array(list(ev["label"]), dtype=object) for s in range(10)}
        a = GCmp.analyse(g, perfect, b, ev)
        assert abs(a["gemini_existing"]["macro_f1"] - 1.0) < 1e-12
        assert a["rule_drop_points"] == 100 * (1 - a["gemini_owner"]["macro_f1"])


def test_model_e_cache_only_and_section():
    import tempfile as tf
    import embeddings as E
    with tf.TemporaryDirectory() as d:
        sp, kp, ev = make_files(d, owner_labels())
        ev["sentence"] = [f"synthetic sentence {i}" for i in ev["id"]]
        g = GCmp.load_gold(sp, kp, ev, check_hash=None)
        try:
            GCmp.model_e_oof(ev, cache_dir=d, reference=None)
        except GCmp.StopRun as e:
            assert "cache miss" in str(e)
        else:
            raise AssertionError("must not encode")
        rng = np.random.default_rng(0)
        np.save(E._cache_path(list(ev["sentence"]), E.MODEL_NAME, d), rng.normal(size=(54, 8)))
        preds = GCmp.model_e_oof(ev, cache_dir=d, reference=None)
        assert set(preds) == set(range(10)) and all(len(v) == 54 for v in preds.values())
        r = GCmp.analyse_model_e(g, preds, ev)
        text = GCmp.build_model_e_section(r)
        assert r["n3"] == 52 and "not pre-registered" in text and text.startswith(GCmp.POSTHOC_HEADING) and "synthetic" not in text


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
