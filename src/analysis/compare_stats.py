"""Compare two per-file stats tables (single machine against Spark, or any two runs) on accession.

Usage: python src/analysis/compare_stats.py <left> <right> [--left-name NAME] [--right-name NAME] [--max-lines 50]
<left> and <right> are a Parquet file or a folder of part files (Spark output: part-*.parquet; names starting with _ or . are skipped).
Prints row counts, accessions on one side only, duplicate accessions, the sum of each numeric column per side, and for every
common column the number of files that differ and the net difference (right minus left, numeric columns only), then the
differing accessions with both values (at most --max-lines lines). Exit code 1 if anything differs, 0 if identical.
Columns present on one side only (for example key and n_sentences, written by local_parse.py) are listed but do not count as a difference.
Pandas and pyarrow only. Tags: this is a comparison tool; it does not interpret why values differ.
"""
import argparse
import os
import sys

import pandas as pd

KEY = "accession"


def load(path):
    """Parquet file or folder of Parquet part files -> one DataFrame."""
    if os.path.isdir(path):
        files = []
        for root, _, names in os.walk(path):
            files += [os.path.join(root, n) for n in names if n.endswith(".parquet") and not n.startswith(("_", "."))]
        if not files:
            raise SystemExit(f"no .parquet files under {path}")
        return pd.concat([pd.read_parquet(f) for f in sorted(files)], ignore_index=True)
    return pd.read_parquet(path)


def _same(a, b):
    """Element-wise equality where two missing values count as equal."""
    return (a == b) | (a.isna() & b.isna())


def compare(left, right):
    """Return a dict describing the comparison of two stats DataFrames (both need an accession column)."""
    for name, df in (("left", left), ("right", right)):
        if KEY not in df.columns:
            raise ValueError(f"{name} table has no {KEY} column")
    res = {"rows": (len(left), len(right)),
           "duplicates": (int(left[KEY].duplicated().sum()), int(right[KEY].duplicated().sum()))}
    lu, ru = left.drop_duplicates(KEY, keep="first"), right.drop_duplicates(KEY, keep="first")
    ls, rs = set(lu[KEY]), set(ru[KEY])
    res["only_left"], res["only_right"] = sorted(ls - rs), sorted(rs - ls)
    common = [c for c in left.columns if c in right.columns and c != KEY]
    res["only_left_cols"] = [c for c in left.columns if c not in right.columns]
    res["only_right_cols"] = [c for c in right.columns if c not in left.columns]
    res["columns"] = common
    numeric = [c for c in common if pd.api.types.is_numeric_dtype(left[c]) and pd.api.types.is_numeric_dtype(right[c])]
    res["numeric"] = numeric
    res["sums"] = {c: (left[c].sum(), right[c].sum()) for c in numeric}
    m = lu.merge(ru, on=KEY, suffixes=("_l", "_r"), how="inner")
    res["joined"] = len(m)
    res["differ"], res["net"], res["diff_rows"] = {}, {}, []
    for c in common:
        a, b = m[c + "_l"], m[c + "_r"]
        bad = ~_same(a, b)
        res["differ"][c] = int(bad.sum())
        if c in numeric:
            res["net"][c] = (b - a).sum()
        for acc, x, y in zip(m.loc[bad, KEY], a[bad], b[bad]):
            res["diff_rows"].append((acc, c, x, y))
    res["diff_rows"].sort(key=lambda r: (str(r[0]), r[1]))
    res["identical"] = (res["rows"][0] == res["rows"][1] and not res["only_left"] and not res["only_right"]
                        and res["duplicates"] == (0, 0) and not any(res["differ"].values()))
    return res


def report(res, lname="left", rname="right", max_lines=50, out=print):
    out(f"rows: {lname} {res['rows'][0]}, {rname} {res['rows'][1]}; joined on {KEY}: {res['joined']}")
    out(f"duplicate {KEY} rows: {lname} {res['duplicates'][0]}, {rname} {res['duplicates'][1]} (first row kept for the join)")
    out(f"{KEY} only in {lname}: {len(res['only_left'])}; only in {rname}: {len(res['only_right'])}")
    for label, ids in ((lname, res["only_left"]), (rname, res["only_right"])):
        for a in ids[:10]:
            out(f"  only in {label}: {a}")
    if res["only_left_cols"] or res["only_right_cols"]:
        out(f"columns only in {lname}: {res['only_left_cols']}; only in {rname}: {res['only_right_cols']} (not compared)")
    out(f"sums of numeric columns ({lname} / {rname}):")
    for c in res["numeric"]:
        out(f"  {c}: {res['sums'][c][0]} / {res['sums'][c][1]}")
    out(f"files that differ per column, and net difference ({rname} minus {lname}) over the joined files:")
    for c in res["columns"]:
        net = f", net {res['net'][c]}" if c in res["net"] else ""
        out(f"  {c}: {res['differ'][c]} files{net}")
    rows = res["diff_rows"]
    out(f"differing values: {len(rows)} (showing at most {max_lines})")
    for acc, c, x, y in rows[:max_lines]:
        out(f"  {acc} {c}: {lname}={x} {rname}={y}")
    if len(rows) > max_lines:
        out(f"  ... {len(rows) - max_lines} more not shown")
    out("IDENTICAL" if res["identical"] else "DIFFERENT")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("left")
    ap.add_argument("right")
    ap.add_argument("--left-name", default="left")
    ap.add_argument("--right-name", default="right")
    ap.add_argument("--max-lines", type=int, default=50)
    a = ap.parse_args(argv)
    res = compare(load(a.left), load(a.right))
    report(res, a.left_name, a.right_name, a.max_lines)
    return 0 if res["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
