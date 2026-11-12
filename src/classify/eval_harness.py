"""Evaluation harness for the sentence classifier (labels: docs/labels/labels_lawrence.csv).

One place for data loading, the grouped splits, the metrics and the cluster bootstrap, so that
every model (floors, rules, TF-IDF, embeddings, LLM) is evaluated in exactly the same way.
Run scripts from the repository root.
"""
from collections import namedtuple

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold

LABEL_PATH = "docs/labels/labels_lawrence.csv"
CLASSES = ["concrete", "vague", "risk"]
CALIBRATION_MAX_ID = 20  # ids 1 to 20 calibrated the labeling guideline
N_SPLITS = 5
SEEDS = tuple(range(10))
N_BOOT = 2000
BOOT_SEED = 0

Split = namedtuple("Split", "seed fold train test")  # train and test are positional row indices


def load_all_rows(path=LABEL_PATH):
    """All rows of the label file, nothing excluded (only for checks, never for evaluation)."""
    return pd.read_csv(path, dtype={"cik": str, "accession": str}, keep_default_na=False)


def load_eval_data(path=LABEL_PATH):
    """Return (df, excluded). df keeps three classes and no calibration rows; labels are not changed."""
    raw = pd.read_csv(path, dtype={"cik": str, "accession": str}, keep_default_na=False)
    assert set(raw["label"]) <= set(CLASSES) | {"not_ai"}, "unexpected label value"
    raw["generic_capability"] = raw["notes"].str.contains("generic_capability", regex=False)
    calibration = raw[raw["id"] <= CALIBRATION_MAX_ID]
    not_ai = raw[raw["label"] == "not_ai"]
    kept = raw[(raw["id"] > CALIBRATION_MAX_ID) & raw["label"].isin(CLASSES)]
    excluded = {
        "calibration_ids": sorted(int(i) for i in calibration["id"]),
        "not_ai_ids": sorted(int(i) for i in not_ai["id"]),
        "not_ai_ids_inside_calibration": sorted(int(i) for i in not_ai["id"] if i <= CALIBRATION_MAX_ID),
    }
    return kept.reset_index(drop=True), excluded


def make_splits(df, seeds=SEEDS, n_splits=N_SPLITS):
    """StratifiedGroupKFold (groups = cik, stratified on label), shuffled, once per seed."""
    splits = []
    for seed in seeds:
        sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        for fold, (train, test) in enumerate(sgkf.split(df, df["label"], groups=df["cik"])):
            splits.append(Split(seed, fold, train, test))
    return splits


def assert_no_group_leak(df, splits):
    """No cik may be in the training and the test part of the same fold; each row is tested once per seed."""
    for s in splits:
        shared = set(df["cik"].iloc[s.train]) & set(df["cik"].iloc[s.test])
        assert not shared, f"LEAK: seed {s.seed} fold {s.fold} cik {sorted(shared)}"
    for seed in sorted({s.seed for s in splits}):
        tested = np.concatenate([s.test for s in splits if s.seed == seed])
        assert len(tested) == len(df) and len(set(tested)) == len(df), f"seed {seed}: rows not tested exactly once"


def oof_predictions(df, fit_predict, splits, seed):
    """Out-of-fold predictions for one seed. fit_predict(train_df, test_df) must learn from train_df only."""
    pred = np.empty(len(df), dtype=object)
    for s in splits:
        if s.seed == seed:
            pred[s.test] = list(fit_predict(df.iloc[s.train], df.iloc[s.test]))
    assert all(p is not None for p in pred), "some rows were not predicted"
    return pred


def metrics(y_true, y_pred, classes=CLASSES):
    """Accuracy, macro-F1 and per-class precision, recall, F1 (0 when a class is never predicted)."""
    out = {
        "accuracy": accuracy_score(y_true, y_pred),
        "macro_f1": f1_score(y_true, y_pred, labels=classes, average="macro", zero_division=0),
    }
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, labels=classes, zero_division=0)
    for i, c in enumerate(classes):
        out[f"precision_{c}"], out[f"recall_{c}"], out[f"f1_{c}"] = p[i], r[i], f[i]
    return out


def summarize(per_seed):
    """per_seed: list of metric dicts, one per seed. Returns {metric: (median, min, max)}."""
    return {k: (float(np.median([m[k] for m in per_seed])),
                float(min(m[k] for m in per_seed)),
                float(max(m[k] for m in per_seed))) for k in per_seed[0]}


def cluster_bootstrap(y_true, y_pred, groups, n_boot=N_BOOT, seed=BOOT_SEED, classes=CLASSES):
    """Percentile bootstrap that resamples whole groups (ciks) with replacement, never single sentences.

    Returns {metric: (point, low, high)} for accuracy and macro-F1, with a 95 percent interval.
    """
    t = pd.Categorical(np.asarray(y_true), categories=classes).codes
    p = pd.Categorical(np.asarray(y_pred), categories=classes).codes
    g, uniq = pd.factorize(np.asarray(groups))
    k = len(classes)
    conf = np.zeros((len(uniq), k, k))
    np.add.at(conf, (g, t, p), 1)

    def stats(c):  # c: (..., k, k) confusion matrices, rows = true, columns = predicted
        tp = np.diagonal(c, axis1=-2, axis2=-1)
        fp, fn = c.sum(axis=-2) - tp, c.sum(axis=-1) - tp
        den = 2 * tp + fp + fn
        f1 = np.divide(2 * tp, den, out=np.zeros_like(den, dtype=float), where=den > 0)
        return tp.sum(axis=-1) / c.sum(axis=(-2, -1)), f1.mean(axis=-1)

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    acc, f1 = stats(conf[draws].sum(axis=1))
    acc0, f10 = stats(conf.sum(axis=0))
    res = {}
    for name, point, dist in (("accuracy", acc0, acc), ("macro_f1", f10, f1)):
        res[name] = (float(point), float(np.percentile(dist, 2.5)), float(np.percentile(dist, 97.5)))
    return res
