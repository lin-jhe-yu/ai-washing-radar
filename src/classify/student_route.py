"""Route low-confidence student labels to the Gemini 3.5 Flash Lite teacher (docs/decisions.md 2026-11-22 "Student calibration report and the routing rule for low-confidence labels").

Rule: a sentence whose maximum predicted probability is strictly below 0.5 gets the teacher label; every other sentence keeps the
student label. Run from the repository root:
  python src/classify/student_route.py                        # dry run (default): aggregates only, no API call, key not read
  python src/classify/student_route.py --run --max-usd 10.0   # the real run; the key comes from the environment variable GEMINI_API_KEY
Input: data/student/sentence_labels.parquet (written by student_apply.py: sid, year, section, accession, label, p_concrete, p_risk,
p_vague, in_train; no text). The sentence texts of the routed rows are read from data/parse10k/<year>/sentences.parquet through sid.
One teacher call per unique text (the label is applied to every copy). Labels already in the teacher cache (key: model, prompt hash and
sentence) or in data/teacher/batch1_labels.parquet are reused without a call. The frozen prompt, the cache, the workers and the cost cap
are those of teacher_label.py. An invalid teacher output keeps the student label (label_source student_invalid).
Output: data/student/sentence_labels_routed.parquet (all input columns plus final_label and label_source) and
docs/results/student_routing.md (aggregates only). Nothing is written if the run stops before every needed label exists.
Never prints or writes sentence text, and never prints the key.
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import llm_gemini as G
import teacher_label as TL
import teacher_sample as TS

IN_PATH = "data/student/sentence_labels.parquet"
OUT_PARQUET = "data/student/sentence_labels_routed.parquet"
OUT_MD = "docs/results/student_routing.md"
THRESHOLD = 0.5  # registered: strictly below
REQUIRED = ["sid", "year", "section", "accession", "label", "in_train"]
DEFAULT_MAX_USD = 10.0
INVALID = TL.INVALID


class StopRun(Exception):
    pass


def read_labels(path=IN_PATH):
    """Read the student's sentence labels with the real column names and check them; returns (frame, probability columns)."""
    if not os.path.exists(path):
        raise StopRun(f"missing {path}; run student_apply.py first")
    df = pd.read_parquet(path)
    pcols = [c for c in df.columns if c.startswith("p_")]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing or len(pcols) < 2:
        raise StopRun(f"{path} lacks the expected columns {missing or 'p_<class>'}; found {list(df.columns)}")
    if not df["sid"].is_unique:
        raise StopRun("sentence ids are not unique")
    return df, pcols


def routed_mask(df, pcols, threshold=THRESHOLD):
    """Strictly below the threshold: a maximum probability of exactly 0.5 is not routed."""
    return (df[pcols].to_numpy().max(axis=1) < threshold)


def cache_label(cl, sentence):
    """Valid label in the teacher cache for this sentence, else None (no call)."""
    p = cl._cache_path(sentence)
    if os.path.exists(p):
        lab = json.load(open(p, encoding="utf-8")).get("label")
        return lab if lab in G.LABELS else None
    return None


def batch1_texts(teacher_dir, root):
    """{text: label} for the valid teacher labels of batch 1 (the files written by teacher_label.py), {} if they do not exist."""
    lp = TL.labels_path(1, teacher_dir)
    if not (os.path.exists(lp) and os.path.exists(TS.ids_path(1, teacher_dir))):
        return {}
    ids = TL.load_batch(1, teacher_dir, root)
    lab = pd.read_parquet(lp, columns=["sid", "label"])
    m = ids.merge(lab, on="sid")
    m = m[m["label"].isin(G.LABELS)]
    return dict(zip(m["sentence"], m["label"]))


