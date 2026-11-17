"""Select the gold subset for the owner's blind labeling and write the two files.

Pre-registered rule (docs/decisions.md, 2026-11-17 Gold subset: pre-registration):
- Pool: evaluation sentences (eval_harness.load_eval_data) whose section is Business or MD&A.
- Excluded: few-shot example ids, exposed ids, and every sentence whose current label may come from the owner
  (source=human_adjudicated, ids of the blind labeling round, ids of the adjudication log).
- Sample n = min(54, pool size) with random.Random(SEED), then shuffled with the same generator.
- No stratification; no model output and no label value is used for the selection.
Outputs (git-ignored): data/gold/gold_sheet.csv (the owner opens it) and data/gold/gold_key.csv (the owner must not open it).
Run from the repo root: python src/classify/gold_select.py
"""
import hashlib
import os
import random
import re
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_harness as H

SEED = 20261117
N_TARGET = 54
MIN_POOL = 50
SECTIONS = ("Business", "MD&A")
FEWSHOT_IDS = (1, 2, 3, 4, 6, 7)
EXPOSED_IDS = (44, 46, 147, 230)
BLIND_PATH = "docs/labels/blind_agreement_ids21-50.csv"
ADJ_PATH = "docs/labels/adjudications.csv"
OUT_DIR = "data/gold"
SHEET_COLS = ["gold_id", "section", "sentence", "label", "note"]
KEY_COLS = ["gold_id", "eval_id", "cik", "existing_label", "provenance"]


def source_of(notes):
    m = re.search(r"source=(\w+)", str(notes))
    return m.group(1) if m else "no_source_tag"


def build_pool(df, owner_ids):
    """df: evaluation rows (columns id, cik, section, sentence, label, notes). Returns (pool, excluded_counts).
    A row is counted under the first reason that applies, in the order of the dict."""
    pool = df[df["section"].isin(SECTIONS)].copy()
    n_section = len(pool)
    reasons = {"fewshot_ids": lambda r: int(r["id"]) in FEWSHOT_IDS,
               "exposed_ids": lambda r: int(r["id"]) in EXPOSED_IDS,
               "owner_label_possible": lambda r: source_of(r["notes"]) == "human_adjudicated" or int(r["id"]) in owner_ids}
    counts, drop = {}, pd.Series(False, index=pool.index)
    for name, fn in reasons.items():
        hit = pool.apply(fn, axis=1) & ~drop
        counts[name] = int(hit.sum())
        drop |= hit
    return pool[~drop].reset_index(drop=True), {"section_pool": n_section, **counts}


def select(pool, seed=SEED, n=N_TARGET):
    """Deterministic sample and shuffle. Returns (sheet, key) DataFrames with a new gold_id 1..n."""
    if len(pool) < MIN_POOL:
        raise SystemExit(f"STOP: pool after exclusions is {len(pool)}, smaller than {MIN_POOL}")
    k = min(n, len(pool))
    rng = random.Random(seed)
    idx = rng.sample(range(len(pool)), k)  # already in random order
    rng.shuffle(idx)
    chosen = pool.iloc[idx].reset_index(drop=True)
    gid = list(range(1, k + 1))
    sheet = pd.DataFrame({"gold_id": gid, "section": chosen["section"], "sentence": chosen["sentence"], "label": "", "note": ""})
    key = pd.DataFrame({"gold_id": gid, "eval_id": chosen["id"].astype(int), "cik": chosen["cik"],
                        "existing_label": chosen["label"], "provenance": chosen["notes"].map(source_of)})
    return sheet[SHEET_COLS], key[KEY_COLS]


def write_files(sheet, key, out_dir=OUT_DIR):
    os.makedirs(out_dir, exist_ok=True)
    p1, p2 = os.path.join(out_dir, "gold_sheet.csv"), os.path.join(out_dir, "gold_key.csv")
    sheet.to_csv(p1, index=False)
    key.to_csv(p2, index=False)
    return p1, p2


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def owner_ids_from_files():
    ids = set(int(i) for i in pd.read_csv(BLIND_PATH)["id"]) | set(int(i) for i in pd.read_csv(ADJ_PATH)["id"])
    return ids


def main():
    df, _ = H.load_eval_data()
    pool, counts = build_pool(df, owner_ids_from_files())
    sheet, key = select(pool)
    p1, p2 = write_files(sheet, key)
    print(f"section pool: {counts['section_pool']}")
    for k in ("fewshot_ids", "exposed_ids", "owner_label_possible"):
        print(f"excluded ({k}): {counts[k]}")
    print(f"pool after exclusions: {len(pool)}")
    print(f"selected: {len(sheet)}  seed: {SEED}")
    print(f"sha256 gold_sheet.csv: {sha256(p1)}")
    print(f"sha256 gold_key.csv: {sha256(p2)}")


if __name__ == "__main__":
    main()
