"""Teacher-label trend check and company-weighted panel (read only; counts and shares only, no sentence text).

Run from the repository root:
  python src/analysis/trend_check.py
Part 1: the batch 1 teacher labels (data/teacher/batch1_labels.parquet) joined to the batch 1 ids (year, section); Business and MD&A only;
concrete share among (concrete + vague) by filing year with Wilson 95% intervals, n per year and section, next to the student labels of the
same sentences (data/student/sentence_labels.parquet; IN-SAMPLE: the student was trained on exactly these sentences), and the change from
the first to the last year for both with a Newcombe (hybrid Wilson) 95% interval for the difference of two proportions.
Part 2: the fixed panel of panel_check.py (companies with a Business or MD&A sentence in 2022 and in 2026, SIC 6189 excluded) in
data/student/sentence_labels_routed.parquet: company-weighted concrete share (the mean over companies of each company's share in the year;
a company with no concrete or vague sentence in a year has no share that year and is left out of that year's mean), before and after
routing, with the pooled share for comparison, and a company-level bootstrap interval of the change (2,000 resamples, seed 0).
Appends the section "## Teacher-label trend and company-weighted panel" to docs/results/student_routing.md after the other sections (an
earlier copy of this section is replaced). Stops if batch 1 has fewer than 100 Business plus MD&A sentences in any year (read as the two
sections together, the population of the metric) or if panel_check.py would stop.
"""
import argparse
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel_check as PC
from sample_check_summary import wilson

IDS = "data/teacher/batch1_ids.csv"
TEACHER = "data/teacher/batch1_labels.parquet"
STUDENT = "data/student/sentence_labels.parquet"
MD_PATH = PC.MD_PATH
HEADING = "## Teacher-label trend and company-weighted panel"
SECTIONS = PC.SECTIONS
YEARS = PC.YEARS
MIN_YEAR_N = 100
N_BOOT = 2000
SEED = 0


class StopRun(Exception):
    pass


def load_batch1(ids_path=IDS, teacher_path=TEACHER, student_path=STUDENT, min_year_n=MIN_YEAR_N, years=YEARS):
    """Batch 1 sentences of Business and MD&A with the teacher and the student label. Invalid teacher labels are dropped and counted."""
    ids = pd.read_csv(ids_path, dtype=str, keep_default_na=False)
    ids["year"] = ids["year"].astype(int)
    t = pd.read_parquet(teacher_path, columns=["sid", "label"]).rename(columns={"label": "teacher"})
    s = pd.read_parquet(student_path, columns=["sid", "label"]).rename(columns={"label": "student"})
    m = ids.merge(t, on="sid", how="left").merge(s, on="sid", how="left")
    if m["teacher"].isna().any() or m["student"].isna().any():
        raise StopRun(f"{int(m['teacher'].isna().sum())} sentences lack a teacher label and {int(m['student'].isna().sum())} lack a student label")
    m = m[m["section"].isin(SECTIONS)]
    n_invalid = int((m["teacher"] == "invalid").sum())
    m = m[m["teacher"] != "invalid"]
    counts = m.groupby("year").size().reindex(years, fill_value=0)
    if (counts < min_year_n).any():
        raise StopRun("fewer than %d Business plus MD&A sentences in a year: %s" % (min_year_n, ", ".join(f"{y}: {n}" for y, n in counts.items())))
    return m.reset_index(drop=True), n_invalid


def share_row(g, col):
    c, v = int((g[col] == "concrete").sum()), int((g[col] == "vague").sum())
    n = c + v
    lo, hi = wilson(c, n)
    return {"concrete": c, "vague": v, "n_cv": n, "share": 100 * c / n if n else float("nan"), "low": 100 * lo, "high": 100 * hi}


def newcombe(c1, n1, c0, n0, z=1.96):
    """Newcombe (hybrid Wilson, method 10) interval in points for p1 - p0, two independent proportions."""
    p1, p0 = c1 / n1, c0 / n0
    l1, u1 = wilson(c1, n1, z)
    l0, u0 = wilson(c0, n0, z)
    d = p1 - p0
    return 100 * d, 100 * (d - math.sqrt((p1 - l1) ** 2 + (u0 - p0) ** 2)), 100 * (d + math.sqrt((u1 - p1) ** 2 + (p0 - l0) ** 2))


