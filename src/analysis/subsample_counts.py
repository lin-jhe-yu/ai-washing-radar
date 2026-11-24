"""Event counts and sentence counts inside the XBRL subsamples of the AI group (read only; counts only, no shares by label or score, no sentence text).

Run from the repository root:
  python src/analysis/subsample_counts.py
Inputs: data/xbrl/coverage.parquet (join (a) booleans per 10-K), data/bulk/filings.parquet, data/bulk/entities.parquet and
data/student/sentence_labels_routed.parquet (only the columns accession and section are read: the AI sentences are only counted).
Population: operating-company 10-Ks, filing years 2022 to 2026, join (a) only, cik = the smallest cik of the accession, the window rules of
event_counts.py (12 and 24 months after the filing date, events strictly after the filing date, window end inclusive; a 10-K counts only if its
window ended on or before the latest filing date in filings.parquet). AI group: the accession has at least one AI sentence.
Subsamples: S1 = a value for any R&D tag and for any revenue tag; S2 = a value for any capex tag and for Assets (tag lists of xbrl_coverage.py).
1. For S1, S2 and the whole AI group: 10-Ks, distinct ciks, and by window the 10-Ks with a complete window, the number of 10-Ks with at least one event
   and the number of events (Item 4.02, NT 10-K, 10-K/A), by filing year. Windows of consecutive 10-Ks of one company overlap in the 24-month case, so
   the event totals are counts per 10-K window, not distinct events.
2. Distinct ciks with at least one event per window and subsample (among the 10-Ks with a complete window).
3. AI sentences per 10-K, in Business and MD&A and in all three sections: min, quartiles, max, and the number of 10-Ks with 0, 1, 2 to 4, 5 to 9, 10 or
   more by filing year; the share of AI 10-Ks without a Business or MD&A AI sentence.
4. Ciks of S1 with a 10-K in at least two different filing years.
Appends the section "## Subsample counts" to docs/results/xbrl_coverage.md (an earlier copy is replaced; the rest of the file is unchanged).
Stops if coverage.parquet lacks an accession key or one of the booleans needed (the columns are printed first).
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_counts as EC
import xbrl_coverage as X

COVERAGE = X.OUT_PARQUET
ROUTED = EC.ROUTED
FILINGS = EC.FILINGS
ENTITIES = EC.ENTITIES
MD_PATH = X.OUT_MD
HEADING = "## Subsample counts"
YEARS = EC.YEARS
WINDOWS = EC.WINDOWS
HARD = ("Business", "MD&A")
KEY_COLS = ["accession", "cik", "year", "has_ai"]
BIN_LABELS = ["0", "1", "2 to 4", "5 to 9", "10 or more"]
SUBSAMPLES = (("AI group", None), ("S1: R&D and revenue", "s1"), ("S2: capex and Assets", "s2"))


class StopRun(Exception):
    pass


def needed_columns():
    return KEY_COLS + [f"a_{t}" for g in ("R&D", "Revenue", "Capex", "Assets") for t in X.TAGS[g]]


def check_columns(cov, log=print):
    log("columns of coverage.parquet: " + ", ".join(cov.columns))
    missing = [c for c in needed_columns() if c not in cov.columns]
    if missing:
        raise StopRun("coverage.parquet lacks: " + ", ".join(missing))


def flags(cov):
    """Add the subsample flags (join (a) booleans)."""
    c = cov.copy()
    any_ = lambda g: c[[f"a_{t}" for t in X.TAGS[g]]].any(axis=1)
    c["s1"] = any_("R&D") & any_("Revenue")
    c["s2"] = any_("Capex") & any_("Assets")
    return c


def window_counts(t, ev, latest, months):
    """Per 10-K (accession, cik, date): complete window and the number of events of each type strictly after the filing date and on or before
    the window end (filing date plus `months` calendar months)."""
    t = t[["accession", "cik", "date"]].copy()
    t["end"] = t["date"] + pd.DateOffset(months=months)
    t["complete"] = t["end"] <= latest
    by = {code: {c: np.sort(g["date"].to_numpy()) for c, g in ev[ev["etype"] == code].groupby("cik")} for code, _ in EC.EVENTS}
    for code, _ in EC.EVENTS:
        n = np.zeros(len(t), dtype=int)
        for i, (c, d, e) in enumerate(zip(t["cik"], t["date"].to_numpy(), t["end"].to_numpy())):
            arr = by[code].get(c)
            if arr is not None:
                n[i] = np.searchsorted(arr, e, side="right") - np.searchsorted(arr, d, side="right")  # strictly after the date, inclusive end
        t[f"n_{code}"] = n
    return t


def sub_table(sub, months, years=YEARS):
    """By filing year: 10-Ks, ciks, 10-Ks with a complete window, and per event type the 10-Ks with an event and the number of events."""
    rows = []
    for y in list(years) + ["all"]:
        g = sub if y == "all" else sub[sub["year"] == y]
        e = g[g["complete"]]
        r = {"filing year": y, "10-Ks": len(g), "ciks": int(g["cik"].nunique()), "complete window": len(e)}
        for code, label in EC.EVENTS:
            r[f"{label}: 10-Ks"] = int((e[f"n_{code}"] > 0).sum())
            r[f"{label}: events"] = int(e[f"n_{code}"].sum())
        rows.append(r)
    return pd.DataFrame(rows)


def cik_events(sub):
    """Distinct ciks among the 10-Ks with a complete window and those with at least one event (any type, and each type)."""
    e = sub[sub["complete"]]
    r = {"ciks (complete window)": int(e["cik"].nunique())}
    anyn = sum(e[f"n_{c}"] for c, _ in EC.EVENTS) if len(e) else pd.Series(dtype=int)
    r["ciks with any event"] = int(e.loc[anyn > 0, "cik"].nunique()) if len(e) else 0
    for code, label in EC.EVENTS:
        r[f"ciks with {label}"] = int(e.loc[e[f"n_{code}"] > 0, "cik"].nunique())
    return r


def sentence_counts(routed_path, accessions):
    """Per AI accession: the number of AI sentences in all three sections and in Business and MD&A (reads accession and section only)."""
    r = pd.read_parquet(routed_path, columns=["accession", "section"])
    r = r[r["accession"].isin(set(accessions))]
    allc = r.groupby("accession").size().rename("all")
    hard = r[r["section"].isin(HARD)].groupby("accession").size().rename("hard")
    out = pd.concat([allc, hard], axis=1).reindex(list(accessions)).fillna(0).astype(int)
    return out


def bin_counts(s):
    b = pd.cut(s, [-1, 0, 1, 4, 9, np.inf], labels=BIN_LABELS)
    return [int((b == k).sum()) for k in BIN_LABELS]


def distribution(ai, counts, years=YEARS):
    """Min, quartiles, max and the size bins of the AI sentences per 10-K, by filing year (columns 'all' and 'hard')."""
    d = ai[["accession", "year"]].merge(counts, left_on="accession", right_index=True)
    out = {}
    for col, name in (("all", "all three sections"), ("hard", "Business and MD&A")):
        rows = []
        for y in list(years) + ["all"]:
            g = d if y == "all" else d[d["year"] == y]
            s = g[col]
            q = s.quantile([0, .25, .5, .75, 1]).tolist() if len(s) else [float("nan")] * 5
            rows.append({"filing year": y, "10-Ks": len(s), "min": q[0], "25%": q[1], "median": q[2], "75%": q[3], "max": q[4],
                         **dict(zip(BIN_LABELS, bin_counts(s))), "share with none %": 100 * float((s == 0).mean()) if len(s) else float("nan")})
        out[name] = pd.DataFrame(rows)
    return out


def md(t):
    f = lambda v: "n/a" if pd.isna(v) else (f"{v:.1f}" if isinstance(v, (float, np.floating)) else ("2022 to 2026" if v == "all" else str(v)))
    cols = list(t.columns)
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in t.to_dict("records"):
        L.append("| " + " | ".join(f(r[c]) for c in cols) + " |")
    return "\n".join(L)


def build(cov, d, routed_path, years=YEARS):
    c = flags(cov)
    c = c.merge(d["tenk"][["accession", "date"]], on="accession", how="left")
    ai = c[c["has_ai"]].copy()
    res = {"subsamples": {}, "ciks": {}}
    for name, key in SUBSAMPLES:
        sub = ai if key is None else ai[ai[key]]
        res["subsamples"][name] = {"n": len(sub), "ciks": int(sub["cik"].nunique())}
        for months in WINDOWS:
            wc = window_counts(sub, d["events"], d["latest"], months).merge(sub[["accession", "year"]], on="accession")
            res["subsamples"][name][months] = sub_table(wc, months, years)
            res["ciks"][(name, months)] = cik_events(wc)
    s1 = ai[ai["s1"]]
    yrs = s1.groupby("cik")["year"].nunique()
    res["s1_multi_year"] = {"ciks": int(yrs.size), "ciks with 10-Ks in at least two filing years": int((yrs >= 2).sum())}
    res["sentences"] = distribution(ai, sentence_counts(routed_path, ai["accession"]), years)
    res["latest"] = d["latest"]
    return res


def build_section(res):
    L = [HEADING, "",
         "Counts only: no share of events by label or score and no relation between labels and events is computed here; no sentence text. M = measured from "
         "data/xbrl/coverage.parquet (join (a)), data/bulk/filings.parquet, data/bulk/entities.parquet and data/student/sentence_labels_routed.parquet. "
         "Script: src/analysis/subsample_counts.py. Population: operating-company 10-Ks filed 2022 to 2026 with AI sentences; cik = the smallest cik of the accession. "
         "S1 = a value for any R&D tag and any revenue tag; S2 = a value for any capex tag and Assets. Events (Item 4.02, NT 10-K, 10-K/A) of the same cik strictly "
         f"after the 10-K's filing date, within 12 or 24 months (window end inclusive); a 10-K counts only if its window ended on or before {res['latest'].date()}, the latest "
         "filing date in the data. \"10-Ks\" and \"ciks\" count all 10-Ks of the row, \"complete window\" those with a complete window, \"10-Ks\" under an event type "
         "those with at least one such event, \"events\" the number of events in the windows. Windows of consecutive 10-Ks of one company overlap in the 24-month "
         "case, so the event totals count an event once per 10-K window, not once.", ""]
    for name, _ in SUBSAMPLES:
        s = res["subsamples"][name]
        L += [f"### {name}: {s['n']} 10-Ks, {s['ciks']} distinct ciks", ""]
        for months in WINDOWS:
            L += [f"Events within {months} months:", "", md(s[months]), ""]
    L += ["### Distinct ciks with at least one event (among the 10-Ks with a complete window; companies repeat across years)", "",
          "| subsample | window | " + " | ".join(next(iter(res["ciks"].values())).keys()) + " |", "|" + "---|" * (2 + len(next(iter(res["ciks"].values()))))]
    for (name, months), r in res["ciks"].items():
        L.append(f"| {name} | {months} months | " + " | ".join(str(v) for v in r.values()) + " |")
    m = res["s1_multi_year"]
    L += ["", "### S1 companies with a 10-K in at least two different filing years", "",
          f"S1 has {m['ciks']} distinct ciks; {m['ciks with 10-Ks in at least two filing years']} of them have a 10-K in S1 in at least two different filing years.", ""]
    L += ["### AI sentences per 10-K (the whole AI group, all sections and Business plus MD&A only)", "",
          "Distribution (min, quartiles, max) and the number of 10-Ks by size; \"share with none\" is the share of AI 10-Ks without any AI sentence in that scope.", ""]
    for name, t in res["sentences"].items():
        L += [f"{name}:", "", md(t), ""]
    return "\n".join(L)


def append_section(md_path, section):
    """Replace an earlier copy of this section (up to the next section heading), else append at the end; the rest is unchanged."""
    old = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else ""
    key = "\n" + HEADING
    if key in old or old.startswith(HEADING):
        start = old.index(key) + 1 if key in old else 0
        nxt = old.find("\n## ", start + len(HEADING))
        tail = old[nxt + 1:] if nxt != -1 else ""
        new = old[:start].rstrip("\n") + ("\n\n" if old[:start].strip() else "") + section.rstrip("\n") + "\n" + ("\n" + tail if tail else "")
    else:
        new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + section.rstrip("\n") + "\n"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(new)


def run(coverage_path=COVERAGE, routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, md_path=MD_PATH, log=print):
    if not os.path.exists(coverage_path):
        raise StopRun(f"missing {coverage_path}; run xbrl_coverage.py first")
    cov = pd.read_parquet(coverage_path)
    check_columns(cov, log)
    d = EC.load(routed_path, filings_path, entities_path)
    res = build(cov, d, routed_path)
    section = build_section(res)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except (StopRun, EC.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
