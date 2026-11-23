"""Draw the 10-K sentence sample for the manual check (filing years 2022 and 2026). No API call, no key, nothing printed but counts.

Run from the repository root:
  python src/analysis/sample_check.py
Input: data/parse10k/<year>/sentences.parquet (years 2022 and 2026), the 1,500 teacher-labeled sentences (data/teacher/batch1_ids.csv) and
the 234 evaluation sentences (docs/labels/labels_lawrence.csv) for the exclusions, and data/student/sentence_labels_routed.parquet for the
hidden key only.
Sampling: random.Random(20261122); 60 sentences per year: Business 20, MD&A 15, Risk Factors 25; at most 1 sentence per accession;
no sentence whose text is in the training set (1,500) or in the evaluation set (234), and none that is a near-duplicate (difflib ratio at
least 0.85) of an evaluation sentence (checked only for the candidates that would be drawn, because a check of all 72,000 sentences is far
too slow; the number of candidates skipped for this reason is printed). The strata are filled in the order Business, MD&A, Risk Factors; the sampled rows are shuffled.
Output (git-ignored): data/samplecheck/to_label.csv (id, year, section, sentence, is_ai_related, is_complete_sentence; the last two
columns blank; no student label) and data/samplecheck/key.csv (id, sid, year, section, final_label, label_source). An existing to_label.csv
is never overwritten (it may hold the owner's answers) unless --force is given. If a stratum has too few sentences, nothing is written and
the counts are reported.
"""
import argparse
import hashlib
import os
import random
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "classify"))
import eval_harness as H
import teacher_label as TL
import teacher_sample as TS

SEED = 20261122
YEARS = (2022, 2026)
QUOTA = {"Business": 20, "MD&A": 15, "Risk Factors": 25}
OUT_DIR = "data/samplecheck"
ROUTED = "data/student/sentence_labels_routed.parquet"
TO_LABEL_COLUMNS = ["id", "year", "section", "sentence", "is_ai_related", "is_complete_sentence"]
KEY_COLUMNS = ["id", "sid", "year", "section", "final_label", "label_source"]


class StopRun(Exception):
    pass


def sentence_pool(root, years):
    """All parsed sentences of the given years with their sid."""
    return TS.load_sentences(root, years)


def exclusions(pool, train_texts, eval_texts):
    """Rows that may be sampled and counts of the removed rows by reason (exact text only; near-duplicates are checked while drawing)."""
    ex = {}
    m = pool["sentence"].isin(set(train_texts))
    ex["text is a training sentence"] = int(m.sum())
    pool = pool[~m]
    m = pool["sentence"].isin(set(eval_texts))
    ex["text is an evaluation sentence"] = int(m.sum())
    return pool[~m].reset_index(drop=True), ex


def near_eval(eval_texts):
    """Function text -> True if the text is a near-duplicate (difflib ratio >= 0.85) of an evaluation sentence."""
    ev = list(eval_texts)
    return lambda text: bool(TS.near_duplicates([text], ev)[0])


def draw(pool, years=YEARS, quota=QUOTA, seed=SEED, is_bad=None):
    """One sentence per accession; a candidate for which is_bad(text) is true is skipped. Returns (sampled frame,
    {(year, section): number of accessions available}, shortfalls, number skipped by is_bad)."""
    rng = random.Random(seed)
    parts, avail, short, skipped = [], {}, {}, 0
    for y in years:
        used = set()
        for sec, n in quota.items():
            sub = pool[(pool["year"] == y) & (pool["section"] == sec)]
            idx = list(sub.sort_values(["accession", "pos"], kind="stable").index)
            rng.shuffle(idx)
            avail[(y, sec)] = int(sub["accession"].nunique())  # the most that "one per accession" allows
            take = []
            for i in idx:
                a = pool.at[i, "accession"]
                if a in used:
                    continue
                if is_bad is not None and is_bad(pool.at[i, "sentence"]):
                    skipped += 1
                    continue
                used.add(a)
                take.append(i)
                if len(take) == n:
                    break
            if len(take) < n:
                short[(y, sec)] = (len(take), n)
            parts.append(pool.loc[take])
    out = pd.concat(parts)
    order = list(range(len(out)))
    rng.shuffle(order)  # the year is not visible in the order
    return out.iloc[order].reset_index(drop=True), avail, short, skipped


def run(root=TS.DATA_ROOT, teacher_dir=TS.OUT_DIR, eval_path=H.LABEL_PATH, routed_path=ROUTED, out_dir=OUT_DIR, years=YEARS,
        quota=QUOTA, force=False, log=print, check_eval_size=True):
    to_label, key_path = os.path.join(out_dir, "to_label.csv"), os.path.join(out_dir, "key.csv")
    if os.path.exists(to_label) and not force:
        raise StopRun(f"{to_label} exists and may hold answers; it is not overwritten (use --force only if it is empty)")
    pool = sentence_pool(root, years)
    train = TL.load_batch(1, teacher_dir, root)
    eval_texts = TS.load_eval_sentences(eval_path, check_eval_size)
    log(f"sentences read: {len(pool)} (years {', '.join(map(str, years))}); training sentences {len(train)}; evaluation sentences {len(eval_texts)}")
    pool, ex = exclusions(pool, list(train["sentence"]), eval_texts)
    for k, v in ex.items():
        log(f"excluded, {k}: {v}")
    sample, avail, short, skipped = draw(pool, years, quota, is_bad=near_eval(eval_texts))
    log(f"candidates skipped as near-duplicates of an evaluation sentence while drawing: {skipped}")
    log("accessions available per stratum (year, section): " + ", ".join(f"{y} {s}: {n}" for (y, s), n in avail.items()))
    if short:
        for (y, s), (got, want) in short.items():
            log(f"SHORT: {y} {s} has {got} of {want} sentences")
        raise StopRun("a stratum has too few sentences; nothing was written")
    routed = pd.read_parquet(routed_path, columns=["sid", "final_label", "label_source"]).drop_duplicates("sid").set_index("sid")
    missing = [s for s in sample["sid"] if s not in routed.index]
    if missing:
        raise StopRun(f"{len(missing)} sampled sentences are not in {routed_path}")
    sample["id"] = range(1, len(sample) + 1)
    os.makedirs(out_dir, exist_ok=True)
    tl = sample[["id", "year", "section", "sentence"]].assign(is_ai_related="", is_complete_sentence="")[TO_LABEL_COLUMNS]
    tl.to_csv(to_label, index=False, lineterminator="\n")
    key = sample[["id", "sid", "year", "section"]].assign(final_label=sample["sid"].map(routed["final_label"]),
                                                          label_source=sample["sid"].map(routed["label_source"]))[KEY_COLUMNS]
    key.to_csv(key_path, index=False, lineterminator="\n")
    log("sampled sentences by year and section:\n" + pd.crosstab(sample["year"], sample["section"], margins=True).to_string())
    log(f"accessions: {sample['accession'].nunique()} (one sentence each); written: {to_label} and {key_path} (git-ignored)")
    log(f"sha256 of the id list (year, section, sid in id order): "
        + hashlib.sha256("\n".join(f"{r.year},{r.section},{r.sid}" for r in sample.itertuples()).encode()).hexdigest())
    return sample


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="overwrite an existing to_label.csv")
    a = ap.parse_args(argv)
    try:
        run(force=a.force)
    except (StopRun, TS.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
