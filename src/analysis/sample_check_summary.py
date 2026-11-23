"""Aggregates of the owner's manual sentence check (precision of is_ai_related and complete-sentence rate), counts only.

Run from the repository root after the owner filled data/samplecheck/to_label.csv:
  python src/analysis/sample_check_summary.py
Reads only the columns year, section, id, is_ai_related and is_complete_sentence (never the sentence text) and prints, per year, per section
and overall: the number of checked sentences, the share answered yes and its Wilson 95 percent interval. Accepted answers (any case): y, yes,
1, true / n, no, 0, false. A blank answer is not counted (reported); any other value stops the run and lists the ids. No sentence text in
the output.
"""
import argparse
import math
import sys

import pandas as pd

PATH = "data/samplecheck/to_label.csv"
YES, NO = {"y", "yes", "1", "true"}, {"n", "no", "0", "false"}
QUESTIONS = (("is_ai_related", "precision of is_ai_related (share yes)"), ("is_complete_sentence", "complete-sentence rate (share yes)"))
Z = 1.96


class StopRun(Exception):
    pass


def wilson(k, n, z=Z):
    """Wilson score interval for k successes in n trials; (nan, nan) for n = 0."""
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def parse_answer(v):
    """True, False, or None for blank; raises ValueError for any other value."""
    t = str(v).strip().lower()
    if t in ("", "nan"):
        return None
    if t in YES:
        return True
    if t in NO:
        return False
    raise ValueError(t)


def load(path=PATH):
    df = pd.read_csv(path, usecols=["id", "year", "section", "is_ai_related", "is_complete_sentence"], dtype=str, keep_default_na=False)
    bad = {}
    for col, _ in QUESTIONS:
        vals, ids = [], []
        for i, v in zip(df["id"], df[col]):
            try:
                vals.append(parse_answer(v))
            except ValueError:
                ids.append(i)
                vals.append(None)
        df[col] = vals
        if ids:
            bad[col] = ids
    if bad:
        raise StopRun("answers other than yes or no in " + "; ".join(f"{c}: ids {', '.join(i)}" for c, i in bad.items()))
    return df


def table(df, col, by):
    rows = []
    groups = list(df.groupby(by)) if by else [("all", df)]
    for name, g in groups:
        ans = g[col].dropna()
        k, n = int(ans.sum()), len(ans)
        lo, hi = wilson(k, n)
        rows.append({"group": name, "sentences": len(g), "answered": n, "blank": len(g) - n, "yes": k,
                     "share": k / n if n else float("nan"), "low": lo, "high": hi})
    return pd.DataFrame(rows)


def fmt(t):
    f = lambda x: "n/a" if pd.isna(x) else f"{100 * x:.1f}"
    L = ["| group | sentences | answered | blank | yes | share % | Wilson 95% interval % |", "|---|---|---|---|---|---|---|"]
    for r in t.itertuples():
        L.append(f"| {r.group} | {r.sentences} | {r.answered} | {r.blank} | {r.yes} | {f(r.share)} | {f(r.low)} to {f(r.high)} |")
    return "\n".join(L)


def summary(df, log=print):
    out = {}
    for col, title in QUESTIONS:
        for by in ("year", "section", None):
            t = table(df, col, by)
            out[(col, by)] = t
            log(f"{title}, by {by or 'all sentences'}:\n{fmt(t)}\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--path", default=PATH)
    a = ap.parse_args(argv)
    try:
        summary(load(a.path))
    except (StopRun, FileNotFoundError) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
