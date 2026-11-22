"""Student model trained on the teacher labels (docs/decisions.md 2026-11-21 "Teacher-student plan: pre-registration of the
sampling rule and the student acceptance rule").

Run from the repository root (after teacher_sample.py and teacher_label.py produced the batch files):
  python src/classify/student.py --batches 1        # informational: the registered verdict uses batch 2 (or batch 1 if the owner stops early)
  python src/classify/student.py --batches 1 2      # prints STUDENT DECISION
Student: frozen MiniLM embeddings (embeddings.py, with its disk cache) plus logistic regression with the settings of
docs/results/embeddings.md (baselines.LOGREG_SETTINGS), text only, no tuning, three classes. Trained on the teacher labels only;
an evaluation sentence in the training set stops the run (exact text or difflib ratio >= 0.85).
Evaluated, with the cik bootstrap (2,000 resamples, seed 0): (a) the 234 evaluation sentences against the existing labels;
(b) the 52 three-class gold sentences against the frozen owner labels (gold_compare safeguards: format check, sha256, key join);
(c) agreement with the cached Gemini 3.5 Flash Lite labels on the 234 (cache only, no API call); (d) a learning curve on nested
training subsets (a fixed random order, seed 0, prefixes of 500, 1,000, 1,500, 2,000, 3,000 sentences and the full set).
Output: docs/results/student.md, one section per batch set (a rerun replaces its own section). Aggregates only, never sentence text.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import embeddings as E
import eval_harness as H
import gold_compare as GCmp
import llm_gemini as G
import teacher_label as TL
import teacher_sample as TS

OUT_PATH = "docs/results/student.md"
CLASSES = H.CLASSES
MIN_MACRO_F1_234 = 75.0  # registered, percent
MIN_MACRO_F1_GOLD = 65.0  # registered, percent
SIZES = (500, 1000, 1500, 2000, 3000)
CURVE_SEED = 0
RLB_INVALID = "invalid"  # label written by teacher_label.py and run_llm_baseline.py
INFO_LINE = ("BATCH 1 ONLY: informational; the registered verdict uses batch 2, or batch 1 if the owner stops early (to be stated)")
HEADER = ("# Student (MiniLM + logistic regression) trained on teacher labels\n\n"
          "Aggregates only, no sentence text. Values are percentages. M = measured. Rule and plan: docs/decisions.md "
          "2026-11-21 \"Teacher-student plan: pre-registration of the sampling rule and the student acceptance rule\". "
          "One section per batch set; a rerun replaces its own section.\n")


class StopRun(Exception):
    pass


pct = lambda x: f"{100 * x:.1f}"


def verdict(macro_f1_234_pct, macro_f1_gold_pct):
    """Registered rule on the point values (percent): ACCEPTED only if both conditions hold."""
    a = macro_f1_234_pct >= MIN_MACRO_F1_234
    b = macro_f1_gold_pct >= MIN_MACRO_F1_GOLD
    return {"a": a, "b": b, "accepted": a and b}


def load_training(batches, out_dir=TS.OUT_DIR, root=TS.DATA_ROOT, years=TS.YEARS):
    """Teacher-labeled sentences of the chosen batches. Invalid labels are dropped and counted.
    Returns (frame with sid, sentence, label, section, year, batch; counts dict; file hashes dict)."""
    frames, counts, hashes = [], {"ids": 0, "invalid": 0}, {}
    for b in batches:
        df = TL.load_batch(b, out_dir, root, years)
        lp = TL.labels_path(b, out_dir)
        if not os.path.exists(lp):
            raise StopRun(f"missing {lp}; run teacher_label.py --batch {b}")
        lab = pd.read_parquet(lp, columns=["sid", "label"])
        df = df.merge(lab, on="sid", how="left")
        if df["label"].isna().any():
            raise StopRun(f"batch {b}: {int(df['label'].isna().sum())} sentences have no label (INCOMPLETE labeling run)")
        counts["ids"] += len(df)
        inv = df["label"] == TL.INVALID
        counts["invalid"] += int(inv.sum())
        df = df[~inv]
        unknown = set(df["label"]) - set(CLASSES)
        if unknown:
            raise StopRun(f"unexpected label values in batch {b}: {sorted(unknown)}")
        frames.append(df[["sid", "sentence", "label", "section", "year", "batch"]])
        hashes[f"batch{b}_ids"] = TS.sha256_file(TS.ids_path(b, out_dir))
        hashes[f"batch{b}_labels"] = TS.sha256_file(lp)
    train = pd.concat(frames, ignore_index=True)
    if not train["sid"].is_unique:
        raise StopRun("a sentence id occurs in two batches")
    counts["used"] = len(train)
    return train, counts, hashes


def assert_no_eval_in_train(train_sentences, eval_sentences):
    """The 234 evaluation sentences must never be in the training set: exact text, and difflib ratio >= 0.85 (the sampling rule)."""
    train_sentences = list(train_sentences)
    exact = set(train_sentences) & set(eval_sentences)
    assert not exact, f"LEAK: {len(exact)} evaluation sentences are in the training set"
    near = TS.near_duplicates(train_sentences, list(eval_sentences))
    assert not near.any(), f"LEAK: {int(near.sum())} training sentences are near-duplicates of an evaluation sentence"


def nested_subsets(n, sizes=SIZES, seed=CURVE_SEED):
    """Prefixes of one fixed random order: {size: index array}. Sizes below n, then the full set; every subset contains the smaller ones."""
    order = np.random.default_rng(seed).permutation(n)
    wanted = [s for s in sizes if s < n] + [n]
    return {s: order[:s] for s in wanted}


def fit_predict(train, test, lookup):
    return E.make_fit_predict(lookup)(train, test)


def analyse(train, eval_df, gold, gem_by_id, encoder, cache_dir=E.CACHE_DIR, n_boot=H.N_BOOT, model_key=E.MODEL_NAME):
    """Pure given the encoder: no file is written. gem_by_id: {eval_id: label or invalid} or None."""
    assert_no_eval_in_train(train["sentence"], eval_df["sentence"])
    lookup = {**E.embed_sentences(list(train["sentence"]), encoder, model_name=model_key, cache_dir=cache_dir),
              **E.embed_sentences(list(eval_df["sentence"]), encoder, model_name=model_key, cache_dir=cache_dir)}
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    ev_by_id = {int(i): k for k, i in enumerate(eval_df["id"])}
    g3_pos = [ev_by_id[int(i)] for i in g3["eval_id"]]

    def evaluate(tr):
        pred = np.asarray(fit_predict(tr, eval_df, lookup), dtype=object)
        m234 = H.metrics(eval_df["label"], pred, CLASSES)
        gp = pred[g3_pos]
        mg = H.metrics(g3["owner_label"], gp, CLASSES)
        return pred, m234, gp, mg

    pred, m234, gpred, mgold = evaluate(train)
    pairs = {"234": (eval_df["label"], pred), "gold": (g3["owner_label"], gpred)}
    boot, _ = GCmp.cluster_boot(eval_df["cik"], {"234": pairs["234"]}, CLASSES, n_boot)
    boot_gold, _ = GCmp.cluster_boot(g3["cik"], {"gold": pairs["gold"]}, CLASSES, n_boot)
    boot.update(boot_gold)
    agree = None
    if gem_by_id is not None:
        gem = np.asarray([gem_by_id[int(i)] for i in eval_df["id"]], dtype=object)
        ok = gem != RLB_INVALID  # an invalid Gemini output has no label to agree with: dropped and counted
        ref, stu = gem[ok], pred[ok]
        bg, _ = GCmp.cluster_boot(np.asarray(eval_df["cik"])[ok], {"agree": (ref, stu)}, CLASSES, n_boot)
        a, k, _f = GCmp.stats_from_confusion(GCmp.confusion(ref, stu, CLASSES))
        boot["agree"] = bg["agree"]
        agree = {"invalid_gemini": int((~ok).sum()), "n": int(ok.sum()), "accuracy": float(a), "kappa": float(k)}
    curve = []
    for size, idx in nested_subsets(len(train)).items():
        sub_tr = train.iloc[np.sort(idx)]
        _, a234, _, agold = evaluate(sub_tr)
        curve.append({"size": size, "macro_f1_234": a234["macro_f1"], "macro_f1_gold": agold["macro_f1"]})
    return {"n_train": len(train), "n_eval": len(eval_df), "n_gold": len(g3), "m234": m234, "mgold": mgold,
            "boot": boot, "agree": agree, "curve": curve,
            "train_by_section": pd.crosstab(train["section"], train["label"], margins=True),
            "train_by_year": pd.crosstab(train["year"], train["label"], margins=True)}


def decision_lines(res, batches):
    f234, fg = 100 * res["m234"]["macro_f1"], 100 * res["mgold"]["macro_f1"]
    v = verdict(f234, fg)
    lines = ["Registered rule (information unless two batches were used; point values decide, intervals are reported):",
             f"- (a) macro-F1 on the 234 sentences, three classes, at least {MIN_MACRO_F1_234}: {f234:.1f} -> {'met' if v['a'] else 'NOT met'}",
             f"- (b) macro-F1 against the owner gold labels on the {res['n_gold']} three-class sentences, at least {MIN_MACRO_F1_GOLD}: "
             f"{fg:.1f} -> {'met' if v['b'] else 'NOT met'}"]
    if list(batches) == [1]:
        lines.append(INFO_LINE)
    else:
        lines.append(f"STUDENT DECISION: {'ACCEPTED' if v['accepted'] else 'NOT ACCEPTED'}")
    return lines


def ci(t):
    return f"{pct(t[0])} [{pct(t[1])} to {pct(t[2])}]"


def build_section(res, batches, counts, hashes):
    """Markdown section for one batch set. Aggregates only."""
    key = "Batches " + " and ".join(str(b) for b in batches)
    b = res["boot"]
    L = [f"## {key}", "",
         f"Training set: {res['n_train']} teacher-labeled sentences ({counts['ids']} sampled, {counts['invalid']} invalid dropped). "
         f"Student: MiniLM (frozen) + logistic regression {B.LOGREG_SETTINGS}, text only, no tuning.", ""]
    L += [f"- {k}: sha256 {v}" for k, v in hashes.items()] + [""]
    L += ["Training labels by section:", "", "```", res["train_by_section"].to_string(), "```", "",
          "Training labels by filing year:", "", "```", res["train_by_year"].to_string(), "```", ""]
    L += ["### Results (point value [95% cik bootstrap interval, 2,000 resamples, seed 0])", "",
          "| evaluation | n | accuracy | macro-F1 |", "|---|---|---|---|",
          f"| 234 evaluation sentences against the existing labels | {res['n_eval']} | {ci(b['234']['accuracy'])} | {ci(b['234']['macro_f1'])} |",
          f"| owner gold labels (three classes) | {res['n_gold']} | {ci(b['gold']['accuracy'])} | {ci(b['gold']['macro_f1'])} |", ""]
    L += ["For reference (M, earlier documents): model B 67.8 and model E 70.3 on the 234; model B 46.6, model E 56.7 and Gemini 85.5 "
          "against the owner labels on the 52; Gemini 88.9 on the 234.", ""]
    if res["agree"]:
        a = res["agree"]
        L += [f"Agreement with the cached Gemini 3.5 Flash Lite labels on the 234: accuracy {ci(b['agree']['accuracy'])}, kappa {pct(a['kappa'])} "
              f"(n = {a['n']}; {a['invalid_gemini']} invalid Gemini outputs dropped).", ""]
    L += ["### Learning curve (nested subsets of one fixed random order, seed 0; point values only)", "",
          "| training size | macro-F1 on the 234 | macro-F1 on the owner gold |", "|---|---|---|"]
    L += [f"| {c['size']} | {pct(c['macro_f1_234'])} | {pct(c['macro_f1_gold'])} |" for c in res["curve"]]
    L += ["", "### Decision", ""] + decision_lines(res, batches) + [""]
    L += ["Limits: teacher labels come from an AI and inherit its bias (the owner gold labels, n = 52 and one annotator, are the independent check); "
          "the thresholds are proposals fixed before any teacher label; 8-K sentences are not covered; the intervals are wide.", ""]
    return "\n".join(L)


def write_report(path, key, section):
    """Keep the sections of other batch sets, replace the one with this key."""
    sections = {}
    if os.path.exists(path):
        old = open(path, encoding="utf-8").read()
        for part in old.split("\n## ")[1:]:
            sections[part.split("\n", 1)[0]] = "## " + part
    sections[key] = section.rstrip("\n") + "\n"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(HEADER + "\n" + "\n".join(sections[k] for k in sorted(sections)))


def run(batches, out_dir=TS.OUT_DIR, root=TS.DATA_ROOT, eval_path=H.LABEL_PATH, sheet_path=GCmp.SHEET_PATH, key_path=GCmp.KEY_PATH,
        encoder=None, cache_dir=E.CACHE_DIR, out_path=OUT_PATH, gem=True, check_hash=GCmp.FROZEN_SHA256, log=print, n_boot=H.N_BOOT, model_key=E.MODEL_NAME):
    batches = sorted(set(batches))
    if batches not in ([1], [1, 2]):
        raise StopRun("--batches must be 1 or 1 2")
    train, counts, hashes = load_training(batches, out_dir, root)
    eval_df, _ = H.load_eval_data(eval_path)
    try:
        gold = GCmp.load_gold(sheet_path, key_path, eval_df, check_hash=check_hash)
    except GCmp.StopRun as e:
        raise StopRun(str(e)) from None
    gem_by_id = None
    if gem:
        prompt, _ = G.load_prompt()
        try:
            gem_by_id = GCmp.gemini_from_cache(eval_df, prompt)
        except GCmp.StopRun as e:
            raise StopRun(str(e)) from None
    res = analyse(train, eval_df, gold, gem_by_id, encoder or E.SentenceEncoder(), cache_dir, n_boot, model_key)
    log(f"training set: {res['n_train']} sentences ({counts['invalid']} invalid labels dropped of {counts['ids']})")
    log("training labels by section:\n" + res["train_by_section"].to_string())
    log("training labels by filing year:\n" + res["train_by_year"].to_string())
    b = res["boot"]
    log(f"234 sentences: accuracy {ci(b['234']['accuracy'])}, macro-F1 {ci(b['234']['macro_f1'])}")
    log(f"owner gold ({res['n_gold']}): accuracy {ci(b['gold']['accuracy'])}, macro-F1 {ci(b['gold']['macro_f1'])}")
    if res["agree"]:
        log(f"agreement with Gemini on the 234: accuracy {ci(b['agree']['accuracy'])}, kappa {pct(res['agree']['kappa'])}")
    log("learning curve (size: macro-F1 on 234 / on gold): " +
        "; ".join(f"{c['size']}: {pct(c['macro_f1_234'])} / {pct(c['macro_f1_gold'])}" for c in res["curve"]))
    for line in decision_lines(res, batches):
        log(line)
    write_report(out_path, "Batches " + " and ".join(str(x) for x in batches), build_section(res, batches, counts, hashes))
    log(f"written: {out_path}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batches", type=int, nargs="+")
    ap.add_argument("--encoder", help="model id; MiniLM (default) or the candidate selected by --compare-encoders")
    ap.add_argument("--compare-encoders", action="store_true", help="the registered encoder comparison (decisions.md 2026-11-22)")
    ap.add_argument("--extend-encoder", metavar="NAME", help="Amendment 1: score the one added candidate (Alibaba-NLP/gte-modernbert-base) once")
    ap.add_argument("--force", action="store_true", help="repeat the gold step or the extension run; needs --reason")
    ap.add_argument("--reason", default="")
    a = ap.parse_args(argv)
    try:
        import student_encoders as SE  # imported here: student_encoders imports this module
        if a.compare_encoders:
            SE.main_compare(force=a.force, reason=a.reason)
            return 0
        if a.extend_encoder:
            SE.main_extend(a.extend_encoder, force=a.force, reason=a.reason)
            return 0
        if not a.batches:
            ap.error("--batches is required unless --compare-encoders is given")
        kw = {}
        if a.encoder and a.encoder != SE.MINILM:
            if not SE.allowed_encoder(a.encoder):
                raise StopRun("the gold labels are evaluated only for MiniLM or the candidate selected by --compare-encoders; "
                              "run the comparison first")
            enc = SE.load_encoder(a.encoder)
            kw = {"encoder": enc, "model_key": SE.cache_key(enc.model_id, enc.prompt)}
        run(a.batches, **kw)
    except (StopRun, TS.StopRun, GCmp.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    except Exception as e:
        if type(e).__name__ in ("StopRun", "Unavailable"):
            print(f"STOP: {e}")
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
