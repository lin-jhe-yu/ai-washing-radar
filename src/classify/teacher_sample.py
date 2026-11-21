"""Sampling of the sentences for the teacher (Gemini) labels, as pre-registered in docs/decisions.md
(2026-11-21 "Teacher-student plan: pre-registration of the sampling rule and the student acceptance rule").

Run from the repository root:
  python src/classify/teacher_sample.py --batch 1
  python src/classify/teacher_sample.py --batch 2     # refused unless data/teacher/batch1_ids.csv exists

Rule (fixed before any teacher label): random.Random(20261121); per batch Business 600, MD&A 400, Risk Factors 500; within each
section equal numbers per filing year as far as the year has enough sentences (the rest is spread over the other years);
at most 3 sentences per filing and at most 15 per company (cik), both counted over both batches; exclusions: the evaluation
sentences, exact duplicate texts, and sentences with difflib ratio >= 0.85 to any evaluation sentence.
Interpretations (not spelled out in the registration): of several exact copies of a text the first one (by year, accession,
row) is kept; the filing cap is also counted over both batches (stricter than per batch); the year is the filing year given by
the folder data/parse10k/<year>/; strata are filled one sentence at a time in turn, so no section gets the first pick of the caps.
Output: data/teacher/batch<N>_ids.csv (ids and metadata only, no sentence text; data/ is git-ignored).
The terminal shows counts only, never sentence text.
"""
import argparse
import hashlib
import os
import random
import sys
from collections import Counter

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_harness as H
import run_llm_baseline as RL

SEED = 20261121
YEARS = (2022, 2023, 2024, 2025, 2026)
SECTIONS = ("Business", "MD&A", "Risk Factors")
TARGETS = {"Business": 600, "MD&A": 400, "Risk Factors": 500}  # per batch
FILING_CAP = 3
COMPANY_CAP = 15
EXPECTED_EVAL_ROWS = 234
NEAR_DUP = RL.NEAR_DUP_RATIO  # 0.85
DATA_ROOT = "data/parse10k"
FILINGS_PATH = "data/bulk/filings.parquet"
OUT_DIR = "data/teacher"
ID_COLUMNS = ["sid", "batch", "year", "section", "accession", "cik"]


class StopRun(Exception):
    pass


def sentence_id(accession, section, sentence):
    return hashlib.sha256(f"{accession}\n{section}\n{sentence}".encode("utf-8")).hexdigest()[:16]


def ids_path(batch, out_dir=OUT_DIR):
    return os.path.join(out_dir, f"batch{batch}_ids.csv")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_sentences(root=DATA_ROOT, years=YEARS):
    """All parsed AI sentences: columns year, accession, section, sentence, pos (row in its file), sid."""
    frames = []
    for y in years:
        p = os.path.join(root, str(y), "sentences.parquet")
        if not os.path.exists(p):
            raise StopRun(f"missing {p}")
        d = pd.read_parquet(p, columns=["accession", "section", "sentence"])
        d.insert(0, "year", int(y))
        d["pos"] = np.arange(len(d))
        frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    df["sid"] = [sentence_id(a, s, t) for a, s, t in zip(df["accession"], df["section"], df["sentence"])]
    return df


def load_cik_map(path=FILINGS_PATH):
    f = pd.read_parquet(path, columns=["accession", "cik"]).drop_duplicates("accession")
    return dict(zip(f["accession"], f["cik"].astype(str)))


def load_eval_sentences(path=H.LABEL_PATH, check_size=True):
    df, _ = H.load_eval_data(path)
    if check_size and len(df) != EXPECTED_EVAL_ROWS:
        raise StopRun(f"expected {EXPECTED_EVAL_ROWS} evaluation sentences, found {len(df)}")
    return list(df["sentence"])


def _hist(strings):
    out = np.zeros((len(strings), 64), dtype=np.int32)
    for i, s in enumerate(strings):
        if s:
            out[i] = np.bincount(np.frombuffer(s.encode("utf-32-le"), dtype=np.uint32) % 64, minlength=64)
    return out


