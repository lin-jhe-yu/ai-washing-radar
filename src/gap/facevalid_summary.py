"""Counts of face-validity answers (no sentence text, no reason text, no score, no outcome).
Run from the repository root after the answers are filled in:
  python src/gap/facevalid_summary.py                              # the owner's answers in data/facevalid/to_read.csv
  python src/gap/facevalid_summary.py --answers <file>             # any other answer file (for example a second reader's)
The answer file needs the columns id and claims_vs_rd (more / equal / less / unsure); it may have other columns such as reason or notes, which are never read.
Only id and claims_vs_rd of the answer file and id and decile of key.csv are read; key.csv is joined here only. Prints, per decile (10 = highest gap, 1 = lowest gap), the
number of 10-Ks, the answers more / equal / less / unsure, the number not answered (blank), the share of "more" among the 10-Ks with a substantive answer (more, equal
or less: the unsure answers are EXCLUDED from the denominator) and the total number of unsure answers. Any other value stops the run and lists the ids only. Descriptive only.
Note: the first version of this script counted an unsure answer as answered (it stayed in the denominator); the share is now computed without the unsure answers.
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


def load(answers_path=TO_READ, key_path=KEY):
    a = pd.read_csv(answers_path, usecols=["id", "claims_vs_rd"], dtype=str, keep_default_na=False)  # other columns (reason, notes, sentences) are never read
    k = pd.read_csv(key_path, usecols=["id", "decile"], dtype=str, keep_default_na=False)
    if set(a["id"]) != set(k["id"]) or len(a) != len(k):
        raise StopRun("the ids of the answer file and of key.csv differ")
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
        substantive = c["more"] + c["equal"] + c["less"]  # unsure is excluded from the denominator
        rows.append({"decile": name, "10-Ks": len(g), "not answered": len(g) - sum(c.values()), **c,
                     "share more % (unsure excluded)": 100 * c["more"] / substantive if substantive else float("nan")})
    return pd.DataFrame(rows)


def make_parser():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--answers", "--to-read", dest="answers", default=TO_READ, help="answer file with the columns id and claims_vs_rd (default: the owner's answers)")
    ap.add_argument("--key", default=KEY)
    return ap


def main(argv=None):
    a = make_parser().parse_args(argv)
    try:
        t = summary(load(a.answers, a.key))
    except (StopRun, FileNotFoundError) as e:
        print(f"STOP: {e}")
        return 1
    print(t.to_string(index=False, float_format=lambda v: f"{v:.1f}"))
    print(f"unsure answers in total: {int(t['unsure'].sum())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
