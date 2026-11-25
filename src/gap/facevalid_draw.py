"""Face-validity sample of the claim-gap score (item 8 of docs/decisions.md "Pre-registration: claim-gap score and validation"; no outcome, no test).
Run from the repository root:
  python src/gap/facevalid_draw.py
Input: data/gap/company_year.parquet (main population only), data/student/sentence_labels_routed.parquet (columns sid, accession, section, final_label; no text)
and the sentence texts of data/parse10k/<year>/sentences.parquet through the sentence id (local, git-ignored).
Draw (random seed 20261125): one random 10-K per company of the main population; the deciles of the gap are those of the whole main population (the registered
text: all main-population 10-Ks, not the one-per-company set); 15 of these 10-Ks from the highest decile (gap at or above the 90th percentile) and 15 from the
lowest decile (gap at or below the 10th percentile); the 30 are shuffled and numbered 1 to 30. Stops, reporting the counts, if either decile has fewer than 15 companies.
Output under data/facevalid/ (git-ignored; an existing to_read.csv is never overwritten):
  to_read.csv: id, filing_year, up to five Business or MD&A AI sentences of the 10-K with a concrete or vague label (random choice, seed 20261125; the label itself is
    not shown), the raw rd_over_revenue number, and the empty columns claims_vs_rd (more / equal / less / unsure) and notes. No gap, rank, decile or label.
  key.csv: id, accession, cik, decile, gap, rank_specificity, rank_rd_over_revenue, n.
Only aggregates are printed: the number of 10-Ks in each decile and the distribution of n in each decile.
"""
import argparse
import os
import random
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "classify"))
import teacher_sample as TS

TABLE = "data/gap/company_year.parquet"
ROUTED = "data/student/sentence_labels_routed.parquet"
OUT_DIR = "data/facevalid"
SEED = 20261125
PER_DECILE = 15
MAX_SENTENCES = 5
HARD = ("Business", "MD&A")
CV = ("concrete", "vague")
TABLE_COLUMNS = ["accession", "cik", "filing_year", "main_population", "n", "rd_over_revenue", "gap", "rank_specificity", "rank_rd_over_revenue"]
TO_READ_COLUMNS = ["id", "filing_year"] + [f"sentence_{i}" for i in range(1, MAX_SENTENCES + 1)] + ["rd_over_revenue", "claims_vs_rd", "notes"]
KEY_COLUMNS = ["id", "accession", "cik", "decile", "gap", "rank_specificity", "rank_rd_over_revenue", "n"]


class StopRun(Exception):
    pass


def cutoffs(main):
    """Decile cut-offs of the gap over the WHOLE main population (all its 10-Ks): the 10th and the 90th percentile."""
    return float(np.quantile(main["gap"], 0.10)), float(np.quantile(main["gap"], 0.90))


def one_per_company(main, rng):
    """One random 10-K per company (companies and accessions taken in sorted order, so the draw depends only on the seed and the data)."""
    rows = []
    for cik, g in main.sort_values(["cik", "accession"]).groupby("cik", sort=True):
        rows.append(g.iloc[[rng.randrange(len(g))]])
    return pd.concat(rows).reset_index(drop=True)


def draw(main, seed=SEED, per_decile=PER_DECILE):
    """The 30 selected 10-Ks with their decile (10 = highest, 1 = lowest), shuffled; also the candidate counts."""
    rng = random.Random(seed)
    lo, hi = cutoffs(main)
    one = one_per_company(main, rng)
    top = one[one["gap"] >= hi].sort_values("accession")
    bottom = one[one["gap"] <= lo].sort_values("accession")
    cand = {"companies": len(one), "cutoff low": lo, "cutoff high": hi, "top candidates": len(top), "bottom candidates": len(bottom)}
    if len(top) < per_decile or len(bottom) < per_decile:
        raise StopRun(f"a decile has fewer than {per_decile} companies: highest decile {len(top)}, lowest decile {len(bottom)} (of {len(one)} companies)")
    pick_top = top.iloc[sorted(rng.sample(range(len(top)), per_decile))].assign(decile=10)
    pick_bot = bottom.iloc[sorted(rng.sample(range(len(bottom)), per_decile))].assign(decile=1)
    sel = pd.concat([pick_top, pick_bot]).reset_index(drop=True)
    order = list(range(len(sel)))
    rng.shuffle(order)
    sel = sel.iloc[order].reset_index(drop=True)
    sel["id"] = range(1, len(sel) + 1)
    return sel, cand


