"""Compare the owner's frozen gold labels with the existing labels, Gemini and model B.

Pre-registered in docs/decisions.md (2026-11-17 Gold subset: pre-registration; 2026-11-19 Gold comparison: pre-registration of details).
No API call: Gemini outputs are read from data/llm_cache only. Sentence text is never printed or written; rows are listed by gold_id.
Run from the repo root: python src/classify/gold_compare.py   (writes docs/results/gold_compare.md, prints aggregates only)
  python src/classify/gold_compare.py --model-e   (appends the post-hoc model E section; changes nothing above it)
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import embeddings as E
import eval_harness as H
import gold_check as GC
import llm_gemini as G
import run_llm_baseline as RLB

SHEET_PATH = "data/gold/gold_sheet.csv"
KEY_PATH = "data/gold/gold_key.csv"
OUT_PATH = "docs/results/gold_compare.md"
FROZEN_SHA256 = "c2046f6deef2e8a565bcae477e7d2e65c60f53c0b0a982c26c2f485e37bb25f0"
CLASSES4 = ["concrete", "vague", "risk", "not_ai"]
CLASSES3 = H.CLASSES
E_REFERENCE_MACRO_F1 = 70.3  # median over seeds on the 234 sentences, docs/results/embeddings.md
POSTHOC_HEADING = "## Post-hoc: model E"
RULE_POINTS = 10.0  # pre-registered threshold, percentage points
pct = lambda x: "n/a" if x is None or np.isnan(x) else f"{100 * x:.1f}"


class StopRun(Exception):
    pass


# ---------- statistics from confusion matrices ----------
def confusion(t, p, classes):
    ti = pd.Categorical(np.asarray(t), categories=classes).codes
    pi = pd.Categorical(np.asarray(p), categories=classes).codes
    assert (ti >= 0).all() and (pi >= 0).all(), "label outside the class list"
    c = np.zeros((len(classes), len(classes)))
    np.add.at(c, (ti, pi), 1)
    return c


def stats_from_confusion(c):
    """c: (..., k, k), rows = first label set (reference), columns = second. Returns accuracy, kappa, macro-F1 arrays."""
    n = c.sum(axis=(-2, -1))
    tp = np.diagonal(c, axis1=-2, axis2=-1)
    acc = tp.sum(axis=-1) / n
    pe = (c.sum(axis=-1) * c.sum(axis=-2)).sum(axis=-1) / n ** 2
    with np.errstate(divide="ignore", invalid="ignore"):
        kappa = np.where(pe < 1, (acc - pe) / (1 - pe), np.nan)
    fp, fn = c.sum(axis=-2) - tp, c.sum(axis=-1) - tp
    den = 2 * tp + fp + fn
    f1 = np.divide(2 * tp, den, out=np.zeros_like(den, dtype=float), where=den > 0)
    return acc, kappa, f1.mean(axis=-1)


def point_stats(t, p, classes):
    a, k, f = stats_from_confusion(confusion(t, p, classes))
    return {"accuracy": float(a), "kappa": float(k), "macro_f1": float(f)}


def substitute_invalid(t, p, classes):
    return RLB.substitute_invalid(list(t), list(p), classes)


def cluster_boot(groups, pairs, classes, n_boot=H.N_BOOT, seed=H.BOOT_SEED):
    """pairs: {name: (reference, predicted)}. The same resampled companies are used for every pair.
    Returns {name: {metric: (point, low, high)}} and the per-draw arrays {name: {metric: array}} for paired differences."""
    g, uniq = pd.factorize(np.asarray(groups))
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    out, dist = {}, {}
    for name, (t, p) in pairs.items():
        ti = pd.Categorical(np.asarray(t), categories=classes).codes
        pi = pd.Categorical(np.asarray(p), categories=classes).codes
        conf = np.zeros((len(uniq), len(classes), len(classes)))
        np.add.at(conf, (g, ti, pi), 1)
        d = dict(zip(("accuracy", "kappa", "macro_f1"), stats_from_confusion(conf[draws].sum(axis=1))))
        p0 = dict(zip(("accuracy", "kappa", "macro_f1"), (float(x) for x in stats_from_confusion(conf.sum(axis=0)))))
        dist[name] = d
        out[name] = {m: (p0[m], float(np.nanpercentile(d[m], 2.5)), float(np.nanpercentile(d[m], 97.5))) for m in d}
    return out, dist


def diff_interval(dist_a, dist_b, metric):
    d = dist_a[metric] - dist_b[metric]
    return float(np.nanpercentile(d, 2.5)), float(np.nanpercentile(d, 97.5))


# ---------- data ----------
def load_gold(sheet_path, key_path, eval_df, check_hash=FROZEN_SHA256):
    """Join sheet (gold_id, label) to key by gold_id, then to the evaluation set by eval_id. Stops on any mismatch."""
    chk = GC.check_sheet(sheet_path)
    if not chk["ok"]:
        raise StopRun("the gold sheet fails the format check; run src/classify/gold_check.py")
    if check_hash and chk["sha256"] != check_hash:
        raise StopRun("sha256 of the gold sheet differs from the frozen value")
    sheet = pd.read_csv(sheet_path, usecols=["gold_id", "label"], dtype=str, keep_default_na=False)
    key = pd.read_csv(key_path, dtype={"gold_id": str, "cik": str}, keep_default_na=False)
    if set(sheet["gold_id"]) != set(key["gold_id"]) or len(key) != len(sheet):
        raise StopRun("gold_id sets of sheet and key differ")
    df = key.merge(sheet.rename(columns={"label": "owner_label"}), on="gold_id", validate="one_to_one")
    ev = eval_df[["id", "cik", "label"]].rename(columns={"id": "eval_id", "cik": "eval_cik", "label": "eval_label"})
    ev["eval_id"] = ev["eval_id"].astype(int)
    df["eval_id"] = df["eval_id"].astype(int)
    missing = sorted(set(df["eval_id"]) - set(ev["eval_id"]))
    if missing:
        raise StopRun(f"STOP: {len(missing)} key rows are not in the evaluation set (gold_id "
                      f"{sorted(df.loc[df['eval_id'].isin(missing), 'gold_id'], key=int)})")
    df = df.merge(ev, on="eval_id", validate="one_to_one")
    bad = df[(df["eval_label"] != df["existing_label"]) | (df["eval_cik"] != df["cik"])]
    if len(bad):
        raise StopRun(f"STOP: key and evaluation set disagree on label or cik for gold_id {sorted(bad['gold_id'], key=int)}")
    df["gold_id"] = df["gold_id"].astype(int)
    return df.sort_values("gold_id").reset_index(drop=True)


def gemini_from_cache(eval_df, prompt):
    """Cached labels of the primary model by evaluation id; a missing entry stops (the transport can never be reached)."""
    def no_network(*a, **k):
        raise StopRun("cache miss: this script makes no API call")
    cl = G.GeminiClassifier(G.PRIMARY, prompt, transport=no_network, usage_log=None, key="unused")
    out = {}
    for i, s in zip(eval_df["id"], eval_df["sentence"]):
        out[int(i)] = cl.classify(s)["label"] or RLB.INVALID
    return out


def model_b_oof(eval_df):
    """Out-of-fold predictions of model B for every seed: {seed: array in eval_df order}."""
    splits = H.make_splits(eval_df)
    H.assert_no_group_leak(eval_df, splits)
    RLB.check_model_b(eval_df, splits)  # stops if the reference 67.8 does not reproduce
    return {seed: H.oof_predictions(eval_df, B.fit_predict_tfidf, splits, seed) for seed in H.SEEDS}


# ---------- analysis ----------
def analyse(gold, gemini_by_id, bpreds_by_seed, eval_df):
    """gold: output of load_gold; gemini_by_id: {eval_id: label}; bpreds_by_seed: {seed: array in eval_df order}."""
    res = {"n4": len(gold)}
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    res["n3"] = len(g3)
    res["owner_counts"] = {c: int((gold["owner_label"] == c).sum()) for c in CLASSES4}
    res["n_companies3"] = int(g3["cik"].nunique())
    # (1) owner against existing labels
    b4, _ = cluster_boot(gold["cik"], {"owner_vs_existing": (gold["existing_label"], gold["owner_label"])}, CLASSES4)
    b3, _ = cluster_boot(g3["cik"], {"owner_vs_existing": (g3["existing_label"], g3["owner_label"])}, CLASSES3)
    res["agree4"], res["agree3"] = b4["owner_vs_existing"], b3["owner_vs_existing"]
    # (2) models against owner versus against existing, same sentences (n3)
    pos = {int(i): k for k, i in enumerate(eval_df["id"])}
    rows = [pos[int(i)] for i in g3["eval_id"]]
    gem = [gemini_by_id[int(i)] for i in g3["eval_id"]]
    res["gemini_invalid"] = sum(x == RLB.INVALID for x in gem)
    gem_s = substitute_invalid(g3["owner_label"], gem, CLASSES3)  # an invalid output counts as wrong (against the owner labels)
    gem_e = substitute_invalid(g3["existing_label"], gem, CLASSES3)
    pairs = {"gemini_vs_owner": (g3["owner_label"], gem_s), "gemini_vs_existing": (g3["existing_label"], gem_e)}
    first = H.SEEDS[0]
    b_first = np.asarray(bpreds_by_seed[first], dtype=object)[rows]
    pairs["modelB_vs_owner"] = (g3["owner_label"], b_first)
    pairs["modelB_vs_existing"] = (g3["existing_label"], b_first)
    boots, dist = cluster_boot(g3["cik"], pairs, CLASSES3)
    res["boot"] = boots
    res["diff"] = {}
    for m in ("gemini", "modelB"):
        res["diff"][m] = {k: diff_interval(dist[f"{m}_vs_existing"], dist[f"{m}_vs_owner"], k) for k in ("accuracy", "macro_f1")}
    # medians over seeds for model B, point values for Gemini
    med = {}
    for ref_name, ref in (("owner", g3["owner_label"]), ("existing", g3["existing_label"])):
        per_seed = [H.metrics(ref, np.asarray(bpreds_by_seed[s], dtype=object)[rows], CLASSES3) for s in H.SEEDS]
        med[ref_name] = H.summarize(per_seed)
        res[f"gemini_{ref_name}"] = H.metrics(ref, gem_s if ref_name == "owner" else gem_e, CLASSES3)
    res["modelB_seed_median"] = med
    # rule (d)
    f_exist, f_owner = res["gemini_existing"]["macro_f1"], res["gemini_owner"]["macro_f1"]
    res["rule_drop_points"] = 100 * (f_exist - f_owner)
    res["rule_circular"] = res["rule_drop_points"] > RULE_POINTS
    # appendix: disagreements by class pair, n4
    dis = gold[gold["owner_label"] != gold["existing_label"]]
    res["disagree_n"] = len(dis)
    res["disagree_pairs"] = {}
    for (own, ex), grp in dis.groupby(["owner_label", "existing_label"]):
        res["disagree_pairs"][(ex, own)] = sorted(int(x) for x in grp["gold_id"])
    return res


def fmt_ci(t):
    return f"{pct(t[0])} [{pct(t[1])} to {pct(t[2])}]"


def build_report(r, include_ids=True):
    oc = r["owner_counts"]
    L = ["# Gold comparison: owner labels against the existing labels, Gemini and model B", "",
         "All numbers are measured (M); values are percentages (kappa also in percent of 1.0). Pre-registered in docs/decisions.md "
         "(2026-11-17 and 2026-11-19 \"Gold comparison: pre-registration of details\"). The owner labels are frozen "
         f"(sha256 {FROZEN_SHA256}) and were not edited. Intervals: cluster bootstrap by cik, {H.N_BOOT} resamples, seed {H.BOOT_SEED}, 95 percent. "
         f"n = {r['n4']} sentences ({oc['concrete']} concrete, {oc['vague']} vague, {oc['risk']} risk, {oc['not_ai']} not_ai by the owner); "
         f"the three-class comparisons use n = {r['n3']} from {r['n_companies3']} companies. Results are indicative only; per-class numbers are not interpreted.", "",
         "## 1. Owner labels against the existing labels", "",
         "| classes | n | accuracy [95% interval] | Cohen's kappa [95% interval] |", "|---|---|---|---|",
         f"| four (concrete, vague, risk, not_ai) | {r['n4']} | {fmt_ci(r['agree4']['accuracy'])} | {fmt_ci(r['agree4']['kappa'])} |",
         f"| three (not_ai rows removed) | {r['n3']} | {fmt_ci(r['agree3']['accuracy'])} | {fmt_ci(r['agree3']['kappa'])} |", "",
         "The existing labels contain no not_ai (the evaluation set keeps three classes), so the two not_ai rows count as disagreements in the four-class row.", "",
         f"## 2. Gemini and model B against the owner labels versus the existing labels (same {r['n3']} sentences, three classes)", "",
         "Gemini: the single cached run of " + G.PRIMARY + f" (invalid outputs in these rows: {r['gemini_invalid']}, counted as wrong). "
         "Model B: median over 10 seeds of the out-of-fold predictions; its interval comes from the seed 0 predictions only, so the point value of the interval can differ from the median.", "",
         "| model | reference labels | accuracy | macro-F1 | accuracy [95% interval] | macro-F1 [95% interval] |", "|---|---|---|---|---|---|"]
    mb = r["modelB_seed_median"]
    for name, key in (("Gemini", "gemini"), ("Model B", "modelB")):
        for ref in ("owner", "existing"):
            if key == "gemini":
                m = r["gemini_" + ref]
                acc, f1 = m["accuracy"], m["macro_f1"]
            else:
                acc, f1 = mb[ref]["accuracy"][0], mb[ref]["macro_f1"][0]
            b = r["boot"][f"{key}_vs_{ref}"]
            L.append(f"| {name} | {ref} | {pct(acc)} | {pct(f1)} | {fmt_ci(b['accuracy'])} | {fmt_ci(b['macro_f1'])} |")
    L += ["", "Difference (against existing minus against owner), percentage points of macro-F1, with the 95 percent bootstrap interval of the difference (same resamples; report only):", ""]
    L += ["| model | point difference (E, arithmetic) | interval |", "|---|---|---|"]
    gd = 100 * (r["gemini_existing"]["macro_f1"] - r["gemini_owner"]["macro_f1"])
    bd = 100 * (mb["existing"]["macro_f1"][0] - mb["owner"]["macro_f1"][0])
    lo, hi = r["diff"]["gemini"]["macro_f1"]
    L.append(f"| Gemini | {gd:+.1f} | {100 * lo:+.1f} to {100 * hi:+.1f} |")
    lo, hi = r["diff"]["modelB"]["macro_f1"]
    L.append(f"| Model B (median over seeds; interval from seed 0) | {bd:+.1f} | {100 * lo:+.1f} to {100 * hi:+.1f} |")
    L += ["", "## 3. Interpretation rule (pre-registered)", "",
          f"Gemini macro-F1 against the existing labels minus against the owner labels: {r['rule_drop_points']:+.1f} points; threshold {RULE_POINTS:.0f}.", ""]
    if r["rule_circular"]:
        L.append("GOLD RULE: DROP MORE THAN 10 POINTS. The 88.9 macro-F1 of Gemini on the 234 sentences mostly reflects agreement with AI labels and is not an independent accuracy.")
    else:
        L.append("GOLD RULE: NO DROP OF MORE THAN 10 POINTS. There is no clear sign of circularity in this comparison, with the caveat that n is small and the intervals are wide.")
    L += ["", "## Appendix (report only): disagreements between the owner and the existing labels, by class pair", "",
          f"{r['disagree_n']} of {r['n4']} rows differ. Pairs are (existing label, owner label).", "",
          "| existing | owner | rows | gold_ids |", "|---|---|---|---|"]
    for (ex, own), ids in sorted(r["disagree_pairs"].items()):
        L.append(f"| {ex} | {own} | {len(ids)} | {', '.join(map(str, ids)) if include_ids else '(see the file)'} |")
    L += ["", "No sentence text appears in this file. The sheet stays untracked; its hash above is the record.", ""]
    return "\n".join(L)


def llm_against_owner(gold, pred_by_eval_id):
    """Macro-F1 and accuracy of one LLM run against the frozen owner labels on the three-class gold rows (the not_ai rows removed).
    pred_by_eval_id: {eval_id: label or RLB.INVALID}. An invalid output counts as wrong. Interval: cik bootstrap, 2000 resamples, seed 0.
    Returns aggregates only."""
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    pred = [pred_by_eval_id[int(i)] for i in g3["eval_id"]]
    sub = substitute_invalid(g3["owner_label"], pred, CLASSES3)
    m = H.metrics(g3["owner_label"], sub, CLASSES3)
    boot, _ = cluster_boot(g3["cik"], {"x": (g3["owner_label"], sub)}, CLASSES3)
    return {"n": len(g3), "invalid": sum(p == RLB.INVALID for p in pred), "accuracy": m["accuracy"], "macro_f1": m["macro_f1"],
            "macro_f1_interval": boot["x"]["macro_f1"][1:], "accuracy_interval": boot["x"]["accuracy"][1:]}


# ---------- post-hoc extra: model E (not pre-registered) ----------
class _CacheOnlyEncoder:
    def encode(self, sentences):
        raise StopRun("embedding cache miss: this script downloads no model and computes no embeddings")


def model_e_oof(eval_df, cache_dir=E.CACHE_DIR, reference=E_REFERENCE_MACRO_F1):
    """Out-of-fold predictions of model E for every seed, from the cached embeddings only.
    Stops if the median macro-F1 on all rows does not reproduce the reference of docs/results/embeddings.md."""
    splits = H.make_splits(eval_df)
    H.assert_no_group_leak(eval_df, splits)
    lookup = E.embed_sentences(eval_df["sentence"], _CacheOnlyEncoder(), cache_dir=cache_dir)
    fn = E.make_fit_predict(lookup)
    preds = {seed: H.oof_predictions(eval_df, fn, splits, seed) for seed in H.SEEDS}
    got = round(100 * float(np.median([H.metrics(eval_df["label"], preds[s], CLASSES3)["macro_f1"] for s in H.SEEDS])), 1)
    if reference is not None and got != reference:
        raise StopRun(f"model E median macro-F1 is {got}, expected {reference}")
    return preds


def analyse_model_e(gold, epreds_by_seed, eval_df):
    """Same method as model B in analyse(): median over seeds on the n3 rows; bootstrap from the seed 0 predictions."""
    g3 = gold[gold["owner_label"] != "not_ai"].reset_index(drop=True)
    pos = {int(i): k for k, i in enumerate(eval_df["id"])}
    rows = [pos[int(i)] for i in g3["eval_id"]]
    first = np.asarray(epreds_by_seed[H.SEEDS[0]], dtype=object)[rows]
    boots, dist = cluster_boot(g3["cik"], {"modelE_vs_owner": (g3["owner_label"], first),
                                            "modelE_vs_existing": (g3["existing_label"], first)}, CLASSES3)
    med = {}
    for name, ref in (("owner", g3["owner_label"]), ("existing", g3["existing_label"])):
        med[name] = H.summarize([H.metrics(ref, np.asarray(epreds_by_seed[s], dtype=object)[rows], CLASSES3) for s in H.SEEDS])
    return {"n3": len(g3), "boot": boots, "median": med,
            "diff": {k: diff_interval(dist["modelE_vs_existing"], dist["modelE_vs_owner"], k) for k in ("accuracy", "macro_f1")}}


def build_model_e_section(r):
    m = r["median"]
    L = [POSTHOC_HEADING, "",
         "Added after seeing the results for Gemini and model B; not pre-registered. Report only: it changes no number or text above and no decision. "
         "Model E is MiniLM embeddings plus logistic regression with the settings of docs/results/embeddings.md (no tuning, cached embeddings, no model download). "
         f"Method as for model B: out-of-fold predictions of the grouped 5-fold CV by cik, median over seeds 0 to 9, on the same {r['n3']} three-class gold sentences; "
         "the interval comes from the seed 0 predictions only, with the same cik bootstrap (2000 resamples, seed 0).", "",
         "| model | reference labels | accuracy | macro-F1 | accuracy [95% interval] | macro-F1 [95% interval] |", "|---|---|---|---|---|---|"]
    for ref in ("owner", "existing"):
        b = r["boot"][f"modelE_vs_{ref}"]
        L.append(f"| Model E | {ref} | {pct(m[ref]['accuracy'][0])} | {pct(m[ref]['macro_f1'][0])} | {fmt_ci(b['accuracy'])} | {fmt_ci(b['macro_f1'])} |")
    d = 100 * (m["existing"]["macro_f1"][0] - m["owner"]["macro_f1"][0])
    lo, hi = r["diff"]["macro_f1"]
    L += ["", "Difference in macro-F1 (against existing minus against owner), percentage points; interval from the same resamples (report only):", "",
          "| model | point difference (E, arithmetic) | interval |", "|---|---|---|",
          f"| Model E (median over seeds; interval from seed 0) | {d:+.1f} | {100 * lo:+.1f} to {100 * hi:+.1f} |", "",
          "Small n and few companies: indicative only; no per-class numbers are shown or interpreted. The 10-point rule of section 3 applies to Gemini only.", ""]
    return "\n".join(L)


def append_model_e(report_path=OUT_PATH):
    eval_df, _ = H.load_eval_data()
    try:
        gold = load_gold(SHEET_PATH, KEY_PATH, eval_df)
        epreds = model_e_oof(eval_df)
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    section = build_model_e_section(analyse_model_e(gold, epreds, eval_df))
    text = open(report_path, encoding="utf-8").read()
    if POSTHOC_HEADING in text:
        print("STOP: the report already has the model E section; nothing appended")
        return 1
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n\n" + section)
    print(section)
    return 0


def main():
    eval_df, _ = H.load_eval_data()
    prompt, _ = G.load_prompt()
    try:
        gold = load_gold(SHEET_PATH, KEY_PATH, eval_df)
        gem = gemini_from_cache(eval_df, prompt)
        bpred = model_b_oof(eval_df)
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    r = analyse(gold, gem, bpred, eval_df)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(build_report(r))
    print(build_report(r, include_ids=False))
    return 0


if __name__ == "__main__":
    sys.exit(append_model_e() if "--model-e" in sys.argv else main())