def plan(df, pcols, root=TS.DATA_ROOT, teacher_dir=TS.OUT_DIR, cache_dir=G.CACHE_DIR, prompt=None, threshold=THRESHOLD):
    """Everything a dry run reports, and what a real run needs. Reads texts only for the routed rows and keeps them in memory."""
    prompt = prompt or TL.check_prompt()[0]
    m = routed_mask(df, pcols, threshold)
    routed = df[m].copy()
    texts = TS.load_sentences(root, sorted(df["year"].unique()))
    text_of = dict(zip(texts["sid"], texts["sentence"]))
    missing = [s for s in routed["sid"] if s not in text_of]
    if missing:
        raise StopRun(f"{len(missing)} routed sentences are not in the parsed files")
    routed["_text"] = routed["sid"].map(text_of)
    uniq = list(dict.fromkeys(routed["_text"]))
    cl = TL.make_classifier(prompt, 0.0, cache_dir=cache_dir)
    b1 = batch1_texts(teacher_dir, root)
    known, source = {}, {}
    for t in uniq:
        c, b = cache_label(cl, t), b1.get(t)
        if c or b:
            known[t], source[t] = c or b, ("cache and batch 1" if c and b else "cache" if c else "batch 1")
    to_send = [t for t in uniq if t not in known]
    return {"mask": m, "routed": routed, "unique": uniq, "known": known, "known_source": source, "to_send": to_send,
            "est_usd": len(to_send) * TL.EST_USD_PER_SENTENCE}


def dry_run_lines(df, pl, max_usd):
    r = pl["routed"]
    L = ["DRY RUN (no API call, the key is not read, nothing is written)",
         f"sentences: {len(df)}; strictly below {THRESHOLD}: {len(r)} ({100 * len(r) / max(len(df), 1):.1f}%)",
         "below the threshold by year: " + ", ".join(f"{k}: {v}" for k, v in r["year"].value_counts().sort_index().items()),
         "below the threshold by section: " + ", ".join(f"{k}: {v}" for k, v in r["section"].value_counts().items()),
         "below the threshold by in_train: " + ", ".join(f"{k}: {v}" for k, v in r["in_train"].value_counts().items()),
         f"unique texts after exact-duplicate removal: {len(pl['unique'])}",
         f"already labeled: {len(pl['known'])} ("
         + ", ".join(f"{k}: {v}" for k, v in pd.Series(pl["known_source"]).value_counts().items()) + ")" if pl["known"] else
         "already labeled: 0",
         f"would be sent: {len(pl['to_send'])}",
         f"estimated cost at {TL.EST_USD_PER_SENTENCE} USD per sentence (E, arithmetic): {pl['est_usd']:.2f} USD; cap {max_usd} USD"
         + (" (ABOVE the cap: a real run would refuse to start)" if pl["est_usd"] > max_usd else "")]
    return L


def apply_labels(df, pl, teacher_label):
    """Final labels. teacher_label: {text: label or invalid} for every routed text. Returns the output frame (no text)."""
    out = df.copy()
    out["final_label"] = out["label"]
    out["label_source"] = "student"
    r = pl["routed"]
    tl = r["_text"].map(teacher_label)
    ok = tl.isin(G.LABELS)
    out.loc[r.index[ok], "final_label"] = tl[ok].to_numpy()
    out.loc[r.index[ok], "label_source"] = "teacher"
    out.loc[r.index[~ok], "label_source"] = "student_invalid"
    return out