def part1(m, years=YEARS):
    """Per year (and per section): n, concrete share with Wilson interval, for the teacher and the student labels; change first to last year."""
    rows = []
    for y in years:
        for sec in list(SECTIONS) + ["Business + MD&A"]:
            g = m[(m["year"] == y) & (m["section"].isin(SECTIONS if sec == "Business + MD&A" else [sec]))]
            r = {"year": y, "section": sec, "sentences": len(g)}
            for tag, col in (("teacher", "teacher"), ("student", "student")):
                r.update({f"{tag} {k}": v for k, v in share_row(g, col).items()})
            rows.append(r)
    t = pd.DataFrame(rows)
    change = {}
    both = t[t["section"] == "Business + MD&A"].set_index("year")
    for tag in ("teacher", "student"):
        a, b = both.loc[years[0]], both.loc[years[-1]]
        change[tag] = newcombe(int(b[f"{tag} concrete"]), int(b[f"{tag} n_cv"]), int(a[f"{tag} concrete"]), int(a[f"{tag} n_cv"]))
    agree = float((m["teacher"] == m["student"]).mean())
    return {"table": t, "change": change, "agreement": agree, "n": len(m)}


def company_shares(c4):
    """(companies, years, 2) per-company concrete share (before, after) from the counts; nan where concrete plus vague is zero."""
    with np.errstate(divide="ignore", invalid="ignore"):
        before = c4[:, :, 0] / (c4[:, :, 0] + c4[:, :, 1])
        after = c4[:, :, 2] / (c4[:, :, 2] + c4[:, :, 3])
    return np.stack([before, after], axis=2)


def weighted_means(sh, w=None):
    """Mean over companies of the per-company share, per year and variant; w = how often each company is drawn (default 1). Returns (means, n)."""
    mask = ~np.isnan(sh)
    w = np.ones(sh.shape[0]) if w is None else np.asarray(w, dtype=float)
    num = np.einsum("c,cyv->yv", w, np.where(mask, sh, 0.0))
    den = np.einsum("c,cyv->yv", w, mask.astype(float))
    with np.errstate(divide="ignore", invalid="ignore"):
        return 100 * num / den, mask.sum(axis=0)


def bootstrap_change(sh, n_boot=N_BOOT, seed=SEED):
    """Company-level bootstrap of the change (last year minus first year) of the company-weighted share: resample the companies with
    replacement; returns {'before': (point, low, high), 'after': ...} in points."""
    n = sh.shape[0]
    rng = np.random.default_rng(seed)
    w = rng.multinomial(n, np.full(n, 1.0 / n), size=n_boot)  # how often each company is drawn, per resample
    mask = ~np.isnan(sh)
    num = (w @ np.where(mask, sh, 0.0).reshape(n, -1)).reshape(n_boot, sh.shape[1], sh.shape[2])
    den = (w @ mask.reshape(n, -1).astype(float)).reshape(n_boot, sh.shape[1], sh.shape[2])
    with np.errstate(divide="ignore", invalid="ignore"):
        d = 100 * (num[:, -1, :] / den[:, -1, :] - num[:, 0, :] / den[:, 0, :])
    means, _ = weighted_means(sh)
    return {tag: (float(means[-1, j] - means[0, j]), float(np.nanpercentile(d[:, j], 2.5)), float(np.nanpercentile(d[:, j], 97.5)))
            for j, tag in enumerate(("before", "after"))}


def part2(df, min_panel=PC.MIN_PANEL, n_boot=N_BOOT, years=YEARS):
    panel = PC.fixed_panel(df, years[0], years[-1])
    if len(panel) < min_panel:
        raise StopRun(f"the fixed panel has {len(panel)} companies, under {min_panel}")
    dp = df[df["cik"].isin(set(panel))]
    c4 = PC.counts_array(dp, panel, years)
    sh = company_shares(c4)
    means, n_def = weighted_means(sh)
    pooled = PC.yearly(dp, years).set_index("year")
    boot = bootstrap_change(sh, n_boot)
    return {"panel": panel, "means": means, "n_defined": n_def, "pooled": pooled, "boot": boot,
            "sentences_per_company_median": {y: float(dp[dp["year"] == y].groupby("cik").size().median()) for y in years}}


def fmt_p1(t):
    f = lambda v: "n/a" if pd.isna(v) else f"{v:.1f}"
    cols = ["year", "section", "sentences", "teacher concrete", "teacher vague", "teacher share", "teacher interval", "student concrete", "student vague", "student share", "student interval"]
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in t.to_dict("records"):
        L.append(f"| {r['year']} | {r['section']} | {r['sentences']} | {r['teacher concrete']} | {r['teacher vague']} | {f(r['teacher share'])} | "
                 f"{f(r['teacher low'])} to {f(r['teacher high'])} | {r['student concrete']} | {r['student vague']} | {f(r['student share'])} | "
                 f"{f(r['student low'])} to {f(r['student high'])} |")
    return "\n".join(L)


