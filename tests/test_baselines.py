"""Tests for src/classify/baselines.py. Run from the repo root: python tests/test_baselines.py (or pytest)."""
import re
import sys

sys.path.insert(0, "src/classify")
import pandas as pd

import baselines as B
import eval_harness as H

DF, _ = H.load_eval_data()
SPLITS = H.make_splits(DF)


def _words(sentences):
    return {w for s in sentences for w in re.findall(r"(?u)\b\w\w+\b", s.lower())}


def test_vectorizer_is_fitted_inside_the_fold():
    checked = 0
    for s in SPLITS:
        if s.seed != 0:
            continue
        train, test = DF.iloc[s.train], DF.iloc[s.test]
        model = B.build_model(True).fit(train, train["label"])
        vocab = B.vocabulary(model)
        train_words = _words(train["sentence"])
        only_test = _words(test["sentence"]) - train_words
        assert only_test, "fold has no test-only word, the check would be empty"
        assert not (only_test & {w for k in vocab for w in k.split()}), "a test-only word is in the vocabulary"
        assert {w for k in vocab for w in k.split()} <= train_words
        checked += 1
    assert checked == H.N_SPLITS


def test_vocabulary_of_synthetic_example():
    train = pd.DataFrame({"sentence": ["alpha beta", "alpha beta gamma", "beta gamma"], "section": ["Business"] * 3,
                          "label": ["vague", "concrete", "vague"]})
    model = B.build_model(False).fit(train, train["label"])
    assert "zebra" not in B.vocabulary(model)
    model.predict(pd.DataFrame({"sentence": ["zebra alpha"], "section": ["Business"]}))
    assert "zebra" not in B.vocabulary(model)  # predicting does not grow the vocabulary


def test_rule_never_reads_the_label():
    no_label = DF[["sentence", "section"]]
    a = B.fit_predict_rule(None, no_label)  # works without any label column and without training data
    shuffled = DF.assign(label=DF["label"].sample(frac=1, random_state=1).values)
    assert a == B.fit_predict_rule(shuffled, shuffled)
    assert a == B.fit_predict_rule(DF.assign(label="vague"), DF.assign(label="risk"))


def test_rule_behaviour():
    assert B.rule_label("We launched a tool.", "Business") == "concrete"
    assert B.rule_label("Revenue grew 12% with AI.", "MD&A") == "concrete"
    assert B.rule_label("We use ChatGPT.", "Business") == "concrete"
    assert B.rule_label("We use AI in many ways.", "Business") == "vague"
    assert B.rule_label("AI may harm us.", "Risk Factors") == "risk"


def test_model_d_uses_only_business_and_mdna_rows():
    d = B.hard_subset(DF)
    assert set(d["section"]) <= set(B.HARD_SECTIONS) and set(d["label"]) == set(B.HARD_CLASSES)
    assert len(d) == int((DF["section"].isin(B.HARD_SECTIONS) & DF["label"].isin(B.HARD_CLASSES)).sum())
    splits = H.make_splits(d)
    H.assert_no_group_leak(d, splits)
    pred = H.oof_predictions(d, B.fit_predict_hard, splits, seed=0)
    assert set(pred) <= set(B.HARD_CLASSES)
    try:
        B.fit_predict_hard(DF, DF)  # contains Risk Factors rows and the risk class
    except AssertionError:
        pass
    else:
        raise AssertionError("model D accepted rows outside Business and MD&A")


def test_no_group_leak_for_model_oof():
    pred = H.oof_predictions(DF, B.fit_predict_tfidf, SPLITS, seed=0)
    assert len(pred) == len(DF) and set(pred) <= set(H.CLASSES)


def test_two_class_metrics_average_two_classes():
    m = H.metrics(["concrete", "vague"], ["concrete", "concrete"], B.HARD_CLASSES)
    assert abs(m["macro_f1"] - (2 / 3 + 0) / 2) < 1e-12


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok  ", fn.__name__)
    print(f"{len(fns)} tests passed")
