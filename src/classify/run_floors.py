"""Two floor baselines on the 256 labels, evaluated with the grouped harness (nothing is trained).

Run from the repository root: python src/classify/run_floors.py
Prints the tables and saves them to docs/results/floors.md. Every number is measured (M).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_harness as H

OUT_PATH = "docs/results/floors.md"


def majority_class(labels):
    """Most frequent class; ties go to the first class in alphabetical order, so the result is deterministic."""
    counts = labels.value_counts()
    return sorted(c for c in counts.index if counts[c] == counts.max())[0]


def fit_predict_majority(train, test):
    return [majority_class(train["label"])] * len(test)


def fit_predict_section_rule(train, test):
    overall = majority_class(train["label"])
    rule = {sec: majority_class(g["label"]) for sec, g in train.groupby("section")}
    return [rule.get(s, overall) for s in test["section"]]


FLOORS = [("majority class", fit_predict_majority), ("section rule", fit_predict_section_rule)]
METRIC_ROWS = ["accuracy", "macro_f1"] + [f"{m}_{c}" for c in H.CLASSES for m in ("precision", "recall", "f1")]


def pct(x):
    return f"{100 * x:.1f}"


def build_report():
    df, excl = H.load_eval_data()
    splits = H.make_splits(df)
    H.assert_no_group_leak(df, splits)
    lines = ["# Floor baselines on the 256 labels (grouped evaluation, nothing trained)", "",
             "All numbers are measured (M). Values are percentages. The floors learn only from the training part of each fold.", ""]

    lines += ["## Data", "",
              f"- Final n = {len(df)} sentences from {df['cik'].nunique()} companies (groups = cik) and {df['accession'].nunique()} filings.",
              f"- Excluded: ids 1 to 20 (calibration, {len(excl['calibration_ids'])} rows); label not_ai, ids {excl['not_ai_ids']} "
              f"(inside ids 1 to 20: {excl['not_ai_ids_inside_calibration'] or 'none'}).",
              f"- Classes: " + ", ".join(f"{c} {int((df['label'] == c).sum())}" for c in H.CLASSES) + ".",
              f"- Sections: " + ", ".join(f"{s} {int(n)}" for s, n in df["section"].value_counts().items()) + ".",
              f"- Rows tagged generic_capability: {int(df['generic_capability'].sum())} (labels used as they stand).",
              f"- Splits: StratifiedGroupKFold, {H.N_SPLITS} folds, shuffle, groups = cik, stratified on label, seeds {H.SEEDS[0]} to {H.SEEDS[-1]}.", ""]

    results = {}
    for name, fn in FLOORS:
        per_seed, oof0 = [], None
        for seed in H.SEEDS:
            oof = H.oof_predictions(df, fn, splits, seed)
            per_seed.append(H.metrics(df["label"], oof))
            if seed == H.SEEDS[0]:
                oof0 = oof
        results[name] = (H.summarize(per_seed), H.cluster_bootstrap(df["label"], oof0, df["cik"]))

    lines += [f"## Out-of-fold metrics: median over {len(H.SEEDS)} seeds [min to max]", "",
              "| metric | " + " | ".join(n for n, _ in FLOORS) + " |", "|---|" + "---|" * len(FLOORS)]
    for m in METRIC_ROWS:
        cells = []
        for name, _ in FLOORS:
            med, lo, hi = results[name][0][m]
            cells.append(f"{pct(med)} [{pct(lo)} to {pct(hi)}]")
        lines.append(f"| {m} | " + " | ".join(cells) + " |")
    lines += ["", "Precision, recall and F1 of a class that is never predicted are 0 by definition here."]
    if all(lo == hi for name, _ in FLOORS for _, lo, hi in results[name][0].values()):
        lines += ["", f"Every range is zero: the training majority never changes between folds and seeds, so both floors predict identically "
                      f"in all {len(H.SEEDS)} seeds. The spread over seeds says nothing for these floors; the uncertainty is in the bootstrap below."]
    lines += [""]

    lines += [f"## Cluster bootstrap over ciks ({H.N_BOOT} resamples, seed {H.BOOT_SEED}), out-of-fold predictions of seed {H.SEEDS[0]}", "",
              "95 percent percentile interval; whole companies are resampled, not sentences.", "",
              "| floor | accuracy [95% interval] | macro-F1 [95% interval] |", "|---|---|---|"]
    for name, _ in FLOORS:
        b = results[name][1]
        lines.append(f"| {name} | " + " | ".join(f"{pct(b[k][0])} [{pct(b[k][1])} to {pct(b[k][2])}]" for k in ("accuracy", "macro_f1")) + " |")

    allrows = H.load_all_rows()
    acc_all = float((allrows["label"] == fit_predict_section_rule(allrows, allrows)).mean())
    acc_kept = H.metrics(df["label"], fit_predict_section_rule(df, df))["accuracy"]
    lines += ["", "## Check only, NOT a held-out result", "",
              f"The section rule learned and evaluated on the same rows, no split: accuracy {pct(acc_all)} on all {len(allrows)} rows "
              f"(all four labels, nothing excluded), and {pct(acc_kept)} on the {len(df)} rows used above. "
              "This only checks the earlier arithmetic estimate of about 68.4 percent; it is an in-sample number and says nothing about generalization.", "",
              "## What this says and does not say", "",
              "Nothing has been trained. The floors say how much a model must beat; they say nothing about how a model will do.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    report = build_report()
    print(report)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(report)
