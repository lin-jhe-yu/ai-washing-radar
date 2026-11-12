"""Tests for src/classify/eval_harness.py and the floors. Run from the repo root: python tests/test_eval_harness.py (or pytest)."""
import sys

sys.path.insert(0, "src/classify")
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score

import eval_harness as H
import run_floors as R

DF, EXCL = H.load_eval_data()
SPLITS = H.make_splits(DF)


def test_data_after_exclusions():
    assert set(DF["label"]) == set(H.CLASSES)
    assert DF["id"].min() > H.CALIBRATION_MAX_ID
    assert not DF["id"].duplicated().any()
    assert len(DF) == 256 - 20 - len([i for i in EXCL["not_ai_ids"] if i not in EXCL["not_ai_ids_inside_calibration"]])
    assert len(DF) == 234  # current label file; update when the labels change


def test_generic_capability_flag_matches_notes():
    assert (DF["generic_capability"] == DF["notes"].str.contains("generic_capability")).all()
    assert int(DF["generic_capability"].sum()) == 17


def test_ten_seeds_five_folds():
    assert len(SPLITS) == len(H.SEEDS) * H.N_SPLITS == 50
    assert {s.seed for s in SPLITS} == set(H.SEEDS)


def test_no_cik_in_both_train_and_test_for_every_fold_and_seed():
    H.assert_no_group_leak(DF, SPLITS)
    for s in SPLITS:
        assert set(DF["cik"].iloc[s.train]).isdisjoint(set(DF["cik"].iloc[s.test]))


def test_leak_check_catches_a_leak():
    bad = [H.Split(0, 0, np.arange(len(DF)), np.arange(5))]
    try:
        H.assert_no_group_leak(DF, bad)
    except AssertionError as e:
        assert "LEAK" in str(e)
    else:
        raise AssertionError("a leaking split was not detected")


def test_splits_are_deterministic():
    again = H.make_splits(DF)
    assert all((a.test == b.test).all() and (a.train == b.train).all() for a, b in zip(SPLITS, again))


def test_every_class_is_in_every_training_part():
    for s in SPLITS:
        assert set(DF["label"].iloc[s.train]) == set(H.CLASSES)


def test_majority_floor_uses_the_training_part_only():
    train = pd.DataFrame({"label": ["vague", "vague", "risk"], "section": ["Business"] * 3})
    test = pd.DataFrame({"label": ["risk"] * 5, "section": ["Business"] * 5})
    assert R.fit_predict_majority(train, test) == ["vague"] * 5


def test_section_rule_and_its_fallback():
    train = pd.DataFrame({"label": ["concrete", "concrete", "risk", "risk", "risk", "vague"],
                          "section": ["Business", "Business", "Risk Factors", "Risk Factors", "Risk Factors", "Risk Factors"]})
    test = pd.DataFrame({"label": ["x"] * 3, "section": ["Business", "Risk Factors", "MD&A"]})
    # MD&A is missing in training: the overall majority (risk) is used
    assert R.fit_predict_section_rule(train, test) == ["concrete", "risk", "risk"]


def test_majority_tie_is_deterministic():
    assert R.majority_class(pd.Series(["vague", "concrete", "vague", "concrete"])) == "concrete"


def test_oof_predictions_cover_every_row_once():
    pred = H.oof_predictions(DF, R.fit_predict_majority, SPLITS, seed=0)
    assert len(pred) == len(DF) and all(p in H.CLASSES for p in pred)


def test_bootstrap_point_estimate_equals_sklearn():
    pred = H.oof_predictions(DF, R.fit_predict_section_rule, SPLITS, seed=0)
    b = H.cluster_bootstrap(DF["label"], pred, DF["cik"], n_boot=200)
    assert abs(b["accuracy"][0] - accuracy_score(DF["label"], pred)) < 1e-12
    assert abs(b["macro_f1"][0] - f1_score(DF["label"], pred, labels=H.CLASSES, average="macro", zero_division=0)) < 1e-12
    assert all(lo <= hi for _, lo, hi in b.values())


def test_bootstrap_is_reproducible():
    pred = H.oof_predictions(DF, R.fit_predict_majority, SPLITS, seed=0)
    assert H.cluster_bootstrap(DF["label"], pred, DF["cik"], n_boot=100) == H.cluster_bootstrap(DF["label"], pred, DF["cik"], n_boot=100)


def test_bootstrap_resamples_companies_not_sentences():
    # one company only: resampling companies cannot change anything, resampling sentences would
    y = ["concrete", "vague", "risk"] * 20
    p = ["concrete", "risk", "risk", "vague", "vague", "risk"] * 10
    b = H.cluster_bootstrap(y, p, ["same"] * 60, n_boot=300)
    for point, lo, hi in b.values():
        assert lo == hi == point


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok  ", fn.__name__)
    print(f"{len(fns)} tests passed")
