"""LLM baseline (Gemini) on the 234 evaluation sentences, evaluated like the other baselines.

Run from the repository root:
  python src/classify/run_llm_baseline.py                 # --dry-run (default): print the request, no call
  python src/classify/run_llm_baseline.py --measure 10    # dev sentences only (ids 1 to 20 minus the prompt example ids), two passes
  python src/classify/run_llm_baseline.py --run           # the 234 evaluation sentences, writes docs/results/llm_baseline.md
The key comes from the environment variable GEMINI_API_KEY and is never printed. One run per sentence.
The decision rule below was written to docs/decisions.md before any call and must not change after seeing results.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baselines as B
import eval_harness as H
import llm_gemini as G
import run_baselines as RB
import run_floors as R

OUT_PATH = "docs/results/llm_baseline.md"
EXPECTED_ROWS = 234
B_REFERENCE_MACRO_F1 = 67.8  # median over seeds, docs/results/baselines.md
# Decision rule (fixed before any call): primary model macro-F1 at least B plus 3.0 points. Not a significance test.
# The primary model is gemini-3.5-flash-lite since Amendment 4 (post-hoc, for availability); see llm_gemini.PRIMARY.
LLM_MIN_MACRO_F1 = 70.8
HARD_FLOOR_ACCURACY_PCT = 56.9
NEAR_DUP_RATIO = 0.85  # assumption: a sentence pair at or above this similarity is treated as a near-duplicate
PREFIX_CHARS = 60
# Evaluation ids whose content is paraphrased in the prompt's guideline text (owner finding 2026-11-16). Report only:
# the sensitivity block excludes them; the decision rule still uses all 234 sentences.
EXPOSED_IDS = [44, 46, 147, 230]
INVALID = "invalid"
DEV_MAX_ID = H.CALIBRATION_MAX_ID
MODELS = {"primary": G.PRIMARY, "secondary": G.SECONDARY}
ABORT_AFTER_FAILURES = 3

# Paid-tier list prices in USD per 1M tokens (Google pricing page, read by the owner on 2026-11-16).
# (valid through date, input, output); thinking tokens are billed as output. The free tier costs 0.
PRICES = {
    G.MODEL_FLASH: [("2026-12-31", 0.75, 3.75), ("9999-12-31", 1.50, 7.50)],
    G.MODEL_LITE: [("9999-12-31", 0.30, 2.50)],
}
POST_HOC_NOTE = "(post-hoc: the primary model was replaced after its result was known, decisions.md Amendment 4)"
PRICE_SOURCE = "Google pricing page, read by the owner on 2026-11-16"
pct = R.pct


def price_for(model, on_date):
    for until, p_in, p_out in PRICES[model]:
        if on_date <= until:
            return p_in, p_out
    raise ValueError("no price for date")


def cost_usd(model, usage, on_date):
    """Equivalent paid-tier cost of one usage record {input, output, thinking}."""
    p_in, p_out = price_for(model, on_date)
    return (usage["input"] * p_in + (usage["output"] + usage["thinking"]) * p_out) / 1e6


def decide(macro_f1_pct):
    return "IMPROVED" if macro_f1_pct >= LLM_MIN_MACRO_F1 else "NOT IMPROVED"


def _norm(text):
    return " ".join(text.lower().split())


def similarity(a, b):
    """difflib ratio on lowercased text (autojunk off, so long sentences are compared in full)."""
    return difflib.SequenceMatcher(None, _norm(a), _norm(b), autojunk=False).ratio()


def has_near_duplicate(sentence, eval_sentences, threshold=NEAR_DUP_RATIO):
    return any(similarity(sentence, e) >= threshold for e in eval_sentences)


def prompt_sentences(prompt):
    """The example sentences inside the prompt (lines that start with 'Sentence: ')."""
    return re.findall(r"^Sentence: (.*)$", prompt, flags=re.M)


def check_prompt_leak(prompt, eval_sentences, threshold=NEAR_DUP_RATIO):
    """Compare every example in the prompt with every evaluation sentence.
    Returns the number of evaluation sentences hit by whole-sentence equality, by a shared 60-character prefix
    and by similarity at or above the threshold, plus the list of hits (example index, eval index, ratio)."""
    ex = prompt_sentences(prompt)
    whole, prefix, ratio, hits = set(), set(), set(), []
    for j, e in enumerate(eval_sentences):
        for i, x in enumerate(ex):
            r = similarity(x, e)
            if _norm(x) == _norm(e):
                whole.add(j)
            if _norm(x)[:PREFIX_CHARS] == _norm(e)[:PREFIX_CHARS]:
                prefix.add(j)
            if r >= threshold:
                ratio.add(j)
            if r >= threshold or _norm(x)[:PREFIX_CHARS] == _norm(e)[:PREFIX_CHARS]:
                hits.append((i, j, round(r, 3)))
    return {"examples": len(ex), "evaluated": len(eval_sentences), "whole": len(whole), "prefix": len(prefix),
            "ratio": len(ratio), "hits": hits}


def prompt_example_ids(all_rows, eval_sentences=None):
    """Ids of the examples in the prompt: per class, the first two ids in id order among ids 1 to 20 whose sentence
    has no near-duplicate (ratio at least NEAR_DUP_RATIO) in the evaluation set."""
    if eval_sentences is None:
        eval_sentences = list(H.load_eval_data()[0]["sentence"])
    dev = all_rows[all_rows["id"].astype(int) <= DEV_MAX_ID].copy()
    dev["id"] = dev["id"].astype(int)
    dev = dev.sort_values("id")
    dev = dev[~dev["sentence"].map(lambda t: has_near_duplicate(t, eval_sentences))]
    ids = []
    for c in G.LABELS:
        ids += [int(i) for i in dev[dev["label"] == c]["id"].head(2)]
    return sorted(ids)


def dev_sentences(all_rows, n=None):
    """Dev sentences for measuring: ids 1 to 20 minus the prompt example ids, in id order."""
    skip = set(prompt_example_ids(all_rows))
    d = all_rows.copy()
    d["id"] = d["id"].astype(int)
    d = d[(d["id"] <= DEV_MAX_ID) & (~d["id"].isin(skip)) & d["label"].isin(G.LABELS)].sort_values("id")
    return d if n is None else d.head(n)


def substitute_invalid(y_true, y_pred, classes):
    """Bootstrap needs predictions inside the class list: a prediction outside it becomes a wrong class
    (the next class after the true one), so it counts as an error."""
    out = []
    for t, p in zip(y_true, y_pred):
        if p in classes:
            out.append(p)
        else:
            out.append(classes[(classes.index(t) + 1) % len(classes)])
    return np.array(out, dtype=object)


def evaluate_predictions(y_true, y_pred, groups, classes):
    m = H.metrics(y_true, y_pred, classes)
    boot = H.cluster_bootstrap(y_true, substitute_invalid(list(y_true), list(y_pred), classes), groups, classes=classes)
    return m, boot


def sensitivity_rows(df, preds):
    """Report only: accuracy and macro-F1 of each model on the evaluation rows that are not in EXPOSED_IDS."""
    keep = ~df["id"].isin(EXPOSED_IDS).to_numpy()
    y = df["label"].to_numpy()[keep]
    out = {}
    for name, p in preds.items():
        m = H.metrics(y, np.array(p, dtype=object)[keep], H.CLASSES)
        out[name] = {"n": int(keep.sum()), "accuracy": m["accuracy"], "macro_f1": m["macro_f1"]}
    return out


def model_b_subset(df, splits):
    """Model B on the same subset: median over seeds of the harness out-of-fold predictions (B is still trained on all training folds)."""
    keep = ~df["id"].isin(EXPOSED_IDS).to_numpy()
    per_seed = []
    for seed in H.SEEDS:
        oof = H.oof_predictions(df, B.fit_predict_tfidf, splits, seed)
        per_seed.append(H.metrics(df["label"].to_numpy()[keep], oof[keep], H.CLASSES))
    summ = H.summarize(per_seed)
    return {"n": int(keep.sum()), "accuracy": summ["accuracy"][0], "macro_f1": summ["macro_f1"][0]}


def source_of(notes):
    m = re.search(r"source=(\w+)", notes)
    return m.group(1) if m else "no_source_tag"


def provenance_table(df, preds):
    """Report only: accuracy and macro-F1 (classes present in the group) per label provenance group."""
    groups = df["notes"].map(source_of)
    rows = []
    for g in ("human_adjudicated", "two_ai_agree", "claude_only", "no_source_tag"):
        mask = (groups == g).to_numpy()
        n = int(mask.sum())
        if not n:
            continue
        y = df["label"].to_numpy()[mask]
        present = [c for c in G.LABELS if (y == c).any()]
        cells = []
        for name in preds:
            p = np.array(preds[name], dtype=object)[mask]
            m = H.metrics(y, p, present)
            cells.append(f"{pct(m['accuracy'])} / {pct(m['macro_f1'])}")
        rows.append((g, n, ", ".join(f"{c} {int((y == c).sum())}" for c in present), cells))
    return rows


def build_report(df, preds, usage, prompt_hash, args_info, b_row, b_subset=None):
    """preds: {model: list of labels in df order (INVALID allowed)}; usage: {model: summed usage}; pure, no network."""
    today = datetime.date.today().isoformat()
    names = list(preds)
    res = {n: evaluate_predictions(df["label"], preds[n], df["cik"], H.CLASSES) for n in names}
    lines = ["# LLM baseline (Gemini) on the labels (single run per sentence, no tuning)", "",
             "All numbers are measured (M). Values are percentages. One run per sentence, so there is no spread over seeds; "
             "the uncertainty is the cluster bootstrap over ciks (2,000 resamples, seed 0). Same 234 evaluation sentences as the other baselines.", "",
             "## Fixed settings", "",
             f"- Models: primary {G.PRIMARY} (used for the decision), secondary {G.SECONDARY} (reported only). Free tier. Date of this report: {today}.",
             f"- The primary model was replaced for availability: {G.PRIMARY} became primary after {G.SECONDARY} was unavailable on 2026-11-16, "
             "and the owner decided this after the result of " + G.PRIMARY + " was known (decisions.md, Amendment 4); "
             + G.SECONDARY + " is an extra report if it becomes available. The verdict is therefore post-hoc, not a clean pre-registered pass.",
             f"- Prompt: {G.PROMPT_PATH}, sha256 {prompt_hash}. Input: the sentence only (no section). Frozen. The examples and the instruction wording were developed on ids 1 to 20 only; the guideline text is the project's labeling standard and was refined by adjudicating labeled sentences (decisions.md, Clarification and Amendment 2).",
             f"- Request: temperature {G.TEMPERATURE} (may be silently ignored by these models), thinking level "
             + ", ".join(f"{m}: {G.THINKING_LEVEL[m]}" for m in names)
             + f" (thinking cannot be turned off and counts as output tokens), max output tokens {G.MAX_OUTPUT_TOKENS}, "
             + ("JSON response restricted to the three labels." if args_info["schema"] else "no response schema (strict parser on a one-word reply)."),
             "- An invalid output is retried once; if still invalid it counts as wrong (never as a correct label).",
             ] + ([f"- Models run for this report: {', '.join(names)} (the other model was not run)."] if len(names) < len(MODELS) else []) + [
             "",
             "## Decision rule (fixed before any call)", "",
             f"- IMPROVED if the primary model's macro-F1 on the {len(df)} sentences is at least {LLM_MIN_MACRO_F1:.1f} (model B median {B_REFERENCE_MACRO_F1:.1f} plus 3.0 points). Otherwise NOT IMPROVED.",
             "- This is a decision rule, not a significance test.", "",
             f"## Three classes, n = {len(df)}", "",
             "| metric | " + " | ".join(names) + " | B TF-IDF + LR (median over seeds) |", "|---|" + "---|" * (len(names) + 1)]
    for m in RB.metric_rows(H.CLASSES):
        lines.append(f"| {m} | " + " | ".join(pct(res[n][0][m]) for n in names) + f" | {pct(b_row[m])} |")
    lines += ["", "| model | accuracy [95% interval] | macro-F1 [95% interval] |", "|---|---|---|"]
    for n in names:
        b = res[n][1]
        lines.append(f"| {n} | " + " | ".join(f"{pct(b[k][0])} [{pct(b[k][1])} to {pct(b[k][2])}]" for k in ("accuracy", "macro_f1")) + " |")
    lines += ["", "Invalid outputs (counted as wrong): " + ", ".join(f"{n} {sum(p == INVALID for p in preds[n])}" for n in names)
              + ". In the bootstrap an invalid output is replaced by a wrong class.", ""]

    dfd = B.hard_subset(df)
    pred_by_id = {n: dict(zip(df["id"], preds[n])) for n in names}
    lines += [f"## Hard question: Business and MD&A rows, concrete versus vague (report only), n = {len(dfd)}", "",
              "Accuracy counts a risk prediction as an error; macro-F1 averages concrete and vague, as for model D. "
              f"Floor (training majority, docs/results/baselines.md): accuracy {HARD_FLOOR_ACCURACY_PCT:.1f}.", "",
              "| model | accuracy [95% interval] | macro-F1 (two classes) [95% interval] |", "|---|---|---|"]
    for n in names:
        pd_ = [pred_by_id[n][i] for i in dfd["id"]]
        m, b = evaluate_predictions(dfd["label"], pd_, dfd["cik"], B.HARD_CLASSES)
        lines.append(f"| {n} | {pct(m['accuracy'])} [{pct(b['accuracy'][1])} to {pct(b['accuracy'][2])}] | "
                     f"{pct(m['macro_f1'])} [{pct(b['macro_f1'][1])} to {pct(b['macro_f1'][2])}] |")
    lines += ["", "## Bias check by label provenance (report only)", "",
              "Cells show accuracy / macro-F1 over the classes present in the group. Rows without a source tag (for example ids 21 to 50, labeled blind) "
              "are listed separately; their labeler is not recorded in the source field.", "",
              "| provenance | rows | classes | " + " | ".join(names) + " |", "|---|---|---|" + "---|" * len(names)]
    for g, n_rows, classes, cells in provenance_table(df, preds):
        lines.append(f"| {g} | {n_rows} | {classes} | " + " | ".join(cells) + " |")
    lines += ["", "Small groups give unstable numbers; read them as a check for a gap, not as results.", ""]
    sens = sensitivity_rows(df, preds)
    lines += ["## Sensitivity: excluding exposed ids (report only, not part of the decision rule)", "",
              f"Evaluation ids {EXPOSED_IDS} are paraphrased in the prompt's guideline text (decisions.md, Amendment 2) and are removed here; "
              f"n = {next(iter(sens.values()))['n']} sentences. The decision below still uses all {len(df)}.", "",
              "| model | accuracy | macro-F1 |", "|---|---|---|"]
    for n in names:
        lines.append(f"| {n} | {pct(sens[n]['accuracy'])} | {pct(sens[n]['macro_f1'])} |")
    if b_subset:
        lines.append(f"| B TF-IDF + LR (median over seeds, trained on all training folds) | {pct(b_subset['accuracy'])} | {pct(b_subset['macro_f1'])} |")
    lines += [""]
    lines += ["## Tokens and equivalent cost", "",
              f"Prices in USD per 1M tokens ({PRICE_SOURCE}); thinking tokens are billed as output. The free tier cost 0; the paid-tier equivalent is shown.", "",
              "| model | input tokens | output tokens | thinking tokens | equivalent cost through 2026-12-31 | from 2027-01-01 |", "|---|---|---|---|---|---|"]
    for n in names:
        u = usage[n]
        lines.append(f"| {n} | {u['input']} | {u['output']} | {u['thinking']} | ${cost_usd(n, u, '2026-12-31'):.4f} | ${cost_usd(n, u, '2027-01-01'):.4f} |")
    primary = G.PRIMARY
    if primary in res:
        decision = [f"Primary model {primary}: macro-F1 {pct(res[primary][0]['macro_f1'])} against the threshold {LLM_MIN_MACRO_F1:.1f}.", "",
                    f"LLM DECISION: {decide(100 * res[primary][0]['macro_f1'])}", POST_HOC_NOTE, ""]
    else:  # the decision rule belongs to the primary model only; never give a verdict for another model
        decision = [f"Models in this report: {', '.join(names)}. The primary model {primary} was not run, so the rule is not applied.", "",
                    f"LLM DECISION: not evaluated (primary model {primary} not run)", ""]
    lines += ["", "## Decision", ""] + decision + [
              "## What this says and does not say", "",
              "About 190 of the 256 labels come from AI labelers (Claude and a second AI), so an LLM score measures agreement with AI labels, "
              "not with an independent truth. One run per sentence with a temperature setting that may be ignored, so the outputs may vary between runs. "
              "n = 234 sentences from 97 companies. Free-tier content may be used by Google to improve its products; the data are public SEC sentences and the guideline.", ""]
    return "\n".join(lines)


def check_model_b(df, splits):
    """Recompute model B with the existing harness; its median macro-F1 must round to the reference."""
    per_seed, _, boot = RB.evaluate(df, splits, B.fit_predict_tfidf, H.CLASSES)
    summ = H.summarize(per_seed)
    got = round(100 * summ["macro_f1"][0], 1)
    assert got == B_REFERENCE_MACRO_F1, f"model B median macro-F1 is {got}, expected {B_REFERENCE_MACRO_F1}: stop and report"
    return {k: v[0] for k, v in summ.items()}


def make_clients(which, prompt, args, sleep=None):
    keys = ["primary", "secondary"] if which == "both" else [which]
    kw = {} if sleep is None else {"sleep": sleep}
    return {MODELS[k]: G.GeminiClassifier(MODELS[k], prompt, use_schema=not args.no_schema, pace_s=args.sleep, **kw) for k in keys}


def do_check_prompt(prompt, prompt_hash):
    df, _ = H.load_eval_data()
    res = check_prompt_leak(prompt, list(df["sentence"]))
    print(f"Prompt sha256 {prompt_hash}; {res['examples']} examples against {res['evaluated']} evaluation sentences.")
    print(f"evaluation sentences hit: whole sentence {res['whole']}, {PREFIX_CHARS}-character prefix {res['prefix']}, "
          f"similarity ratio >= {NEAR_DUP_RATIO} {res['ratio']} (ratio threshold is an assumption)")
    for i, j, r in res["hits"]:
        print(f"  example {i} vs evaluation row {j} (id {int(df['id'].iloc[j])}): ratio {r}")
    if res["whole"] or res["prefix"] or res["ratio"]:
        print("CHECK FAILED: the prompt overlaps the evaluation set")
        raise SystemExit(1)
    print("CHECK PASSED: 0 hits")


def do_dry_run(prompt, prompt_hash, all_rows, args):
    dev = dev_sentences(all_rows)
    two = dev.head(2)
    model = G.PRIMARY
    print(f"DRY RUN: no API call, no key read. Prompt {G.PROMPT_PATH}, sha256 {prompt_hash}, {len(prompt)} characters.")
    print(f"Prompt examples (ids): {prompt_example_ids(all_rows)}; dev sentences below are ids {list(two['id'])}.")
    print(f"POST {G.request_url(model)}")
    print("Header: x-goog-api-key: <value of environment variable GEMINI_API_KEY, not printed>")
    print("Header: Content-Type: application/json")
    for k, (_, row) in enumerate(two.iterrows()):
        body = G.build_request_body(prompt, row["sentence"], model, use_schema=not args.no_schema)
        print(f"\n--- JSON body for dev sentence id {row['id']} (model {model}) ---")
        if k:
            body["systemInstruction"]["parts"][0]["text"] = f"<identical to the first body: the prompt above, sha256 {prompt_hash[:12]}>"
        print(json.dumps(body, indent=2, ensure_ascii=False))
    print(f"\nSecondary model {G.SECONDARY} differs only in the URL model name and thinkingLevel {G.THINKING_LEVEL[G.SECONDARY]!r}.")


def do_measure(prompt, all_rows, args):
    dev = dev_sentences(all_rows, args.measure)
    if len(dev) < args.measure:
        print(f"Only {len(dev)} dev sentences are available (ids 1 to 20 minus the prompt examples); using {len(dev)}.")
    today = datetime.date.today().isoformat()
    clients = make_clients(args.model, prompt, args)
    for model, cl in clients.items():
        first, second, recs = [], [], []
        for _, row in dev.iterrows():
            r = cl.classify(row["sentence"])
            first.append(r["label"] or INVALID)
            recs.append(r["usage"])
        for _, row in dev.iterrows():
            r = cl.classify(row["sentence"], use_cache=False)  # second pass bypasses the cache
            second.append(r["label"] or INVALID)
            recs.append(r["usage"])
        n_calls = len(recs)
        mean = {k: sum(r[k] for r in recs) / n_calls for k in ("input", "output", "thinking")}
        print(f"\n== {model}: {len(dev)} dev sentences, two passes ({n_calls} usage records, schema={'off' if args.no_schema else 'on'})")
        print(f"mean tokens per sentence: input {mean['input']:.0f}, output {mean['output']:.0f}, thinking {mean['thinking']:.0f}")
        for label, d in (("through 2026-12-31", "2026-12-31"), ("from 2027-01-01", "2027-01-01")):
            c = cost_usd(model, mean, d)
            print(f"  paid-tier equivalent {label}: ${c:.6f} per sentence; 234 sentences ${c * 234:.4f}; 200,000 sentences ${c * 200000:,.2f}")
        print(f"  ({PRICE_SOURCE}; free tier actual cost 0; E = estimate from {len(dev)} sentences)")
        diff = sum(a != b for a, b in zip(first, second))
        print(f"label differences between the two passes: {diff} of {len(dev)}; invalid in pass 1: {first.count(INVALID)}, pass 2: {second.count(INVALID)}")
        gold = list(dev["label"])
        print(f"agreement with the labels on these dev sentences (report only): pass 1 {sum(a == g for a, g in zip(first, gold))}/{len(dev)}, pass 2 {sum(a == g for a, g in zip(second, gold))}/{len(dev)}")


def do_run(prompt, prompt_hash, args):
    df, _ = H.load_eval_data()
    assert len(df) == EXPECTED_ROWS, f"expected {EXPECTED_ROWS} evaluation rows, got {len(df)}"
    splits = H.make_splits(df)
    H.assert_no_group_leak(df, splits)
    b_row = check_model_b(df, splits)  # stops before any call if the reference does not reproduce
    print(f"Model B reproduced: median macro-F1 {100 * b_row['macro_f1']:.1f}. Starting calls (cache first).")
    clients = make_clients(args.model, prompt, args)
    preds, usage = {}, {}
    for model, cl in clients.items():
        out, tot, fails = [], {"input": 0, "output": 0, "thinking": 0}, 0
        for i, s in enumerate(df["sentence"], 1):
            try:
                r = cl.classify(s)
            except (G.ApiError, G.StopRun) as e:
                print(f"STOP at sentence {i} of {len(df)} for {model}: {e}")
                print("Results so far are cached; fix the cause and run again.")
                raise SystemExit(1)
            fails = fails + 1 if r["label"] is None else 0
            out.append(r["label"] or INVALID)
            for k in tot:
                tot[k] += r["usage"][k]
            if fails >= ABORT_AFTER_FAILURES:
                print(f"STOP: {fails} invalid outputs in a row for {model}; check the request and the prompt.")
                raise SystemExit(1)
            if i % 20 == 0:
                print(f"{model}: {i}/{len(df)}", flush=True)
        preds[model], usage[model] = out, tot
    report = build_report(df, preds, usage, prompt_hash, {"schema": not args.no_schema}, b_row, model_b_subset(df, splits))
    print(report)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(report)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="default: print the request, make no call")
    mode.add_argument("--measure", type=int, metavar="N", help="N dev sentences (ids 1 to 20 minus the prompt example ids), two passes")
    mode.add_argument("--check-prompt", action="store_true", help="near-duplicate check of the prompt examples against the 234 evaluation sentences; no call")
    mode.add_argument("--run", action="store_true", help="classify the 234 evaluation sentences and write the report")
    ap.add_argument("--model", choices=["primary", "secondary", "both"], default="both")
    ap.add_argument("--no-schema", action="store_true", help="send no response schema; strict parser on a one-word reply")
    ap.add_argument("--sleep", type=float, default=6.0, help="seconds between network calls (default 6, a conservative guess)")
    args = ap.parse_args(argv)
    prompt, prompt_hash = G.load_prompt()
    all_rows = H.load_all_rows()
    try:
        if args.check_prompt:
            do_check_prompt(prompt, prompt_hash)
        elif args.run:
            do_run(prompt, prompt_hash, args)
        elif args.measure:
            do_measure(prompt, all_rows, args)
        else:
            do_dry_run(prompt, prompt_hash, all_rows, args)
    except (G.ApiError, G.StopRun) as e:
        print(f"STOP: {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