def near_duplicates(strings, eval_strings, threshold=NEAR_DUP, sim=RL.similarity):
    """Boolean array: True where difflib ratio (RL.similarity) to some evaluation sentence is >= threshold.

    A cheap upper bound prunes the pairs: ratio <= 2 * (common characters) / (len a + len b), and the common characters are
    at most the sum over 64 character buckets of the smaller count (bucketing only loosens the bound). Only pairs that pass
    the bound are compared with difflib, so the result is identical to comparing all pairs."""
    norm = lambda s: " ".join(s.lower().split())
    a, b = _hist([norm(s) for s in strings]), _hist([norm(s) for s in eval_strings])
    la, lb = a.sum(1), b.sum(1)
    flagged = np.zeros(len(strings), dtype=bool)
    for j, e in enumerate(eval_strings):
        denom = np.maximum(la + lb[j], 1)
        bound = 2.0 * np.minimum(a, b[j]).sum(1) / denom
        for i in np.nonzero((bound >= threshold - 1e-9) & ~flagged)[0]:
            if sim(strings[i], e) >= threshold:
                flagged[i] = True
    return flagged


def apply_exclusions(df, cik_map, eval_sentences, threshold=NEAR_DUP):
    """Return (eligible frame with a cik column, Counter of excluded rows by reason). Reasons are applied in this order."""
    ex = Counter()
    df = df.sort_values(["year", "accession", "pos"], kind="stable").reset_index(drop=True)
    keep = df["section"].isin(SECTIONS)
    ex["section not in Business, MD&A, Risk Factors"] = int((~keep).sum())
    df = df[keep]
    cik = df["accession"].map(cik_map)
    ex["accession without cik"] = int(cik.isna().sum())
    df = df.assign(cik=cik)[cik.notna()]
    exact = df["sentence"].isin(set(eval_sentences))
    ex["exact text of an evaluation sentence"] = int(exact.sum())
    df = df[~exact]
    near = near_duplicates(list(df["sentence"]), eval_sentences, threshold)
    ex[f"difflib ratio >= {threshold} to an evaluation sentence"] = int(near.sum())
    df = df[~near]
    dup = df["sentence"].duplicated(keep="first")
    ex["exact duplicate text (later copies)"] = int(dup.sum())
    df = df[~dup]
    return df.reset_index(drop=True), ex


def draw_batch(elig, rng, targets=TARGETS, years=YEARS, filing_used=None, company_used=None,
               filing_cap=FILING_CAP, company_cap=COMPANY_CAP):
    """Draw one batch from the eligible rows. Returns (list of row positions in elig, list of notes about moved quotas,
    dict section -> shortfall that could not be filled). filing_used and company_used (Counters of earlier batches) are
    copied, not changed."""
    fu, cu = Counter(filing_used or {}), Counter(company_used or {})
    acc, cik, sec, yr = elig["accession"].to_numpy(), elig["cik"].to_numpy(), elig["section"].to_numpy(), elig["year"].to_numpy()
    lists = {}
    for s in SECTIONS:  # fixed order of the shuffles, so the result depends on the seed and the data only
        for y in years:
            idx = np.nonzero((sec == s) & (yr == y))[0].tolist()
            rng.shuffle(idx)
            lists[(s, y)] = idx
    n_years = len(years)
    quota = {(s, y): targets[s] // n_years + (1 if k < targets[s] % n_years else 0)
             for s in SECTIONS for k, y in enumerate(years)}
    got, ptr, done = Counter(), Counter(), set()
    chosen, notes, short = [], [], {}

    def active():
        return [k for k in lists if k not in done and got[k] < quota[k]]

    todo = active()
    while todo:
        for k in todo:
            if k in done or got[k] >= quota[k]:
                continue
            lst, found = lists[k], False
            while ptr[k] < len(lst):
                i = lst[ptr[k]]
                ptr[k] += 1
                if fu[acc[i]] < filing_cap and cu[cik[i]] < company_cap:
                    fu[acc[i]] += 1
                    cu[cik[i]] += 1
                    got[k] += 1
                    chosen.append(i)
                    found = True
                    break
            if not found:  # stratum exhausted: spread the missing quota over the other years of the section
                s, y = k
                missing = quota[k] - got[k]
                quota[k] = got[k]
                done.add(k)
                receivers = [(s, z) for z in years if (s, z) not in done]
                moved = Counter()
                for n in range(missing if receivers else 0):
                    r = receivers[n % len(receivers)]
                    quota[r] += 1
                    moved[r[1]] += 1
                if receivers:
                    notes.append(f"{s} {y}: only {got[k]} usable sentences, {missing} moved to " +
                                 ", ".join(f"{z}: +{m}" for z, m in sorted(moved.items())))
                else:
                    short[s] = short.get(s, 0) + missing
                    notes.append(f"{s} {y}: only {got[k]} usable sentences, {missing} could not be placed in any year")
        todo = active()
    return chosen, notes, short


