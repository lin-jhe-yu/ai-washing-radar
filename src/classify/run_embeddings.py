"""Model E (frozen MiniLM embeddings + logistic regression) evaluated with the grouped harness and compared with model B.

Run from the repository root: python src/classify/run_embeddings.py
Prints the report and saves it to docs/results/embeddings.md. Every number is measured (M). Nothing is tuned.
The decision rule below is fixed before any run and must not change after seeing results.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import embeddings as E
import eval_harness as H
import run_baselines as RB
import run_floors as R

OUT_PATH = "docs/results/embeddings.md"
EXPECTED_ROWS = 234
# Decision rule (fixed before any run)
IMPROVE_MIN_MEDIAN_PP = 3.0  # median paired macro-F1 difference E minus B, percentage points
IMPROVE_MIN_SEEDS = 8  # seeds (of 10) in which the difference must be positive
HARD_FLOOR_ACCURACY_PCT = 56.9  # reference floor from docs/results/baselines.md
pct = R.pct

NAME_B = "B TF-IDF + LR, text"
NAME_E = "E MiniLM + LR, text"
NAME_RULE = "section rule (floor)"


def paired_diffs(model, reference):
    """Per-seed macro-F1 difference in percentage points; model and reference are lists of metric dicts."""
    return [100 * (m["macro_f1"] - r["macro_f1"]) for m, r in zip(model, reference)]


def decide(diffs):
    """Return (verdict, median, n_positive). A decision rule, not a significance test."""
    median = float(np.median(diffs))
    n_pos = int(sum(d > 0 for d in diffs))
    improved = median >= IMPROVE_MIN_MEDIAN_PP and n_pos >= IMPROVE_MIN_SEEDS
    return ("IMPROVED" if improved else "NOT IMPROVED"), median, n_pos


def make_fit_predict_hard(lookup):
    inner = E.make_fit_predict(lookup)

    def fit_predict(train, test):
        for part in (train, test):
            assert part["section"].isin(B.HARD_SECTIONS).all() and part["label"].isin(B.HARD_CLASSES).all()
        return inner(train, test)
    return fit_predict


def build_report(encoder=None):
    df, _ = H.load_eval_data()
    assert len(df) == EXPECTED_ROWS, f"expected {EXPECTED_ROWS} evaluation rows, got {len(df)}"
    splits = H.make_splits(df)
    H.assert_no_group_leak(df, splits)
    encoder = encoder or E.SentenceEncoder()
    lookup = E.embed_sentences(df["sentence"], encoder)
    versions = E.library_versions()

    models = [(NAME_RULE, R.fit_predict_section_rule), (NAME_B, B.fit_predict_tfidf), (NAME_E, E.make_fit_predict(lookup))]
    results = {n: RB.evaluate(df, splits, fn, H.CLASSES) for n, fn in models}

    lines = ["# Embeddings + logistic regression (model E) against model B (grouped evaluation, untuned)", "",
             "All numbers are measured (M). Values are percentages. Same 234 evaluation sentences, same grouped 5-fold CV by cik, "
             "same 10 seeds and same cluster bootstrap as docs/results/baselines.md.", "",
             "## Fixed settings (no tuning)", "",
             f"- Encoder: {versions['model']}, device {E.DEVICE}, batch size {E.BATCH_SIZE}, normalize_embeddings=True; frozen, not fine-tuned. Text only, no section feature.",
             f"- Versions: sentence-transformers {versions['sentence-transformers']}, torch {versions['torch']}.",
             f"- Logistic regression (same as model B): {B.LOGREG_SETTINGS}.",
             f"- Embedding cache: {E.CACHE_DIR}/ (git-ignored).", "",
             "## Decision rule (fixed before any run)", "",
             f"- IMPROVED if the median paired macro-F1 difference E minus B is at least +{IMPROVE_MIN_MEDIAN_PP:.1f} points "
             f"AND it is positive in at least {IMPROVE_MIN_SEEDS} of the {len(H.SEEDS)} seeds. Otherwise NOT IMPROVED.",
             "- This is a decision rule, not a significance test.", "",
             f"## Three classes, n = {len(df)} (median over {len(H.SEEDS)} seeds [min to max])", ""]
    lines += RB.tables(results, H.CLASSES)
    lines += ["", "The bootstrap interval uses seed 0 predictions only, so its point value can differ from the median.", ""]

    ref = results[NAME_RULE][0]
    d_eb = paired_diffs(results[NAME_E][0], results[NAME_B][0])
    d_er = paired_diffs(results[NAME_E][0], ref)
    d_br = paired_diffs(results[NAME_B][0], ref)
    lines += ["## Paired difference in macro-F1 per seed", "",
              "| seed | E minus B | E minus section rule | B minus section rule (reference) |", "|---|---|---|---|"]
    for i, seed in enumerate(H.SEEDS):
        lines.append(f"| {seed} | {d_eb[i]:+.1f} | {d_er[i]:+.1f} | {d_br[i]:+.1f} |")
    lines += ["| **median** | " + " | ".join(f"**{np.median(d):+.1f}**" for d in (d_eb, d_er, d_br)) + " |",
              "| min to max | " + " | ".join(f"{min(d):+.1f} to {max(d):+.1f}" for d in (d_eb, d_er, d_br)) + " |",
              "", "Units: percentage points of macro-F1.", ""]

    dfd = B.hard_subset(df)
    splits_d = H.make_splits(dfd)
    H.assert_no_group_leak(dfd, splits_d)
    resd = {"E MiniLM + LR, text (hard question)": RB.evaluate(dfd, splits_d, make_fit_predict_hard(lookup), B.HARD_CLASSES),
            "majority of training part (floor)": RB.evaluate(dfd, splits_d, B.fit_predict_hard_majority, B.HARD_CLASSES)}
    e_acc = resd[list(resd)[0]][1]["accuracy"][0]
    lines += [f"## Hard question: Business and MD&A rows, concrete versus vague (report only, not part of the decision rule), n = {len(dfd)}", "",
              f"- {dfd['cik'].nunique()} companies; classes: " + ", ".join(f"{c} {int((dfd['label'] == c).sum())}" for c in B.HARD_CLASSES) + ".",
              "- Splits are made again on this subset; macro-F1 averages two classes.", ""]
    lines += RB.tables(resd, B.HARD_CLASSES)
    lines += ["", f"E median accuracy {pct(e_acc)} against the {HARD_FLOOR_ACCURACY_PCT:.1f}% floor "
                  f"({'above' if 100 * e_acc > HARD_FLOOR_ACCURACY_PCT else 'not above'} it). Few rows and companies: indicative only.", ""]

    verdict, median, n_pos = decide(d_eb)
    lines += ["## Decision", "",
              f"Median E minus B: {median:+.1f} points; positive in {n_pos} of {len(H.SEEDS)} seeds "
              f"(rule: at least +{IMPROVE_MIN_MEDIAN_PP:.1f} and at least {IMPROVE_MIN_SEEDS} seeds).", "",
              f"EMBEDDINGS DECISION: {verdict}", "",
              "## What this says and does not say", "",
              "One frozen encoder, one classifier, no tuning, n = 234 from 97 companies. The result compares two untuned models "
              "on a small labeled set; it does not show how a tuned model or an LLM would do.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    report = build_report()
    print(report)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(report)
