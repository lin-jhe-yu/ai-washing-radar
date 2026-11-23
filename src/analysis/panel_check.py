"""Fixed-company panel check of the concrete share (read only; counts and shares only, no sentence text).

Run from the repository root:
  python src/analysis/panel_check.py
Question: does the fall of the share of concrete among concrete plus vague in Business and MD&A (57.2% in 2022 to 49.1% in 2026 before
routing) survive when only the same companies are compared? Input: data/student/sentence_labels_routed.parquet (accession, year, section,
label, final_label; the text is never read), cik per accession from data/bulk/filings.parquet and SIC from data/bulk/entities.parquet.
Population: Business and MD&A sentences, without SIC 6189 (asset-backed issuers; a company without an entity row is kept and counted).
Panel: companies (cik) with at least one such sentence in filing year 2022 and in filing year 2026. Metric: share of concrete among
(concrete + vague), pooled over sentences, by year, with the student label (before routing) and with final_label (after routing), for
(a) all companies and (b) the fixed panel. Change 2022 to 2026 in points, and a company-level bootstrap interval for it in (b)
(2,000 resamples of the panel companies, seed 0). Appends the section "## Fixed-company panel check" to docs/results/student_routing.md
(an earlier copy of that section is replaced; nothing else in the file changes).
Stops, reporting the numbers, if the cik join covers under 95% of the accessions or the panel has under 100 companies.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

IN_PATH = "data/student/sentence_labels_routed.parquet"
FILINGS = "data/bulk/filings.parquet"
ENTITIES = "data/bulk/entities.parquet"
MD_PATH = "docs/results/student_routing.md"
HEADING = "## Fixed-company panel check"
SECTIONS = ("Business", "MD&A")
YEARS = (2022, 2023, 2024, 2025, 2026)
EXCLUDED_SIC = "6189"
MIN_JOIN = 0.95
MIN_PANEL = 100
N_BOOT = 2000
SEED = 0
COLS = ("accession", "year", "section", "label", "final_label")


class StopRun(Exception):
    pass


def load(routed_path=IN_PATH, filings_path=FILINGS, entities_path=ENTITIES, min_join=MIN_JOIN):
    """Population frame (Business and MD&A, without SIC 6189) with cik, and the numbers about the join. Stops if the join is too thin."""
    r = pd.read_parquet(routed_path, columns=list(COLS))
    info = {"sentences_all": len(r), "accessions": int(r["accession"].nunique())}
    f = pd.read_parquet(filings_path, columns=["accession", "cik"]).drop_duplicates("accession")
    r = r.merge(f, on="accession", how="left")
    covered = r.drop_duplicates("accession")["cik"].notna().mean()
    info["join_share"] = float(covered)
    if covered < min_join:
        raise StopRun(f"the cik join covers {100 * covered:.1f}% of the accessions, under {100 * min_join:.0f}%")
    r = r[r["cik"].notna()].copy()
    r["cik"] = r["cik"].astype("int64")
    ent = pd.read_parquet(entities_path, columns=["cik", "sic"]).drop_duplicates("cik")
    r = r.merge(ent, on="cik", how="left", indicator=True)
    no_row = r["_merge"] == "left_only"
    info["no_entity_row_sentences"] = int(no_row.sum())
    info["no_entity_row_companies"] = int(r.loc[no_row, "cik"].nunique())
    info["no_sic_sentences"] = int((~no_row & r["sic"].isna()).sum())  # an entity row without a SIC value
    r = r.drop(columns="_merge")
    r = r[r["section"].isin(SECTIONS)]
    info["sentences_bm"] = len(r)
    abs_ = r["sic"].astype(str).str.strip() == EXCLUDED_SIC
    info["sic6189_sentences"] = int(abs_.sum())
    info["sic6189_companies"] = int(r.loc[abs_, "cik"].nunique())
    return r[~abs_].reset_index(drop=True), info


def fixed_panel(df, first=YEARS[0], last=YEARS[-1]):
    a, b = set(df.loc[df["year"] == first, "cik"]), set(df.loc[df["year"] == last, "cik"])
    return sorted(a & b)


def yearly(df, years=YEARS):
    """Per year: companies, sentences, median sentences per company, and the pooled concrete share before and after (percent)."""
    rows = []
    for y in years:
        g = df[df["year"] == y]
        per = g.groupby("cik").size()
        r = {"year": y, "companies": int(per.size), "sentences": len(g), "median per company": float(per.median()) if len(per) else float("nan")}
        for tag, col in (("before", "label"), ("after", "final_label")):
            c, v = int((g[col] == "concrete").sum()), int((g[col] == "vague").sum())
            r[f"{tag} concrete"], r[f"{tag} vague"] = c, v
            r[f"{tag} share"] = 100 * c / (c + v) if c + v else float("nan")
        rows.append(r)
    return pd.DataFrame(rows)


def counts_array(df, ciks, years=YEARS):
    """(companies, years, 4) counts: before concrete, before vague, after concrete, after vague."""
    idx = {c: i for i, c in enumerate(ciks)}
    out = np.zeros((len(ciks), len(years), 4))
    ym = {y: k for k, y in enumerate(years)}
    g = df[df["cik"].isin(idx)]
    for j, (col, lab) in enumerate((("label", "concrete"), ("label", "vague"), ("final_label", "concrete"), ("final_label", "vague"))):
        h = g[g[col] == lab].groupby(["cik", "year"]).size()
        for (c, y), n in h.items():
            out[idx[c], ym[y], j] = n
    return out


def change_points(c4, years=YEARS):
    """Change (last year minus first year) in points of the pooled share, before and after, from a (years, 4) sum."""
    k0, k1 = 0, len(years) - 1
    sh = lambda c, v: 100 * c / (c + v)
    return (sh(c4[k1, 0], c4[k1, 1]) - sh(c4[k0, 0], c4[k0, 1]), sh(c4[k1, 2], c4[k1, 3]) - sh(c4[k0, 2], c4[k0, 3]))


def bootstrap_change(c4, n_boot=N_BOOT, seed=SEED, years=YEARS):
    """Company-level bootstrap of the change: resample the companies with replacement. Returns {before: (point, low, high), after: ...}."""
    n = c4.shape[0]
    rng = np.random.default_rng(seed)
    w = rng.multinomial(n, np.full(n, 1.0 / n), size=n_boot)  # how often each company is drawn, per resample
    sums = (w @ c4.reshape(n, -1)).reshape(n_boot, len(years), 4)
    k0, k1 = 0, len(years) - 1
    with np.errstate(divide="ignore", invalid="ignore"):
        sh = lambda a, b: 100 * a / (a + b)
        d_before = sh(sums[:, k1, 0], sums[:, k1, 1]) - sh(sums[:, k0, 0], sums[:, k0, 1])
        d_after = sh(sums[:, k1, 2], sums[:, k1, 3]) - sh(sums[:, k0, 2], sums[:, k0, 3])
    pt = change_points(c4.sum(axis=0), years)
    pr = lambda d: (float(np.nanpercentile(d, 2.5)), float(np.nanpercentile(d, 97.5)))
    return {"before": (pt[0], *pr(d_before)), "after": (pt[1], *pr(d_after))}


def analyse(df, min_panel=MIN_PANEL, n_boot=N_BOOT, years=YEARS):
    panel = fixed_panel(df, years[0], years[-1])
    if len(panel) < min_panel:
        raise StopRun(f"the fixed panel has {len(panel)} companies, under {min_panel}")
    dp = df[df["cik"].isin(set(panel))]
    ya, yb = yearly(df, years), yearly(dp, years)
    chg = {k: change_points(t[["before concrete", "before vague", "after concrete", "after vague"]].to_numpy(dtype=float), years)
           for k, t in (("all", ya), ("panel", yb))}
    boot = bootstrap_change(counts_array(dp, panel, years), n_boot, SEED, years)
    return {"panel": panel, "all": ya, "fixed": yb, "change": chg, "boot": boot,
            "all_companies": int(df["cik"].nunique()), "panel_sentence_share": len(dp) / len(df)}


def fmt_table(t):
    """Markdown table: counts as integers, the median and the shares with one decimal."""
    cols = ["year", "companies", "sentences", "median per company", "before concrete", "before vague", "before share", "after concrete", "after vague", "after share"]
    dec = {"median per company", "before share", "after share"}
    f = lambda c, v: "n/a" if pd.isna(v) else (f"{v:.1f}" if c in dec else str(int(v)))
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in t.to_dict("records"):
        L.append("| " + " | ".join(f(c, r[c]) for c in cols) + " |")
    return "\n".join(L)


def build_section(res, info):
    ya, yb, ch, bt = res["all"], res["fixed"], res["change"], res["boot"]
    p = lambda x: f"{x:+.1f}"
    L = [HEADING, "",
         "Counts and shares only, no sentence text. M = measured from data/student/sentence_labels_routed.parquet; cik from data/bulk/filings.parquet, "
         "SIC from data/bulk/entities.parquet. Question: does the fall of the share of concrete among concrete plus vague survive when only the same "
         "companies are compared? Population: Business and MD&A sentences without SIC 6189 (asset-backed issuers). Before = student label, after = "
         "final_label (routing). Shares are pooled over sentences, in percent. The filing year is the year of the 10-K filing; 2026 is a partial year.", "",
         f"- cik join: {100 * info['join_share']:.1f}% of the {info['accessions']} accessions; sentences without an entity row (kept): {info['no_entity_row_sentences']} "
         f"({info['no_entity_row_companies']} companies); sentences with an entity row but no SIC value (kept): {info['no_sic_sentences']}.",
         f"- Business and MD&A sentences: {info['sentences_bm']}; removed as SIC 6189: {info['sic6189_sentences']} sentences ({info['sic6189_companies']} companies).",
         f"- Companies in the population: {res['all_companies']}. Fixed panel (at least one such sentence in 2022 and in 2026): {len(res['panel'])} companies; "
         f"they hold {100 * res['panel_sentence_share']:.1f}% of the population's sentences.", "",
         "### (a) All companies", "", fmt_table(ya), "", "### (b) Fixed panel", "", fmt_table(yb), "",
         "### Change in the concrete share, 2022 to 2026 (points)", "",
         "| case | before routing | after routing |", "|---|---|---|",
         f"| (a) all companies | {p(ch['all'][0])} | {p(ch['all'][1])} |",
         f"| (b) fixed panel | {p(ch['panel'][0])} | {p(ch['panel'][1])} |", "",
         f"Company-level bootstrap of the change in (b) (2,000 resamples of the {len(res['panel'])} panel companies, seed 0), 95% percentile interval: "
         f"before routing {p(bt['before'][0])} [{p(bt['before'][1])} to {p(bt['before'][2])}]; after routing {p(bt['after'][0])} [{p(bt['after'][1])} to {p(bt['after'][2])}].", "",
         "Reading (descriptive, not a finding): a change that stays close to the all-company change means the fall is not an artefact of which "
         "companies appear in a year; it does not say whether the cause is a change in the companies' wording, the student's behaviour or the parser "
         "output of a year. Pooling over sentences gives companies with many sentences more weight.", ""]
    return "\n".join(L)


def append_section(md_path, section):
    """Replace an earlier copy of this section (up to the next section heading), else append; the rest of the file is unchanged."""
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


def run(routed_path=IN_PATH, filings_path=FILINGS, entities_path=ENTITIES, md_path=MD_PATH, min_panel=MIN_PANEL, n_boot=N_BOOT, log=print):
    df, info = load(routed_path, filings_path, entities_path)
    res = analyse(df, min_panel, n_boot)
    section = build_section(res, info)
    append_section(md_path, section)
    log(section)
    log(f"appended to: {md_path}")
    return res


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
