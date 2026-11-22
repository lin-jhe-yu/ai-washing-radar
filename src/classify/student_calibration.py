"""Calibration and routing report for the student (descriptive only; no decision rule, nothing is selected or changed).

Run from the repository root (needs the selected encoder's model files; no API call; Gemini labels come from the cache only):
  python src/classify/student_calibration.py          # writes docs/results/student_calibration.md, prints aggregates only
The encoder is read from docs/results/student_encoders_extension.json, the registered student is trained on the batch 1 teacher labels
exactly as in student_apply.py (same functions, same settings, same leak assertion), and class probabilities are predicted for the 234
evaluation sentences. The report shows how reliable the maximum predicted probability is, so the owner can later decide whether
low-confidence sentences should be re-checked by Gemini. Sentence text is never printed or written.
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import embeddings as E
import eval_harness as H
import gold_compare as GCmp
import llm_gemini as G
import student as S
import student_apply as SA
import student_encoders as SE
import teacher_sample as TS

OUT_PATH = "docs/results/student_calibration.md"
CLASSES = H.CLASSES
INVALID = "invalid"
BIN_EDGES = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0 + 1e-9)
BIN_NAMES = ("below 0.5", "0.5 to 0.6", "0.6 to 0.7", "0.7 to 0.8", "0.8 to 0.9", "at least 0.9")
THRESHOLDS = (0.5, 0.6, 0.7)
USD_PER_SENTENCE = 0.000714  # measured with --measure on 2026-11-21 (decisions.md)
N_FLOOR = 145414
N_BUSINESS_MDA = 64451


class StopRun(Exception):
    pass


pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}"


def bin_index(pmax):
    """Bin of each maximum probability: 0 below 0.5, 1 from 0.5 to below 0.6, ... 5 at least 0.9."""
    return np.digitize(np.asarray(pmax), BIN_EDGES[1:-1], right=False)


def calibration_table(pmax, correct):
    """Rows per bin: n, accuracy and mean confidence (None for an empty bin), plus the expected calibration error over these bins."""
    b = bin_index(pmax)
    pmax, correct = np.asarray(pmax, dtype=float), np.asarray(correct, dtype=float)
    rows, ece, n = [], 0.0, len(pmax)
    for k, name in enumerate(BIN_NAMES):
        m = b == k
        if m.sum() == 0:
            rows.append({"bin": name, "n": 0, "accuracy": None, "confidence": None})
            continue
        acc, conf = float(correct[m].mean()), float(pmax[m].mean())
        rows.append({"bin": name, "n": int(m.sum()), "accuracy": acc, "confidence": conf})
        ece += m.sum() / n * abs(acc - conf)
    return {"rows": rows, "ece": ece if n else None, "n": n}


def macro_f1(true, pred):
    return None if len(true) == 0 else float(H.metrics(list(true), list(pred), CLASSES)["macro_f1"])


def route(student, gem, pmax, threshold):
    """Replace the student's label by Gemini's for sentences with maximum probability below the threshold. An invalid Gemini output
    keeps the student label. Returns (labels, routed mask, number replaced, number of invalid Gemini outputs among the routed)."""
    student, gem, pmax = np.asarray(student, dtype=object), np.asarray(gem, dtype=object), np.asarray(pmax)
    routed = pmax < threshold
    usable = routed & (gem != INVALID)
    out = student.copy()
    out[usable] = gem[usable]
    return out, routed, int(usable.sum()), int((routed & ~usable).sum())


def analyse(eval_df, proba, classes, gold, gem_by_id):
    """Pure. eval_df: id, cik, section, label (existing labels); proba: (n, k) rows in eval_df order; classes: column order of proba;
    gold: frame with eval_id and owner_label (used only for the two-bin summary and to define the non-gold set by id);
    gem_by_id: {eval id: Gemini label or invalid} (cache only)."""
    classes = np.asarray(classes, dtype=object)
    pmax = np.asarray(proba).max(axis=1)
    pred = classes[np.asarray(proba).argmax(axis=1)]
    truth = eval_df["label"].to_numpy(dtype=object)
    ids = eval_df["id"].astype(int).to_numpy()
    gold_ids = {int(i) for i in gold["eval_id"]}
    non_gold = np.array([int(i) not in gold_ids for i in ids])
    sets = {"234": np.ones(len(ids), dtype=bool), "180": non_gold}  # the 180 is "all minus the gold rows" by id only
    out = {"n": {k: int(m.sum()) for k, m in sets.items()}, "calibration": {}, "routing": {}, "reference": {}}
    gem = np.array([gem_by_id[int(i)] for i in ids], dtype=object)
    for key, m in sets.items():
        out["calibration"][key] = calibration_table(pmax[m], pred[m] == truth[m])
        out["reference"][key] = {"student": macro_f1(truth[m], pred[m]), "gemini": macro_f1(truth[m][gem[m] != INVALID], gem[m][gem[m] != INVALID]),
                                 "gemini_invalid": int((gem[m] == INVALID).sum())}
        out["routing"][key] = []
        for t in THRESHOLDS:
            lab, routed, replaced, invalid = route(pred[m], gem[m], pmax[m], t)
            out["routing"][key].append({"threshold": t, "routed": int(routed.sum()), "share": float(routed.mean()) if m.sum() else None,
                                        "replaced": replaced, "invalid_kept": invalid, "macro_f1": macro_f1(truth[m], lab)})
    # gold: two bins only, report only, never used in the routing simulation above
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    pos = {int(i): k for k, i in enumerate(ids)}
    gp = np.array([pos[int(i)] for i in g3["eval_id"]])
    gcorrect = pred[gp] == g3["owner_label"].to_numpy(dtype=object)
    low = pmax[gp] < 0.7
    out["gold"] = {"n": len(g3), "bins": [{"bin": "below 0.7", "n": int(low.sum()), "accuracy": float(gcorrect[low].mean()) if low.any() else None},
                                           {"bin": "at least 0.7", "n": int((~low).sum()), "accuracy": float(gcorrect[~low].mean()) if (~low).any() else None}]}
    # cost: share routed (234) times the number of sentences times the price; Business and MD&A use that section's own share
    bm = eval_df["section"].isin(["Business", "MD&A"]).to_numpy()
    out["cost"] = []
    for t in THRESHOLDS:
        share_all = float((pmax < t).mean())
        share_bm = float((pmax[bm] < t).mean()) if bm.any() else None
        out["cost"].append({"threshold": t, "share_all": share_all, "usd_all": share_all * N_FLOOR * USD_PER_SENTENCE,
                            "n_bm": int(bm.sum()), "share_bm": share_bm,
                            "usd_bm": None if share_bm is None else share_bm * N_BUSINESS_MDA * USD_PER_SENTENCE})
    return out


def build_report(res, encoder_name):
    L = ["# Student calibration and routing report", "",
         "**Descriptive only.** These figures show how reliable the student's confidence (its maximum predicted probability) is on the existing "
         "evaluation data, so that the owner can later decide whether low-confidence sentences should be re-checked by Gemini. No routing rule is "
         "adopted by this report, no decision rule is attached to it, and the registered student is unchanged.", "",
         "Read with care: the existing labels of the 234 sentences are mostly AI labels, so accuracy against them mostly measures agreement with AI "
         "labelers, and the routing simulation below is flattered because Gemini agrees with those labels (88.9 macro-F1 on the 234). The owner gold "
         "bins are tiny (n = 52), so their accuracies are report-only and cannot support any choice. Values are percentages unless stated; M = measured, "
         "E = arithmetic. No sentence text appears in this file.", "",
         f"Student: {encoder_name} (read from docs/results/student_encoders_extension.json) with logistic regression (settings of "
         "docs/results/embeddings.md), text only, trained on the 1,500 batch 1 teacher labels. Evaluation sentences: the 234, and the 180 that are not "
         "gold sentences (the 54 rows of the frozen gold sheet are removed by id).", ""]
    for key, title in (("234", "All 234 evaluation sentences"), ("180", "The 180 non-gold evaluation sentences")):
        c = res["calibration"][key]
        L += [f"## (a) Accuracy by confidence bin: {title}, against the existing labels", "",
              "| maximum probability | sentences | accuracy | mean confidence |", "|---|---|---|---|"]
        L += [f"| {r['bin']} | {r['n']} | {pct(r['accuracy'])} | {pct(r['confidence'])} |" for r in c["rows"]]
        L += ["", f"(b) Expected calibration error over these bins ({c['n']} sentences): {pct(c['ece'])} points (sum over bins of n_bin / n times |accuracy - mean confidence|).", ""]
    g = res["gold"]
    L += [f"## (c) Owner gold, three classes (n = {g['n']}), REPORT ONLY, small n", "",
          "| maximum probability | sentences | accuracy against the owner labels |", "|---|---|---|"]
    L += [f"| {r['bin']} | {r['n']} | {pct(r['accuracy'])} |" for r in g["bins"]]
    L += ["", "With so few sentences per bin a difference of a few sentences moves the accuracy by many points; this table is not used anywhere else "
          "in this report.", "", "## (d) Routing simulation (Gemini label for sentences below the threshold)", "",
          "Gemini 3.5 Flash Lite labels come from the cache only (no API call). Against the existing labels. Gold labels are not used here. "
          "An invalid Gemini output keeps the student label and is counted.", ""]
    for key, title in (("180", "180 non-gold sentences"), ("234", "234 sentences")):
        ref = res["reference"][key]
        L += [f"### {title}", "", f"Reference: student only macro-F1 {pct(ref['student'])}; Gemini on all of them {pct(ref['gemini'])} "
              f"({ref['gemini_invalid']} invalid Gemini outputs).", "",
              "| threshold | routed (share) | labels replaced | invalid Gemini kept as student | macro-F1 after routing |", "|---|---|---|---|---|"]
        L += [f"| {r['threshold']} | {r['routed']} ({pct(r['share'])}%) | {r['replaced']} | {r['invalid_kept']} | {pct(r['macro_f1'])} |"
              for r in res["routing"][key]]
        L += [""]
    L += ["## (e) Cost of routing at the floor scale (E, arithmetic only)", "",
          f"Share routed times the number of sentences times {USD_PER_SENTENCE} USD per sentence (measured 2026-11-21, list price). The shares come "
          "from the evaluation sentences (assumption A: they resemble the floor, which is doubtful because the evaluation set was sampled for labeling, "
          "not at random from the floor). The Business and MD&A column uses the share among the Business and MD&A evaluation sentences "
          f"(n = {res['cost'][0]['n_bm']}).", "",
          f"| threshold | share routed (234) | estimated cost, {N_FLOOR:,} sentences (USD) | share routed (Business and MD&A) | estimated cost, {N_BUSINESS_MDA:,} Business and MD&A sentences (USD) |",
          "|---|---|---|---|---|"]
    L += [f"| {r['threshold']} | {pct(r['share_all'])}% | {r['usd_all']:.2f} | {pct(r['share_bm'])}% | " +
          ("n/a" if r["usd_bm"] is None else f"{r['usd_bm']:.2f}") + " |" for r in res["cost"]]
    L += ["", "No threshold is recommended here. The real share can be measured later on the full sentence labels (data/student/sentence_labels.parquet).", ""]
    return "\n".join(L)


def run(ext_json=SE.EXT_JSON, teacher_dir=TS.OUT_DIR, root=TS.DATA_ROOT, eval_path=H.LABEL_PATH, sheet_path=GCmp.SHEET_PATH,
        key_path=GCmp.KEY_PATH, emb_cache_dir=E.CACHE_DIR, loader=SE.load_encoder, out_path=OUT_PATH, gem=True,
        check_hash=GCmp.FROZEN_SHA256, log=print):
    try:
        name = SA.selected_encoder(ext_json)
    except SA.StopRun as e:
        raise StopRun(str(e)) from None
    encoder = loader(name)
    key = SE.cache_key(encoder.model_id, encoder.prompt)
    train, counts, _ = S.load_training([1], teacher_dir, root)
    eval_df, _ = H.load_eval_data(eval_path)
    S.assert_no_eval_in_train(train["sentence"], eval_df["sentence"])
    try:
        gold = GCmp.load_gold(sheet_path, key_path, eval_df, check_hash=check_hash)
        if gem is True:
            gem = GCmp.gemini_from_cache(eval_df, G.load_prompt()[0])
    except GCmp.StopRun as e:
        raise StopRun(str(e)) from None
    clf = SA.train_student(train, encoder, key, emb_cache_dir)
    lookup = E.embed_sentences(list(eval_df["sentence"]), encoder, model_name=key, cache_dir=emb_cache_dir)
    proba = clf.predict_proba(np.vstack([lookup[s] for s in eval_df["sentence"]]))
    res = analyse(eval_df, proba, clf.classes_, gold, gem)
    report = build_report(res, name)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    log(report)
    log(f"written: {out_path}")
    return res


def main(argv=None):
    try:
        run()
    except (StopRun, S.StopRun, TS.StopRun, SE.StopRun, SE.Unavailable) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
