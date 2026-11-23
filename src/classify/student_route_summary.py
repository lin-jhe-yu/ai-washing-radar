"""Post-routing summary of the student labels (counts only; no sentence text, no API call, no key).

Run from the repository root after student_route.py --run wrote data/student/sentence_labels_routed.parquet:
  python src/classify/student_route_summary.py
It reads only that file and appends (or replaces, on a rerun) the section "## Post-routing summary" at the end of
docs/results/student_routing.md; everything above that section is left unchanged. The routing rule and the routing script are not touched.
Tables: (1) the label by section and filing year before (student label) and after routing (final_label); (2) for Business and MD&A only,
the share of concrete among concrete plus vague before and after, by year; (3) label_source counts by section.
The run stops if a column is missing or if the counts do not sum to the expected number of sentences (145,414).
"""
import argparse
import os
import sys

import pandas as pd

IN_PATH = "data/student/sentence_labels_routed.parquet"
MD_PATH = "docs/results/student_routing.md"
EXPECTED_ROWS = 145414
REQUIRED = ["sid", "year", "section", "label", "final_label", "label_source"]
CLASSES = ["concrete", "risk", "vague"]
SOURCES = ["student", "teacher", "student_invalid"]
HEADING = "## Post-routing summary"
HARD = ["Business", "MD&A"]


class StopRun(Exception):
    pass


def load(path=IN_PATH, expected_rows=EXPECTED_ROWS):
    if not os.path.exists(path):
        raise StopRun(f"missing {path}; run student_route.py --run first")
    df = pd.read_parquet(path)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise StopRun(f"{path} lacks the columns {missing}; found {list(df.columns)}")
    if len(df) != expected_rows:
        raise StopRun(f"{len(df)} rows, expected {expected_rows}")
    for col, allowed in (("label", CLASSES), ("final_label", CLASSES), ("label_source", SOURCES)):
        bad = sorted(set(df[col]) - set(allowed))
        if bad:
            raise StopRun(f"unexpected values in {col}: {bad}")
    return df


def label_table(df):
    """Per section and year: counts of each class before (label) and after (final_label), and the number of sentences."""
    rows = []
    for (sec, yr), g in df.groupby(["section", "year"]):
        b, a = g["label"].value_counts(), g["final_label"].value_counts()
        rows.append({"section": sec, "year": int(yr), **{f"before {c}": int(b.get(c, 0)) for c in CLASSES},
                     **{f"after {c}": int(a.get(c, 0)) for c in CLASSES}, "n": len(g)})
    t = pd.DataFrame(rows)
    if int(t["n"].sum()) != len(df) or int(t[[f"before {c}" for c in CLASSES]].sum().sum()) != len(df) \
            or int(t[[f"after {c}" for c in CLASSES]].sum().sum()) != len(df):
        raise StopRun("the section by year counts do not sum to the number of sentences")
    return t


def concrete_share(df, sections=HARD):
    """For the given sections, by year (and 'all years'): concrete and vague counts and the share concrete / (concrete + vague), before and after."""
    d = df[df["section"].isin(sections)]
    rows = []
    for yr, g in list(d.groupby("year")) + [("all years", d)]:
        r = {"year": yr, "n": len(g)}
        for tag, col in (("before", "label"), ("after", "final_label")):
            c, v = int((g[col] == "concrete").sum()), int((g[col] == "vague").sum())
            r[f"{tag} concrete"], r[f"{tag} vague"] = c, v
            r[f"{tag} share"] = None if c + v == 0 else 100 * c / (c + v)
        rows.append(r)
    return pd.DataFrame(rows)


def source_table(df):
    t = pd.crosstab(df["section"], df["label_source"]).reindex(columns=SOURCES, fill_value=0)
    t["All"] = t.sum(axis=1)
    t.loc["All"] = t.sum()
    if int(t.loc["All", "All"]) != len(df):
        raise StopRun("the label_source counts do not sum to the number of sentences")
    return t


def md_table(t):
    cols = list(t.columns)
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in t.iterrows():
        L.append("| " + " | ".join("n/a" if v is None or (isinstance(v, float) and pd.isna(v)) else f"{v:.1f}" if isinstance(v, float) else str(v)
                                   for v in r) + " |")
    return "\n".join(L)


def build_section(df):
    lt, cs, st = label_table(df), concrete_share(df), source_table(df)
    cs_sec = {s: concrete_share(df, [s]) for s in HARD}
    L = [HEADING, "",
         f"Counts only, no sentence text. M = measured. Source: data/student/sentence_labels_routed.parquet, {len(df)} sentences (all counts below sum to this). "
         "Before = the student label; after = final_label (the teacher label for sentences routed under the rule of the decision of 2026-11-22, "
         "the student label otherwise). The teacher labels are AI labels, not owner-verified. This section is descriptive: it shows how routing changed "
         "the labels, it does not say which labels are right.", "",
         "### 1. Label by section and filing year, before and after routing", "", md_table(lt), "",
         "### 2. Business and MD&A only: share of concrete among concrete plus vague (percent), by filing year", "",
         "Business and MD&A together:", "", md_table(cs), ""]
    for s in HARD:
        L += [f"{s} alone:", "", md_table(cs_sec[s]), ""]
    L += ["### 3. label_source counts by section", "", md_table(st.reset_index()), ""]
    return "\n".join(L), {"label": lt, "share": cs, "source": st}


def append_section(md_path, section):
    """Append the section, or replace an earlier copy of it; the text above the heading is never changed."""
    old = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
    head = old.split("\n" + HEADING)[0].rstrip("\n") if HEADING in old else old.rstrip("\n")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write((head + "\n\n" if head else "") + section.rstrip("\n") + "\n")


def run(in_path=IN_PATH, md_path=MD_PATH, expected_rows=EXPECTED_ROWS, log=print):
    df = load(in_path, expected_rows)
    section, tabs = build_section(df)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return tabs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--in-path", default=IN_PATH)
    ap.add_argument("--md-path", default=MD_PATH)
    a = ap.parse_args(argv)
    try:
        run(a.in_path, a.md_path)
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