def check_constraints(ids, targets=TARGETS, filing_cap=FILING_CAP, company_cap=COMPANY_CAP):
    """Assertions on a finished id frame (both batches together when given)."""
    assert ids["sid"].is_unique, "duplicate sentence id"
    assert ids.groupby("accession").size().max() <= filing_cap, "filing cap violated"
    assert ids.groupby("cik").size().max() <= company_cap, "company cap violated"


def make_batch(batch, root=DATA_ROOT, filings=FILINGS_PATH, eval_path=H.LABEL_PATH, out_dir=OUT_DIR, years=YEARS,
               targets=TARGETS, check_eval_size=True, force=False, log=print):
    p = ids_path(batch, out_dir)
    prev = None
    if batch == 2:
        p1 = ids_path(1, out_dir)
        if not os.path.exists(p1):
            raise StopRun(f"batch 2 needs {p1}; draw batch 1 first")
        prev = pd.read_csv(p1, dtype=str, keep_default_na=False)
    elif batch != 1:
        raise StopRun("batch must be 1 or 2")
    df = load_sentences(root, years)
    log(f"parsed AI sentences read: {len(df)}")
    elig, ex = apply_exclusions(df, load_cik_map(filings), load_eval_sentences(eval_path, check_eval_size))
    log("excluded rows by reason (in this order):")
    for k, v in ex.items():
        log(f"  {k}: {v}")
    log(f"eligible rows: {len(elig)}")
    filing_used, company_used = Counter(), Counter()
    if prev is not None:
        filing_used, company_used = Counter(prev["accession"]), Counter(prev["cik"])
        before = len(elig)
        elig = elig[~elig["sid"].isin(set(prev["sid"]))].reset_index(drop=True)
        log(f"batch 1 rows removed from the pool: {before - len(elig)}")
    chosen, notes, short = draw_batch(elig, random.Random(SEED), targets, years, filing_used, company_used)
    for n in notes:
        log("moved: " + n)
    for s, m in short.items():
        log(f"SHORT: {s} is {m} sentences below its target")
    out = elig.iloc[chosen].assign(batch=batch)[ID_COLUMNS]
    out = out.sort_values(["section", "year", "accession", "sid"], kind="stable")
    both = pd.concat([prev[ID_COLUMNS], out.astype(str)]) if prev is not None else out
    check_constraints(both.assign(sid=both["sid"].astype(str)))
    csv = out.to_csv(index=False, lineterminator="\n")
    if os.path.exists(p) and open(p, encoding="utf-8").read() != csv and not force:
        raise StopRun(f"{p} exists and differs from this draw; use --force only if no label was made from it")
    os.makedirs(out_dir, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(csv)
    log(f"batch {batch}: {len(out)} sentences")
    log("counts by section and filing year:")
    tab = pd.crosstab(out["section"], out["year"], margins=True)
    log(tab.to_string())
    log(f"filings: {out['accession'].nunique()}, companies: {out['cik'].nunique()}, max per filing in this batch: "
        f"{out.groupby('accession').size().max()}, max per company over the batches: {both.groupby('cik').size().max()}")
    log(f"sha256 of {p}: {sha256_file(p)}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch", type=int, required=True, choices=(1, 2))
    ap.add_argument("--force", action="store_true", help="overwrite an id file that differs from this draw")
    a = ap.parse_args(argv)
    try:
        make_batch(a.batch, force=a.force)
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