def report_lines(df, out, pl, calls, est_cost, note=""):
    r_idx = pl["routed"].index
    L = ["# Student routing", "",
         "Aggregates only, no sentence text. M = measured, E = arithmetic. Rule (docs/decisions.md 2026-11-22 \"Student calibration report and the routing rule for low-confidence labels\"): a sentence "
         f"whose maximum predicted probability is strictly below {THRESHOLD} gets the Gemini 3.5 Flash Lite teacher label (frozen prompt, one call per "
         "unique text, cache reused); every other sentence keeps the student label; an invalid teacher output keeps the student label. "
         "The teacher labels are AI labels, not owner-verified." + note, "",
         f"- Sentences: {len(df)}. Routed (strictly below {THRESHOLD}): {len(r_idx)} ({100 * len(r_idx) / len(df):.1f}%). Unique routed texts: {len(pl['unique'])}.",
         f"- Labels reused without a call: {len(pl['known'])} texts; teacher calls made in this run: {calls}; estimated cost of this run (E): {est_cost:.4f} USD.",
         f"- Label source: " + ", ".join(f"{k}: {v}" for k, v in out["label_source"].value_counts().items()),
         f"- Invalid teacher outputs (student label kept): {int((out['label_source'] == 'student_invalid').sum())} sentences.",
         f"- Labels changed by routing: {int((out['label'] != out['final_label']).sum())}.", "",
         "Routed sentences by year, section and in_train:", "", "```",
         pd.crosstab(pl['routed']['year'], pl['routed']['section'], margins=True).to_string(), "",
         pl["routed"]["in_train"].value_counts().to_string(), "```", "",
         "Label source by year:", "", "```", pd.crosstab(out["year"], out["label_source"], margins=True).to_string(), "```", "",
         "Label before (student) and after (final), all sentences:", "", "```",
         pd.DataFrame({"before": out["label"].value_counts(), "after": out["final_label"].value_counts()}).fillna(0).astype(int).to_string(), "```", "",
         "Label before and after, routed sentences only:", "", "```",
         pd.DataFrame({"before": out.loc[r_idx, "label"].value_counts(), "after": out.loc[r_idx, "final_label"].value_counts()}).fillna(0).astype(int).to_string(),
         "```", ""]
    return L


def run(do_run=False, max_usd=DEFAULT_MAX_USD, workers=TL.DEFAULT_WORKERS, pace_s=TL.DEFAULT_PACE_S, in_path=IN_PATH, out_parquet=OUT_PARQUET,
        out_md=OUT_MD, root=TS.DATA_ROOT, teacher_dir=TS.OUT_DIR, cache_dir=G.CACHE_DIR, transport=None, sleep=None, log=print, today=None):
    prompt, _ = TL.check_prompt()
    df, pcols = read_labels(in_path)
    pl = plan(df, pcols, root, teacher_dir, cache_dir, prompt)
    for line in dry_run_lines(df, pl, max_usd) if not do_run else []:
        log(line)
    if not do_run:
        return None
    if pl["est_usd"] > max_usd:
        raise StopRun(f"the estimated cost {pl['est_usd']:.2f} USD is above the cap {max_usd} USD; nothing was sent")
    log(f"real run: {len(pl['routed'])} routed rows, {len(pl['unique'])} unique texts, {len(pl['known'])} already labeled, "
        f"{len(pl['to_send'])} to send, estimated {pl['est_usd']:.2f} USD (E), cap {max_usd} USD")
    results, stop = TL.label_sentences(pl["to_send"], prompt, max_usd, workers, pace_s, transport, sleep, cache_dir, today)
    teacher = dict(pl["known"])
    calls, cost = 0, 0.0
    for t, r in zip(pl["to_send"], results):
        if r is not None:
            teacher[t] = r["label"]
            calls += 0 if r["cached"] else 1
            cost += r["cost_usd"]
    done = sum(r is not None for r in results)
    if done < len(pl["to_send"]):
        log(f"INCOMPLETE: {done} of {len(pl['to_send'])} labels obtained; nothing was written (the cache is kept; run the same command again)")
        if stop:
            log("STOP: " + stop)
        return None
    out = apply_labels(df, pl, teacher)
    os.makedirs(os.path.dirname(out_parquet) or ".", exist_ok=True)
    out.to_parquet(out_parquet, index=False)
    text = "\n".join(report_lines(df, out, pl, calls, cost))
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(text)
    log(text)
    log(f"written: {out_parquet} and {out_md}")
    if stop:
        log("STOP: " + stop)
    return out


def main(argv=None, transport=None, sleep=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true", help="make the teacher calls (default: dry run)")
    ap.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    ap.add_argument("--workers", type=int, default=TL.DEFAULT_WORKERS)
    ap.add_argument("--pace-s", type=float, default=TL.DEFAULT_PACE_S)
    a = ap.parse_args(argv)
    if a.workers < 1 or a.pace_s < 0.06 * a.workers:
        print("STOP: workers must be at least 1 and pace-s at least 0.06 times the workers (rate under 1,000 requests per minute)")
        return 1
    try:
        run(a.run, a.max_usd, a.workers, a.pace_s, transport=transport, sleep=sleep)
    except (StopRun, TS.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
