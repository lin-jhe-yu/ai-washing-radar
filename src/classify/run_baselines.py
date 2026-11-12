"""Rule and TF-IDF baselines evaluated with the grouped harness and compared with the floors.

Run from the repository root: python src/classify/run_baselines.py
Prints the tables and saves them to docs/results/baselines.md. Every number is measured (M).
Nothing is tuned: the settings are fixed in baselines.py.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import eval_harness as H
import run_floors as R

OUT_PATH = "docs/results/baselines.md"
MODELS = [
    ("majority class (floor)", R.fit_predict_majority),
    ("section rule (floor)", R.fit_predict_section_rule),
    ("A rule (unfitted)", B.fit_predict_rule),
    ("B TF-IDF + LR, text", B.fit_predict_tfidf),
    ("C TF-IDF + LR, text + section", B.fit_predict_tfidf_section),
]
pct = R.pct


def evaluate(df, splits, fn, classes):
    per_seed, oof0 = [], None
    for seed in H.SEEDS:
        oof = H.oof_predictions(df, fn, splits, seed)
        per_seed.append(H.metrics(df["label"], oof, classes))
        if seed == H.SEEDS[0]:
            oof0 = oof
    boot = H.cluster_bootstrap(df["label"], oof0, df["cik"], classes=classes)
    return per_seed, H.summarize(per_seed), boot


def metric_rows(classes):
    return ["accuracy", "macro_f1"] + [f"{m}_{c}" for c in classes for m in ("precision", "recall", "f1")]


def tables(results, classes):
    names = list(results)
    out = ["| metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for m in metric_rows(classes):
        cells = []
        for n in names:
            med, lo, hi = results[n][1][m]
            cells.append(f"{pct(med)} [{pct(lo)} to {pct(hi)}]")
        out.append(f"| {m} | " + " | ".join(cells) + " |")
    out += ["", "| model | accuracy [95% interval] | macro-F1 [95% interval] |", "|---|---|---|"]
    for n in names:
        b = results[n][2]
        out.append(f"| {n} | " + " | ".join(f"{pct(b[k][0])} [{pct(b[k][1])} to {pct(b[k][2])}]" for k in ("accuracy", "macro_f1")) + " |")
    return out


def top_words(df, k=20):
    """Descriptive only: model B trained on all rows; coefficient of concrete minus coefficient of vague."""
    model = B.build_model(False).fit(df, df["label"])
    clf = model.named_steps["clf"]
    words = model.named_steps["features"].get_feature_names_out()
    words = [w.split("__", 1)[1] for w in words]
    cls = list(clf.classes_)
    diff = clf.coef_[cls.index("concrete")] - clf.coef_[cls.index("vague")]
    order = np.argsort(diff)
    return [(words[i], diff[i]) for i in order[::-1][:k]], [(words[i], diff[i]) for i in order[:k]]


def build_report():
    df, _ = H.load_eval_data()
    splits = H.make_splits(df)
    H.assert_no_group_leak(df, splits)
    lines = ["# Rule and TF-IDF baselines on the labels (grouped evaluation, untuned)", "",
             "All numbers are measured (M). Values are percentages. Learned models are fitted on the training part of each fold only "
             "(vectorizer and encoder are inside the pipeline). Same 5 folds and 10 seeds as the floors.", "",
             "## Fixed settings (no tuning)", "",
             f"- TF-IDF: {B.TFIDF_SETTINGS}.",
             f"- Logistic regression: {B.LOGREG_SETTINGS}.",
             "- Rule A patterns (written in baselines.py, not tuned on the labels): " + ", ".join(n for n, _ in B.RULE_PATTERNS)
             + ". A sentence that matches any pattern is concrete; otherwise it is risk in Risk Factors and vague elsewhere. "
             "Reading of the task text: the concrete test comes first, so a Risk Factors sentence with a number is concrete.", ""]

    results = {n: evaluate(df, splits, fn, H.CLASSES) for n, fn in MODELS}
    lines += [f"## Three classes, n = {len(df)} (median over {len(H.SEEDS)} seeds [min to max])", ""]
    lines += tables(results, H.CLASSES)
    lines += ["", "Rule A and the floors do not depend on the random split, so their range over seeds is zero; "
                  "the bootstrap interval (seed 0 predictions only, so its point value can differ from the median) is the honest uncertainty. Precision, recall and F1 of a class that is never predicted are 0 here.", ""]

    ref = results["section rule (floor)"][0]
    lines += ["## Paired difference in macro-F1 per seed (model minus section rule)", "",
              "| seed | " + " | ".join(f"{n} minus section rule" for n in ("B", "C")) + " |", "|---|---|---|"]
    diffs = {}
    for key, name in (("B", "B TF-IDF + LR, text"), ("C", "C TF-IDF + LR, text + section")):
        diffs[key] = [100 * (m["macro_f1"] - r["macro_f1"]) for m, r in zip(results[name][0], ref)]
    for i, seed in enumerate(H.SEEDS):
        lines.append(f"| {seed} | {diffs['B'][i]:+.1f} | {diffs['C'][i]:+.1f} |")
    lines += ["| **median** | " + " | ".join(f"**{np.median(diffs[k]):+.1f}**" for k in ("B", "C")) + " |",
              "| min to max | " + " | ".join(f"{min(diffs[k]):+.1f} to {max(diffs[k]):+.1f}" for k in ("B", "C")) + " |",
              "", "Units: percentage points of macro-F1. The section rule is the same in every seed, so the spread comes from the learned model. "
              "With n = 234 from 97 companies this is a small sample; read it together with the bootstrap intervals above.", ""]

    dfd = B.hard_subset(df)
    splits_d = H.make_splits(dfd)
    H.assert_no_group_leak(dfd, splits_d)
    resd = {"D TF-IDF + LR, text + section": evaluate(dfd, splits_d, B.fit_predict_hard, B.HARD_CLASSES),
            "majority of training part (floor)": evaluate(dfd, splits_d, B.fit_predict_hard_majority, B.HARD_CLASSES)}
    lines += [f"## Hard question: Business and MD&A rows, concrete versus vague (separate table), n = {len(dfd)}", "",
              f"- {dfd['cik'].nunique()} companies; classes: " + ", ".join(f"{c} {int((dfd['label'] == c).sum())}" for c in B.HARD_CLASSES)
              + "; sections: " + ", ".join(f"{s} {int((dfd['section'] == s).sum())}" for s in B.HARD_SECTIONS) + ".",
              f"- Macro-F1 here averages two classes. Splits are made again on this subset ({H.N_SPLITS} folds, seeds {H.SEEDS[0]} to {H.SEEDS[-1]}). "
              "The floor is section-agnostic: the majority class of the training part.", ""]
    lines += tables(resd, B.HARD_CLASSES) + [""]
    d_acc, f_acc = (resd[k][1]["accuracy"][0] for k in resd)
    d_f1, f_f1 = (resd[k][1]["macro_f1"][0] for k in resd)
    names = list(resd)
    parts = []
    for k, label in (("accuracy", "accuracy"), ("macro_f1", "macro-F1")):
        (_, lo1, hi1), (_, lo2, hi2) = (resd[n][2][k] for n in names)
        parts.append(f"{label}: D median {pct(resd[names[0]][1][k][0])}, floor median {pct(resd[names[1]][1][k][0])}, "
                     f"bootstrap intervals {'overlap' if max(lo1, lo2) <= min(hi1, hi2) else 'do not overlap'}")
    lines += ["; ".join(parts) + ". Few rows and companies: treat as indicative only.", ""]

    pos, neg = top_words(df)
    lines += ["## Descriptive only, not an evaluation result", "",
              "Model B trained on all rows (no split). Coefficient of concrete minus coefficient of vague; word or two-word phrase and value.", "",
              "| toward concrete | toward vague |", "|---|---|"]
    for (wp, vp), (wn, vn) in zip(pos, neg):
        lines.append(f"| {wp} ({vp:+.2f}) | {wn} ({vn:+.2f}) |")
    lines += ["", "## What this says and does not say", "",
              "These are untuned baselines on a small labeled set. No embeddings, no LLM, no tuning. "
              "They show how far words alone get against the section rule; they do not show how a better model will do.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    report = build_report()
    print(report)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(report)