def build_section(p1, n_invalid, p2, years=YEARS):
    p = lambda x: "n/a" if pd.isna(x) else f"{x:+.1f}"
    f1 = lambda x: "n/a" if pd.isna(x) else f"{x:.1f}"
    L = [HEADING, "",
         "Counts and shares only, no sentence text. M = measured. Shares in percent. Business and MD&A only. Descriptive: nothing here decides a cause.", "",
         "### Part 1. Batch 1 teacher labels by filing year, against the student labels of the same sentences", "",
         f"Batch 1 has {p1['n']} Business and MD&A sentences ({n_invalid} invalid teacher labels dropped), sampled with equal numbers per year (Business 120 and MD&A 80 per year, "
         "at most 3 per filing and 15 per company) from distinct texts. Share = concrete / (concrete + vague); the interval is the Wilson 95% interval. "
         "The student labels are IN-SAMPLE here: the student was trained on exactly these teacher labels, so its agreement with the teacher "
         f"({100 * p1['agreement']:.1f}% of these sentences) is inflated and says nothing about its accuracy.", "", fmt_p1(p1["table"]), "",
         f"Change {years[0]} to {years[-1]} in the share (Business + MD&A, points, Newcombe 95% interval for the difference of two proportions): "
         f"teacher {p(p1['change']['teacher'][0])} [{p(p1['change']['teacher'][1])} to {p(p1['change']['teacher'][2])}]; "
         f"student (in-sample) {p(p1['change']['student'][0])} [{p(p1['change']['student'][1])} to {p(p1['change']['student'][2])}].", "",
         "### Part 2. Company-weighted concrete share in the fixed panel, student labels before and after routing", "",
         f"Fixed panel: {len(p2['panel'])} companies with a Business or MD&A sentence in {years[0]} and in {years[-1]} (SIC 6189 excluded; the panel of panel_check.py). "
         "Company-weighted share = mean over companies of each company's share in the year (each company counts once); a company with no concrete or "
         "vague sentence in a year is left out of that year's mean (companies counted below). The pooled share (every sentence counts once, "
         "as in the panel section above) is shown for comparison.", "",
         "| year | companies with a share (before) | company-weighted before | company-weighted after | pooled before | pooled after | median sentences per company |",
         "|---|---|---|---|---|---|---|"]
    for k, y in enumerate(years):
        L.append(f"| {y} | {int(p2['n_defined'][k, 0])} | {f1(p2['means'][k, 0])} | {f1(p2['means'][k, 1])} | {f1(p2['pooled'].loc[y, 'before share'])} | "
                 f"{f1(p2['pooled'].loc[y, 'after share'])} | {f1(p2['sentences_per_company_median'][y])} |")
    b = p2["boot"]
    L += ["", f"Change {years[0]} to {years[-1]} of the company-weighted share (points), company-level bootstrap (2,000 resamples of the {len(p2['panel'])} panel "
          f"companies, seed 0), 95% percentile interval: before routing {p(b['before'][0])} [{p(b['before'][1])} to {p(b['before'][2])}]; "
          f"after routing {p(b['after'][0])} [{p(b['after'][1])} to {p(b['after'][2])}].", "",
          "Reading (descriptive, not a finding): the company-weighted share asks how the typical company changed, the pooled share how the typical sentence "
          "changed; a company-weighted change that is close to the pooled change means the few companies with many sentences do not drive the pooled result. "
          "Batch 1 is the same sentences the student learned from, so Part 1 compares two labelings of one sample, not independent evidence.", ""]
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


def run(ids_path=IDS, teacher_path=TEACHER, student_path=STUDENT, routed_path=PC.IN_PATH, filings_path=PC.FILINGS,
        entities_path=PC.ENTITIES, md_path=MD_PATH, min_year_n=MIN_YEAR_N, min_panel=PC.MIN_PANEL, n_boot=N_BOOT, log=print):
    m, n_invalid = load_batch1(ids_path, teacher_path, student_path, min_year_n)
    try:
        df, _ = PC.load(routed_path, filings_path, entities_path)
    except PC.StopRun as e:
        raise StopRun(str(e)) from None
    p1, p2 = part1(m), part2(df, min_panel, n_boot)
    section = build_section(p1, n_invalid, p2)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return p1, p2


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
