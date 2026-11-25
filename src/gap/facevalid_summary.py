"""Counts of the owner's face-validity answers (no sentence text, no outcome).
Run from the repository root after the owner filled data/facevalid/to_read.csv:
  python src/gap/facevalid_summary.py
Reads only the columns id and claims_vs_rd of to_read.csv and id and decile of key.csv; prints, per decile (10 = highest gap, 1 = lowest gap), the number of 10-Ks, the
answers more / equal / less / unsure, the share of "more" among the answered 10-Ks, and the total number of unsure answers. A blank answer is counted as not answered;
any other value stops the run and lists the ids. Descriptive only.
"""
import argparse
import os
import sys

import pandas as pd

TO_READ = "data/facevalid/to_read.csv"
KEY = "data/facevalid/key.csv"
ANSWERS = ("more", "equal", "less", "unsure")


class StopRun(Exception):
    pass


def load(to_read_path=TO_READ, key_path=KEY):
    a = pd.read_csv(to_read_path, usecols=["id", "claims_vs_rd"], dtype=str, keep_default_na=False)
    k = pd.read_csv(key_path, usecols=["id", "decile"], dtype=str, keep_default_na=False)
    if set(a["id"]) != set(k["id"]) or len(a) != len(k):
        raise StopRun("the ids of to_read.csv and key.csv differ")
    a["answer"] = a["claims_vs_rd"].str.strip().str.lower()
    bad = a[(a["answer"] != "") & ~a["answer"].isin(ANSWERS)]
    if len(bad):
        raise StopRun("answers other than " + " / ".join(ANSWERS) + " (or blank) for ids " + ", ".join(sorted(bad["id"], key=int)))
    return a.merge(k, on="id")


def summary(df):
    rows = []
    for dec, name in (("10", "highest gap decile"), ("1", "lowest gap decile")):
        g = df[df["decile"] == dec]
        c = {x: int((g["answer"] == x).sum()) for x in ANSWERS}
        ans = sum(c.values())
        rows.append({"decile": name, "10-Ks": len(g), "not answered": len(g) - ans, **c, "share more % (of answered)": 100 * c["more"] / ans if ans else float("nan")})
    return pd.DataFrame(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--to-read", default=TO_READ)
    ap.add_argument("--key", default=KEY)
    a = ap.parse_args(argv)
    try:
        t = summary(load(a.to_read, a.key))
    except (StopRun, FileNotFoundError) as e:
        print(f"STOP: {e}")
        return 1
    print(t.to_string(index=False, float_format=lambda v: f"{v:.1f}"))
    print(f"unsure answers in total: {int(t['unsure'].sum())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