def sentence_texts(selected, routed_path=ROUTED, root=TS.DATA_ROOT, seed=SEED):
    """For each selected 10-K up to five Business or MD&A AI sentences with a concrete or vague label, chosen at random (seed); returns {accession: [text]}."""
    r = pd.read_parquet(routed_path, columns=["sid", "accession", "section", "final_label"])
    r = r[r["accession"].isin(set(selected["accession"])) & r["section"].isin(HARD) & r["final_label"].isin(CV)]
    years = sorted(selected["filing_year"].unique())
    sent = TS.load_sentences(root, years)
    text = dict(zip(sent["sid"], sent["sentence"]))
    rng = random.Random(seed)
    out = {}
    for acc in sorted(selected["accession"]):
        sids = sorted(r.loc[r["accession"] == acc, "sid"])
        pick = rng.sample(sids, min(MAX_SENTENCES, len(sids)))
        missing = [s for s in pick if s not in text]
        if missing:
            raise StopRun(f"{len(missing)} sentences of {acc} are not in the parsed files")
        out[acc] = [text[s] for s in pick]
    return out


def tables(sel, texts):
    rows = []
    for r in sel.sort_values("id").itertuples():
        row = {"id": r.id, "filing_year": int(r.filing_year)}
        for i in range(MAX_SENTENCES):
            row[f"sentence_{i + 1}"] = texts[r.accession][i] if i < len(texts[r.accession]) else ""
        row.update({"rd_over_revenue": r.rd_over_revenue, "claims_vs_rd": "", "notes": ""})
        rows.append(row)
    to_read = pd.DataFrame(rows, columns=TO_READ_COLUMNS)
    key = sel.sort_values("id")[KEY_COLUMNS].reset_index(drop=True)
    return to_read, key


def aggregates(sel, cand, log=print):
    log(f"main population companies: {cand['companies']}; gap cut-offs over all main-population 10-Ks: 10th percentile {cand['cutoff low']:.4f}, 90th percentile {cand['cutoff high']:.4f}")
    log(f"companies (one 10-K each) in the highest decile: {cand['top candidates']}, in the lowest decile: {cand['bottom candidates']}")
    for dec, name in ((10, "highest decile"), (1, "lowest decile")):
        n = sel.loc[sel["decile"] == dec, "n"]
        q = n.quantile([0, .25, .5, .75, 1]).tolist()
        log(f"{name}: {len(n)} 10-Ks drawn; n (concrete plus vague sentences) min {q[0]:.0f}, quartiles {q[1]:.1f} / {q[2]:.1f} / {q[3]:.1f}, max {q[4]:.0f}; "
            f"n = 1: {int((n == 1).sum())}, 2: {int((n == 2).sum())}, 3 to 4: {int(n.between(3, 4).sum())}, 5 or more: {int((n >= 5).sum())}")


def run(table_path=TABLE, routed_path=ROUTED, root=TS.DATA_ROOT, out_dir=OUT_DIR, per_decile=PER_DECILE, log=print):
    to_read_path, key_path = os.path.join(out_dir, "to_read.csv"), os.path.join(out_dir, "key.csv")
    if os.path.exists(to_read_path):
        raise StopRun(f"{to_read_path} exists and may hold the owner's answers; it is never overwritten")
    tab = pd.read_parquet(table_path, columns=TABLE_COLUMNS)
    main = tab[tab["main_population"]].reset_index(drop=True)
    sel, cand = draw(main, SEED, per_decile)
    aggregates(sel, cand, log)
    texts = sentence_texts(sel, routed_path, root, SEED)
    to_read, key = tables(sel, texts)
    os.makedirs(out_dir, exist_ok=True)
    with open(to_read_path, "x", encoding="utf-8", newline="") as f:  # 'x': never overwrites
        f.write(to_read.to_csv(index=False, lineterminator="\n"))
    with open(key_path, "w", encoding="utf-8", newline="") as f:
        f.write(key.to_csv(index=False, lineterminator="\n"))
    log(f"written: {to_read_path} and {key_path} (git-ignored); the sentence texts stay in the local file only")
    return sel, to_read, key


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
