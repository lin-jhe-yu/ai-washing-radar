"""Tests for src/classify/embeddings.py and the decision rule. No model download, no network.
Run from the repo root: python tests/test_embeddings.py (or pytest)."""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import numpy as np
import pandas as pd

import embeddings as E
import eval_harness as H
import run_embeddings as RE


class FakeEncoder:
    """Fixed vectors derived from a hash of the sentence; counts calls."""

    def __init__(self):
        self.calls = 0

    def encode(self, sentences):
        self.calls += 1
        out = []
        for s in sentences:
            h = hashlib.sha256(s.encode("utf-8")).digest()
            out.append([b / 255.0 for b in h[:8]])
        return np.array(out)


def test_cache_prevents_second_encoding():
    enc = FakeEncoder()
    with tempfile.TemporaryDirectory() as d:
        a = E.embed_sentences(["one", "two", "one"], enc, cache_dir=d)
        b = E.embed_sentences(["one", "two", "one"], enc, cache_dir=d)
        assert enc.calls == 1 and len(os.listdir(d)) == 1
        assert set(a) == {"one", "two"} and all(np.array_equal(a[k], b[k]) for k in a)


def test_different_sentences_use_a_different_cache_file():
    enc = FakeEncoder()
    with tempfile.TemporaryDirectory() as d:
        E.embed_sentences(["one", "two"], enc, cache_dir=d)
        E.embed_sentences(["one", "three"], enc, cache_dir=d)
        assert enc.calls == 2 and len(os.listdir(d)) == 2


def test_fit_predict_returns_one_label_per_test_row_and_ignores_section():
    df, _ = H.load_eval_data()
    lookup = E.embed_sentences(df["sentence"], FakeEncoder(), cache_dir=tempfile.mkdtemp())
    fn = E.make_fit_predict(lookup)
    s = H.make_splits(df, seeds=(0,))[0]
    train, test = df.iloc[s.train], df.iloc[s.test]
    pred = list(fn(train, test))
    assert len(pred) == len(test) and set(pred) <= set(H.CLASSES)
    changed = test.copy()
    changed["section"] = "Business"
    assert list(fn(train, changed)) == pred


def test_same_split_gives_same_predictions():
    df, _ = H.load_eval_data()
    lookup = E.embed_sentences(df["sentence"], FakeEncoder(), cache_dir=tempfile.mkdtemp())
    fn = E.make_fit_predict(lookup)
    splits = H.make_splits(df, seeds=(0,))
    a = H.oof_predictions(df, fn, splits, 0)
    b = H.oof_predictions(df, fn, splits, 0)
    assert list(a) == list(b)


def test_decision_rule():
    assert RE.decide([4.0] * 10)[0] == "IMPROVED"
    assert RE.decide([2.9] * 10)[0] == "NOT IMPROVED"  # median below +3.0
    assert RE.decide([3.0] * 10)[0] == "IMPROVED"  # exactly at the threshold
    assert RE.decide([5.0] * 7 + [-1.0] * 3)[0] == "NOT IMPROVED"  # positive in only 7 seeds
    assert RE.decide([5.0] * 8 + [-1.0] * 2)[0] == "IMPROVED"  # positive in 8 seeds
    assert RE.decide([5.0] * 9 + [0.0])[0] == "IMPROVED"  # a zero difference is not positive, 9 are
    assert RE.decide([5.0] * 7 + [0.0] * 3)[0] == "NOT IMPROVED"


def test_paired_diffs_in_points():
    d = RE.paired_diffs([{"macro_f1": 0.70}, {"macro_f1": 0.60}], [{"macro_f1": 0.65}, {"macro_f1": 0.65}])
    assert np.allclose(d, [5.0, -5.0])


def test_hard_wrapper_rejects_rows_outside_the_hard_question():
    df, _ = H.load_eval_data()
    lookup = E.embed_sentences(df["sentence"], FakeEncoder(), cache_dir=tempfile.mkdtemp())
    fn = RE.make_fit_predict_hard(lookup)
    try:
        fn(df.iloc[:10], df.iloc[10:20])
    except AssertionError:
        return
    raise AssertionError("expected the hard wrapper to reject Risk Factors rows")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
