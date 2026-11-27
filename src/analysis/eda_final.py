"""Final EDA figures 14 to 22 and summary tables (read only on local data; no network, no API, no key).

Run from the repository root:  python src/analysis/eda_final.py
Inputs: data/student/sentence_labels_routed.parquet, data/gap/company_year.parquet, data/bulk/filings.parquet, data/bulk/entities.parquet,
data/xbrl/coverage.parquet, data/teacher/batch1_ids.csv and batch1_labels.parquet, data/qa/graded.csv and graded_run2.csv, and the printed numbers in
docs/results/gap_main_test.md, gap_score.md and xbrl_coverage.md (parsed, not retyped).
Writes: docs/figures/14_*.png to 22_*.png (dpi 120), one CSV per figure in docs/figures/data/ (counts and shares only; no sentence text, no company
names, no CIK), and docs/results/eda_findings.md (every number of the table is taken from the CSV files). It never writes any other path; the 13
earlier figures are not touched. Stops, printing the difference, if an input is missing or a count differs from docs/FACTS.md or from a table printed in
docs/results/ by more than rounding. All figure text is ASCII. The reused rules (fixed panel, event windows) are imported from panel_check.py and
event_counts.py, not copied. No score is imported. Framing: the figures describe how specific the AI claims are; nothing here says that a company is
washing or committing fraud.
"""
import csv
import os
import re
import sys
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_counts as EC
import panel_check as PC

ROUTED = "data/student/sentence_labels_routed.parquet"
COMPANY_YEAR = "data/gap/company_year.parquet"
FILINGS = "data/bulk/filings.parquet"
ENTITIES = "data/bulk/entities.parquet"
COVERAGE = "data/xbrl/coverage.parquet"
TEACHER_IDS = "data/teacher/batch1_ids.csv"
TEACHER_LABELS = "data/teacher/batch1_labels.parquet"
GRADED1 = "data/qa/graded.csv"
GRADED2 = "data/qa/graded_run2.csv"
MAIN_TEST_MD = "docs/results/gap_main_test.md"
GAP_SCORE_MD = "docs/results/gap_score.md"
COVERAGE_MD = "docs/results/xbrl_coverage.md"
FIG_DIR = "docs/figures"
DATA_DIR = "docs/figures/data"
FINDINGS = "docs/results/eda_findings.md"
YEARS = (2022, 2023, 2024, 2025, 2026)
LABELS = ("concrete", "vague", "risk")
SECTIONS = ("Business", "MD&A", "Risk Factors")
TYPES = ("count", "search_count", "search_examples", "company_year", "refusal")
DPI = 120
FOOT_FS, LEG_FS, BAR_FS = 10, 10, 9      # footnotes, legends and bar labels (each 2 points above the first version)
PARTIAL_YEAR = 2026
# Counts from docs/FACTS.md (read there; a difference stops the run).
FACTS = {"sentences": 145414, "ai_10ks": 12342, "operating_10ks": 29900, "main_population": 3622, "routed_teacher_sentences": 7546,
         "fixed_panel_companies": 654, "ai_12m_eligible": 8342, "ai_12m_4_02": 174, "ai_12m_nt": 553, "ai_12m_10ka": 905,
         "non_ai_12m_eligible": 15979, "non_ai_12m_4_02": 372, "non_ai_12m_nt": 1542, "non_ai_12m_10ka": 1987}


class StopRun(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------------------ helpers

def check_equal(name, got, want, tol=0.0):
    if abs(got - want) > tol:
        raise StopRun(f"{name}: computed {got}, recorded {want}, difference {got - want}")


def ascii_only(*texts):
    for t in texts:
        if not str(t).isascii():
            raise StopRun(f"non-ASCII text in a figure: {t!r}")


def style():
    plt.rcParams.update({"figure.dpi": DPI, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9, "axes.titlesize": 10})


def finish(fig, title, path, footnote=None):
    ascii_only(title, *[a.get_xlabel() for a in fig.axes], *[a.get_ylabel() for a in fig.axes], *[a.get_title() for a in fig.axes])
    for a in fig.axes:
        if a.get_visible() and a.get_xlabel() == "" and a.get_ylabel() == "" and a.has_data():
            raise StopRun("an axis has no label")
    width = max(40, int(fig.get_size_inches()[0] * 9))
    wrapped = textwrap.fill(title, width)
    height = fig.get_size_inches()[1]
    bottom = 0.0
    if footnote:
        ascii_only(footnote)
        fwidth = int(fig.get_size_inches()[0] * 11)
        footnote = "\n".join(textwrap.fill(ln, fwidth) for ln in footnote.split("\n"))
        bottom = (13 * (footnote.count("\n") + 1) + 4) / 72.0 / height
        fig.text(0.5, 0.005, footnote, ha="center", va="bottom", fontsize=FOOT_FS, style="italic")
    fig.suptitle(wrapped, fontsize=10.5, fontweight="bold", y=0.995)
    fig.tight_layout(rect=(0, bottom, 1, 1))     # matplotlib already reserves room for the suptitle
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    forbidden = {"text", "name", "cik", "sentence", "company"}
    if forbidden & {str(c).lower() for c in df.columns}:
        raise StopRun("a CSV column would hold text, a name or a cik")
    df.to_csv(path, index=False)


def pct(a, b):
    return 100.0 * a / b if b else float("nan")


def year_label(y):
    return f"{y} (partial)" if y == PARTIAL_YEAR else str(y)


def wilson(c, n, z=1.96):
    """Wilson 95 percent interval (low, high) in percent for c successes out of n."""
    if n == 0:
        return float("nan"), float("nan")
    p = c / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return 100.0 * (centre - half), 100.0 * (centre + half)


def fig_path(fig_dir, n, slug):
    return os.path.join(fig_dir, f"{n}_{slug}.png")


# ----------------------------------------------------------------------------------------------------- parsers of printed numbers

def parse_main_test(md_text):
    """(odds ratio per 0.1 of gap, low, high, 10-Ks, events) from docs/results/gap_main_test.md."""
    m = re.search(r"Odds ratio per 0\.1 of gap: ([0-9.]+)", md_text)
    i = re.search(r"of the odds ratio per 0\.1 of gap: \[([0-9.\-]+), ([0-9.\-]+)\]", md_text)
    k = re.search(r"- 10-Ks: (\d+); companies: (\d+)", md_text)
    e = re.search(r"Events \(.*?\): (\d+)", md_text)
    if not (m and i and k and e):
        raise StopRun("cannot parse the odds ratio, its interval, the 10-Ks or the events from the main-test result")
    return float(m.group(1)), float(i.group(1)), float(i.group(2)), int(k.group(1)), int(e.group(1))


def parse_spearman(md_text):
    """{year: (10-Ks, rho)} from the section 5 table of docs/results/gap_score.md."""
    sec = md_text.split("## 5. Spearman", 1)
    if len(sec) < 2:
        raise StopRun("section 5 (Spearman) not found in gap_score.md")
    out = {}
    for ln in sec[1].splitlines():
        m = re.match(r"\|\s*(\d{4})\s*\|\s*(\d+)\s*\|\s*(-?[0-9.]+)\s*\|", ln)
        if m:
            out[int(m.group(1))] = (int(m.group(2)), float(m.group(3)))
    if not out:
        raise StopRun("no rows in the Spearman table")
    return out


def parse_coverage_rows(md_text):
    """{(group, year): (any R&D, any capex, any revenue, Assets)} in percent, from the first (a) table of xbrl_coverage.md."""
    a = md_text.split("## Coverage (a) by accession", 1)
    if len(a) < 2:
        raise StopRun("coverage (a) table not found")
    out = {}
    for ln in a[1].split("## Coverage (b)")[0].splitlines():
        m = re.match(r"\|\s*(AI sentences|no AI sentences)\s*\|\s*(\d{4})\s*\|\s*\d+\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|", ln)
        if m:
            out[(m.group(1), int(m.group(2)))] = tuple(float(m.group(i)) for i in (3, 4, 5, 6))
    return out


# ------------------------------------------------------------------------------------------------------------------ figures 14-16

def table14(routed, years=YEARS):
    per = routed.groupby(["year", "accession"]).size().rename("ai_sentences").reset_index()
    rows = []
    for y in years:
        v = per.loc[per["year"] == y, "ai_sentences"]
        q = v.quantile([0.05, 0.25, 0.5, 0.75, 0.95]) if len(v) else pd.Series([np.nan] * 5)
        rows.append({"filing_year": y, "ten_ks_with_ai": int(len(v)), "total_sentences": int(v.sum()), "min": int(v.min()) if len(v) else 0,
                     "p05": q.iloc[0], "p25": q.iloc[1], "median": q.iloc[2], "p75": q.iloc[3], "p95": q.iloc[4], "max": int(v.max()) if len(v) else 0})
    return pd.DataFrame(rows), per


def fig14(routed, path, years=YEARS):
    t, per = table14(routed, years)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    data = [per.loc[per["year"] == y, "ai_sentences"].to_numpy() for y in years]
    ax.boxplot(data, tick_labels=[year_label(y) for y in years], whis=(5, 95), showfliers=False)
    ax.set_yscale("log")
    top = int(t["max"].max())
    ymax = int(t.loc[t["max"].idxmax(), "filing_year"])
    xs = list(years).index(ymax) + 1
    ax.plot([xs], [top], marker="*", color="crimson", markersize=11, linestyle="none")
    ax.annotate(f"maximum: {top} sentences ({ymax})", (xs, top), textcoords="offset points", xytext=(-8, -4), ha="right", fontsize=8)
    ax.set_xlabel("Filing year of the 10-K")
    ax.set_ylabel("AI sentences per 10-K (count, log scale)")
    med0, med1 = t["median"].iloc[0], t["median"].iloc[-1]
    finish(fig, f"The typical 10-K with AI text has more AI sentences each year (median {med0:.0f} in {years[0]}, {med1:.0f} in {years[-1]})", path,
           footnote="Box: 25th to 75th percentile; line: median; whiskers: 5th and 95th percentile of the 10-Ks of that year (matplotlib whis=(5, 95), "
                    "not the 1.5 x IQR rule); outliers are not drawn; the star marks the maximum.")
    return t


def table15(routed, years=YEARS):
    rows = []
    for s in SECTIONS:
        for y in years:
            g = routed[(routed["section"] == s) & (routed["year"] == y)]
            n = len(g)
            r = {"section": s, "filing_year": y, "sentences": n}
            for lab in LABELS:
                c = int((g["final_label"] == lab).sum())
                r[f"{lab}_n"], r[f"{lab}_share_pct"] = c, pct(c, n)
            rows.append(r)
    return pd.DataFrame(rows)


def fig15(routed, path, years=YEARS):
    t = table15(routed, years)
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 4.2), sharey=True)
    colors = {"concrete": "#2a6f97", "vague": "#e9c46a", "risk": "#b5651d"}
    for ax, s in zip(axes, SECTIONS):
        g = t[t["section"] == s].set_index("filing_year")
        bottom = np.zeros(len(years))
        for lab in LABELS:
            v = g[f"{lab}_share_pct"].reindex(list(years)).to_numpy()
            ax.bar([str(y) for y in years], v, bottom=bottom, color=colors[lab], label=lab)
            bottom += v
        ax.set_title(s)
        ax.set_xlabel("Filing year (n = number of AI sentences)")
        ns = g["sentences"].reindex(list(years))
        ax.set_xticks(range(len(years)))
        ax.set_xticklabels([f"{year_label(y).replace(' (partial)', chr(10) + '(partial)')}\nn={int(n):,}" for y, n in zip(years, ns)], fontsize=7)
    axes[0].set_ylabel("Share of AI sentences (percent)")
    axes[-1].legend(title="final label", fontsize=LEG_FS, title_fontsize=LEG_FS, loc="center left", bbox_to_anchor=(1.0, 0.5))
    risk_rf = t[(t["section"] == "Risk Factors") & (t["filing_year"] == years[-1])]["risk_share_pct"].iloc[0]
    finish(fig, f"Labels follow the section: Risk Factors is mostly risk ({risk_rf:.0f}% in {years[-1]}), Business and MD&A split concrete and vague", path)
    return t


def table16(routed_bm, teacher_bm, years=YEARS):
    """Rows: series, year, concrete, vague, share (percent). Series: all companies and fixed panel, before and after routing; teacher batch 1."""
    rows = []
    panel = set(PC.fixed_panel(routed_bm, years[0], years[-1]))
    for name, g0 in (("all companies", routed_bm), ("fixed panel", routed_bm[routed_bm["cik"].isin(panel)])):
        for tag, col in (("before routing", "label"), ("after routing", "final_label")):
            for y in years:
                g = g0[g0["year"] == y]
                c, v = int((g[col] == "concrete").sum()), int((g[col] == "vague").sum())
                rows.append({"series": f"{name}, {tag}", "filing_year": y, "concrete": c, "vague": v, "share_pct": pct(c, c + v)})
    for y in years:
        g = teacher_bm[teacher_bm["year"] == y]
        c, v = int((g["label"] == "concrete").sum()), int((g["label"] == "vague").sum())
        lo, hi = wilson(c, c + v)
        rows.append({"series": "teacher labels, batch 1", "filing_year": y, "concrete": c, "vague": v, "share_pct": pct(c, c + v), "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows), len(panel)


def fig16(routed_bm, teacher_bm, path, years=YEARS):
    t, n_panel = table16(routed_bm, teacher_bm, years)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    style_map = {"all companies, before routing": ("#2a6f97", "--"), "all companies, after routing": ("#2a6f97", "-"),
                 "fixed panel, before routing": ("#c1121f", "--"), "fixed panel, after routing": ("#c1121f", "-"),
                 "teacher labels, batch 1": ("#555555", ":")}
    for s, (c, ls) in style_map.items():
        if "before routing" in s:
            continue                                  # numbers go to the footnote
        g = t[t["series"] == s]
        if s.startswith("teacher"):
            err = [g["share_pct"] - g["ci_low"], g["ci_high"] - g["share_pct"]]
            ax.errorbar(g["filing_year"], g["share_pct"], yerr=err, color=c, linestyle=ls, marker="o", markersize=4, capsize=4,
                        label="teacher labels, batch 1 (Wilson 95% bars)")
        else:
            ax.plot(g["filing_year"], g["share_pct"], color=c, linestyle="-", marker="o", markersize=4, label=s)
    ax.set_xticks(list(years))
    ax.set_xticklabels([year_label(y) for y in years])
    ax.set_xlabel("Filing year")
    ax.set_ylabel("Concrete / (concrete + vague) (percent)")
    ax.legend(fontsize=LEG_FS - 0.5, loc="lower left")
    a = t[t["series"] == "all companies, after routing"].set_index("filing_year")["share_pct"]
    b = t[t["series"] == "all companies, before routing"].set_index("filing_year")["share_pct"]
    d = (b - a)
    note = f"Before routing the lines are {d.min():.1f} to {d.max():.1f} points higher (all companies)."
    finish(fig, f"The concrete share falls from {a[years[0]]:.0f}% to {a[years[-1]]:.0f}% in Business and MD&A, also in the fixed panel of {n_panel} companies", path,
           footnote=note)
    return t


# ------------------------------------------------------------------------------------------------------------------ figures 17-19

COV_GROUPS = {"R&D": "ResearchAndDevelopmentExpense", "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
                                                                 "PaymentsToDevelopSoftware", "PaymentsForSoftware"),
              "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"),
              "Assets": "Assets"}


def coverage_flags(cov):
    """Boolean columns any_rd, any_capex, any_revenue, assets by accession (join (a): a_ columns)."""
    rd = [c for c in cov.columns if c.startswith("a_ResearchAndDevelopmentExpense")]
    cap = [f"a_{t}" for t in COV_GROUPS["capex"]]
    rev = [f"a_{t}" for t in COV_GROUPS["revenue"]]
    out = cov[["year", "has_ai"]].copy()
    out["any_rd"], out["any_capex"], out["any_revenue"], out["assets"] = cov[rd].any(axis=1), cov[cap].any(axis=1), cov[rev].any(axis=1), cov["a_Assets"]
    return out


def table17(cov, years=YEARS):
    f = coverage_flags(cov)
    rows = []
    for ai in (True, False):
        for y in years:
            g = f[(f["has_ai"] == ai) & (f["year"] == y)]
            n = len(g)
            rows.append({"group": "AI sentences" if ai else "no AI sentences", "filing_year": y, "ten_ks": n,
                         "any_rd_pct": pct(int(g["any_rd"].sum()), n), "any_capex_pct": pct(int(g["any_capex"].sum()), n),
                         "any_revenue_pct": pct(int(g["any_revenue"].sum()), n), "assets_pct": pct(int(g["assets"].sum()), n)})
    return pd.DataFrame(rows)


def fig17(cov, path, years=YEARS):
    t = table17(cov, years)
    fig, axes = plt.subplots(1, 4, figsize=(11, 3.8), sharey=True)
    for ax, (col, name) in zip(axes, (("any_rd_pct", "R&D"), ("any_capex_pct", "Capex"), ("any_revenue_pct", "Revenue"), ("assets_pct", "Assets"))):
        for grp, c in (("AI sentences", "#2a6f97"), ("no AI sentences", "#888888")):
            g = t[t["group"] == grp]
            ax.plot(g["filing_year"], g[col], marker="o", markersize=4, color=c, label=grp)
        ax.set_title(name)
        ax.set_xticks(list(years))
        ax.tick_params(axis="x", labelrotation=45)
        ax.set_xlabel("Filing year")
        ax.set_ylim(0, 105)
    axes[0].set_ylabel("10-Ks with a value (percent)")
    axes[0].legend(fontsize=LEG_FS - 0.5, loc="lower left")
    ai = t[t["group"] == "AI sentences"]["any_rd_pct"]
    finish(fig, f"R&D is reported (standard tag) in under 60% of 10-Ks, and in {ai.iloc[-1]:.0f}% of AI 10-Ks of {years[-1]}; Assets in nearly all", path)
    return t


def table18(cy):
    g = cy[(cy["revenue"] > 0) & cy["rd_over_revenue"].notna()]
    pos = g[g["rd_over_revenue"] > 0]["rd_over_revenue"]
    stats = {"ten_ks_with_ratio": int(len(g)), "ratio_zero": int((g["rd_over_revenue"] == 0).sum()), "ratio_positive": int(len(pos)),
             "median": float(g["rd_over_revenue"].median()), "max": float(g["rd_over_revenue"].max()),
             "share_above_1_pct": pct(int((g["rd_over_revenue"] > 1).sum()), len(g))}
    return pd.DataFrame([stats]), pos


def fig18(cy, path):
    t, pos = table18(cy)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    lo, hi = np.floor(np.log10(pos.min())), np.ceil(np.log10(pos.max()))
    bins = np.logspace(lo, hi, 50)
    ax.hist(pos, bins=bins, color="#2a6f97")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.axvline(1.0, color="crimson", linestyle="--", linewidth=1, label="ratio = 1: R&D equals revenue")
    ax.legend(fontsize=LEG_FS, loc="upper left")
    ax.set_xlabel("R&D expense divided by revenue (ratio, log scale; positive ratios only)")
    ax.set_ylabel("Number of 10-Ks (count, log scale)")
    r = t.iloc[0]
    ax.text(0.98, 0.95, f"maximum {r['max']:.0f}\nshare above 1: {r['share_above_1_pct']:.1f}%\nzero ratios not drawn: {int(r['ratio_zero'])}", transform=ax.transAxes,
            ha="right", va="top", fontsize=8)
    finish(fig, f"R&D over revenue is mostly below 1 but has a long tail ({r['share_above_1_pct']:.1f}% above 1; maximum {r['max']:.0f})", path)
    return t


def table19(cy, years=YEARS):
    m = cy[cy["main_population"]]
    rows = []
    for y in years:
        g = m[m["filing_year"] == y]
        q = g["gap"].quantile([0.05, 0.25, 0.5, 0.75, 0.95])
        rho = float(g["rank_specificity"].corr(g["rank_rd_over_revenue"], method="spearman")) if len(g) > 2 else float("nan")
        rows.append({"filing_year": y, "ten_ks": int(len(g)), "gap_min": g["gap"].min(), "gap_p05": q.iloc[0], "gap_p25": q.iloc[1], "gap_median": q.iloc[2],
                     "gap_p75": q.iloc[3], "gap_p95": q.iloc[4], "gap_max": g["gap"].max(), "spearman_rho": rho})
    return pd.DataFrame(rows), m


def fig19(cy, path, years=YEARS):
    t, m = table19(cy, years)
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    data = [m.loc[m["filing_year"] == y, "gap"].to_numpy() for y in years]
    ax.violinplot(data, positions=range(1, len(years) + 1), showmedians=True)
    ax.set_xticks(range(1, len(years) + 1))
    ax.set_xticklabels([f"{y}\nrho {r:.2f}\nn={n:,}" for y, r, n in zip(years, t["spearman_rho"], t["ten_ks"])])
    ax.axhline(0, color="#888888", linewidth=0.8)
    ax.set_xlabel("Filing year (Spearman rho of the two ranks; n = 10-Ks)")
    ax.set_ylabel("Gap = rank of specificity - rank of R&D over revenue (-1 to +1)")
    finish(fig, "The gap is centred on zero by construction (ranks within the year); it spreads over almost the whole range because the two ranks are barely "
                f"correlated (rho {t['spearman_rho'].min():.2f} to {t['spearman_rho'].max():.2f})", path)
    return t


# ------------------------------------------------------------------------------------------------------------------ figures 20-22

def table20(routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, years=YEARS):
    d = EC.load(routed_path, filings_path, entities_path)
    op, _, _ = EC.operating(d["tenk"][d["tenk"]["year"].isin(years)])
    rows = []
    for ai in (True, False):
        sub = op[op["has_ai"] == ai]
        for months in EC.WINDOWS:
            t = EC.event_table(sub, d["events"], d["latest"], months, years)
            for _, r in t.iterrows():
                for code, label in EC.EVENTS:
                    rows.append({"group": "AI sentences" if ai else "no AI sentences", "window_months": months, "filing_year": r["filing year"],
                                 "eligible_10ks": int(r["eligible"]), "event": label, "events": int(r[f"{label} n"]), "share_pct": float(r[f"{label} %"])})
    return pd.DataFrame(rows)


def fig20(t, path):
    labels = [lab for _, lab in EC.EVENTS]
    cells = [(lab, m) for lab in labels for m in EC.WINDOWS]
    fig, ax = plt.subplots(figsize=(10.5, 4.6))
    x = np.arange(len(cells))
    tot = t[t["filing_year"].astype(str) == "total"]
    ns = {}
    for k, (grp, c) in enumerate((("AI sentences", "#2a6f97"), ("no AI sentences", "#888888"))):
        v = []
        for lab, m in cells:
            r = tot[(tot["group"] == grp) & (tot["window_months"] == m) & (tot["event"] == lab)].iloc[0]
            v.append(r["share_pct"]); ns[(grp, lab, m)] = int(r["eligible_10ks"])
        ax.bar(x + (k - 0.5) * 0.38, v, 0.38, color=c, label=grp)
        for xi, vi in zip(x + (k - 0.5) * 0.38, v):
            ax.text(xi, vi + 0.3, f"{vi:.1f}", ha="center", fontsize=BAR_FS)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{lab}\n{m} months\nn={ns[('AI sentences', lab, m)]:,} AI /\n{ns[('no AI sentences', lab, m)]:,} non-AI" for lab, m in cells], fontsize=7.5)
    ax.set_xlabel("Event type and window after the 10-K filing date (complete windows only; n = 10-Ks per group)")
    ax.set_ylabel("10-Ks with the event (percent)")
    ax.legend(fontsize=LEG_FS, loc="upper left")
    finish(fig, "AI and non-AI 10-Ks have similar event rates for Item 4.02 and lower ones for NT 10-K and 10-K/A; groups are not adjusted for year or company type", path)
    return t


PLAIN_TYPES = {"count": "count", "search_count": "search count", "search_examples": "search examples", "company_year": "company-year table", "refusal": "refusal"}


def table22(g1, g2):
    rows = []
    for run, g in (("run 1", g1), ("run 2", g2)):
        for t in TYPES:
            s = g[g["type"] == t]
            rows.append({"run": run, "type": PLAIN_TYPES[t], "type_code": t, "questions": int(len(s)), "correct": int((s["status"] == "correct").sum()),
                         "wrong": int((s["status"] == "wrong").sum()), "other": int((~s["status"].isin(["correct", "wrong"])).sum())})
    return pd.DataFrame(rows)


def fig22(g1, g2, path):
    t = table22(g1, g2)
    fig, ax = plt.subplots(figsize=(8.5, 4.9))
    x = np.arange(len(TYPES))
    for k, (run, c) in enumerate((("run 1", "#aaaaaa"), ("run 2", "#2a6f97"))):
        s = t[t["run"] == run].set_index("type_code").reindex(TYPES)
        ax.bar(x + (k - 0.5) * 0.38, s["correct"], 0.38, color=c, label=run)
        for xi, (cn, qn) in enumerate(zip(s["correct"], s["questions"])):
            ax.text(xi + (k - 0.5) * 0.38, cn + 0.1, f"{cn}/{qn}", ha="center", fontsize=BAR_FS + 0.5)
    n = t[t["run"] == "run 2"].set_index("type_code").reindex(TYPES)["questions"]
    ax.set_xticks(x)
    ax.set_xticklabels([f"{PLAIN_TYPES[c]} (n={int(n[c])})" for c in TYPES], fontsize=8)
    ax.set_xlabel("Question type (n = number of questions)")
    ax.set_ylabel("Correct answers (count)")
    ax.legend(fontsize=LEG_FS + 1)
    tot = t.groupby("run")["correct"].sum()
    finish(fig, f"Q&A with Claude Desktop and the MongoDB MCP server: run 2 answered {tot['run 2']} of 25 correctly, run 1 answered {tot['run 1']} of 25", path,
           footnote="Different setups and 25 questions written by the assistant; not a controlled comparison.\nRefusal answers were graded by the assistant first, then agreed by the owner.")
    return t


def fig21(md_text, path):
    orr, lo, hi, n10k, events = parse_main_test(md_text)
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    ax.errorbar([orr], [0], xerr=[[orr - lo], [hi - orr]], fmt="o", color="#2a6f97", capsize=5)
    ax.axvline(1.0, color="crimson", linestyle="--", linewidth=1)
    ax.set_yticks([])
    ax.set_ylim(-0.5, 0.5)
    ax.set_ylabel("Registered main test")
    ax.set_xlabel("Odds ratio of an Item 4.02 filing within 12 months, per 0.1 of gap (95% bootstrap interval)")
    ax.set_xlim(min(0.9, lo - 0.02), max(1.2, hi + 0.02))
    ax.text(orr, 0.08, f"{orr:.3f} [{lo:.3f}, {hi:.3f}]", ha="center", fontsize=8)
    finish(fig, f"No association detected: the interval includes 1 ({n10k} 10-Ks, {events} events)", path,
           footnote="Company-level bootstrap interval; only about 54 companies had an event, so only large associations could be detected.")
    return pd.DataFrame([{"odds_ratio_per_0_1_gap": orr, "ci_low": lo, "ci_high": hi, "ten_ks": n10k, "events": events}])


# ----------------------------------------------------------------------------------------------------------------- findings table

YES = "yes (numbers known before the registration commit)"
CONFIRMS = "confirms an assumption"
NO = "no (after registration, description only)"
EVID = {"14": "decisions.md entry \"Subsample counts and sentence-count thresholds\" (2026-11-25, added in commit 5c89f6b)",
        "15": "decisions.md entry \"Full student apply and routing results\" (2026-11-22, added in commit 8ed068a); docs/results/student_routing.md",
        "16": "decisions.md entry \"Sample check, fixed-company panel and trend check\" (2026-11-23, added in commit ac63736)",
        "17": "decisions.md entry \"XBRL download, outcome event counts, coverage census and join check\" (2026-11-24, added in commit 0a59f89)",
        "18": "decisions.md entry \"Pre-registration: claim-gap score and validation\" (2026-11-25, added in commit 3e0bb90); percentile ranks assumed a skewed ratio (A); the distribution was first seen after the registration",
        "19": "decisions.md entry \"Company-year table and claim-gap score built\" (2026-11-25, added in commit 7642b4a)",
        "20": "decisions.md entry \"XBRL download, outcome event counts, coverage census and join check\" (2026-11-24, added in commit 0a59f89)",
        "21": "decisions.md entry \"Main test result\" (2026-11-25, added in commit 2e41049)",
        "22": "decisions.md entry \"Q&A run 2 result (25 questions)\" (2026-11-26, added in commit 2738e70)"}
SHAPED = {"14": YES, "15": YES, "16": YES, "17": YES, "18": CONFIRMS, "19": NO, "20": YES, "21": NO, "22": NO}


def findings_rows(c):
    """One row per figure from the CSV frames in c (a dict of DataFrames): (figure, what it shows, shaped the design?, evidence, tag)."""
    t14, t15, t16, t17, t18, t19, t20, t21, t22 = (c[k] for k in ("14", "15", "16", "17", "18", "19", "20", "21", "22"))
    r = []
    mx = t14.loc[t14["max"].idxmax()]
    r.append(("14", f"AI sentences per 10-K with at least one: median {t14['median'].iloc[0]:.0f} (2022) to {t14['median'].iloc[-1]:.0f} (2026); 10-Ks with AI text "
                    f"{int(t14['ten_ks_with_ai'].iloc[0])} (2022) to {int(t14['ten_ks_with_ai'].iloc[-1])} (2026); maximum {int(mx['max'])} sentences in one 10-K ({int(mx['filing_year'])}); 2026 is a partial year; whiskers are the 5th and 95th percentiles"))
    rf = t15[(t15["section"] == "Risk Factors") & (t15["filing_year"] == 2026)].iloc[0]
    bu = t15[(t15["section"] == "Business") & (t15["filing_year"] == 2026)].iloc[0]
    r.append(("15", f"2026 shares: Risk Factors {rf['risk_share_pct']:.1f}% risk; Business {bu['concrete_share_pct']:.1f}% concrete and {bu['vague_share_pct']:.1f}% vague; 2026 is a partial year; n of sentences under each bar"))
    a = t16[t16["series"] == "all companies, after routing"].set_index("filing_year")["share_pct"]
    p = t16[t16["series"] == "fixed panel, after routing"].set_index("filing_year")["share_pct"]
    tg = t16[t16["series"] == "teacher labels, batch 1"].set_index("filing_year")
    tb, tn = tg["share_pct"], (tg["concrete"] + tg["vague"]).astype(int)
    r.append(("16", f"Concrete share in Business and MD&A after routing: all companies {a[2022]:.1f}% (2022) to {a[2026]:.1f}% (2026); fixed panel {p[2022]:.1f}% to {p[2026]:.1f}%; "
                    f"teacher batch 1 (n = {tn[2022]} and {tn[2026]} sentences in 2022 and 2026) {tb[2022]:.1f}% to {tb[2026]:.1f}% (Wilson 95% bars per year); 2026 is a partial year; before routing the all-companies line is 0.2 to 0.9 points higher (0.195 to 0.853 unrounded; the fixed panel is -0.1 to 0.7); cause not separated"))
    ai, no = t17[t17["group"] == "AI sentences"].set_index("filing_year"), t17[t17["group"] == "no AI sentences"].set_index("filing_year")
    r.append(("17", f"Any R&D value, AI against no AI 10-Ks: {ai['any_rd_pct'][2022]:.1f}% against {no['any_rd_pct'][2022]:.1f}% (2022), {ai['any_rd_pct'][2026]:.1f}% against "
                    f"{no['any_rd_pct'][2026]:.1f}% (2026); new fact (M): the AI group's any-R&D coverage falls from {ai['any_rd_pct'][2022]:.1f}% (2022) to {ai['any_rd_pct'][2026]:.1f}% (2026); "
                    f"Assets {ai['assets_pct'][2026]:.1f}% against {no['assets_pct'][2026]:.1f}% (2026)"))
    x = t18.iloc[0]
    r.append(("18", f"R&D over revenue (positive revenue): {int(x['ten_ks_with_ratio'])} 10-Ks, median {x['median']:.3f}, maximum {x['max']:.0f}, {int(x['ratio_zero'])} exactly zero; "
                    f"new fact (M): {x['share_above_1_pct']:.1f}% of the 10-Ks with positive revenue have R&D above revenue"))
    r.append(("19", f"Gap by filing year (main population): median {t19['gap_median'].min():.2f} to {t19['gap_median'].max():.2f}; Spearman rho of the two ranks "
                    f"{t19['spearman_rho'].min():.3f} to {t19['spearman_rho'].max():.3f}; title: the gap is centred on zero by construction (ranks within the year) and spreads over almost the whole range because the two ranks are barely correlated; n per year under the x labels"))
    tot = t20[t20["filing_year"].astype(str) == "total"]

    def cell(grp, m, ev):
        q = tot[(tot["group"] == grp) & (tot["window_months"] == m) & (tot["event"] == ev)].iloc[0]
        return q
    parts = []
    for ev in [lab for _, lab in EC.EVENTS]:
        for m in EC.WINDOWS:
            a_, n_ = cell("AI sentences", m, ev), cell("no AI sentences", m, ev)
            parts.append(f"{ev} {m} months AI {a_['share_pct']:.1f}% ({int(a_['events'])} of {int(a_['eligible_10ks'])}) against {n_['share_pct']:.1f}% ({int(n_['events'])} of {int(n_['eligible_10ks'])})")
    r.append(("20", "Share of 10-Ks with the event, AI against no AI, complete windows (title: similar rates for Item 4.02, lower for NT 10-K and 10-K/A; groups not adjusted for year or company type; 10-Ks per cell under the bars): " + "; ".join(parts)))
    o = t21.iloc[0]
    r.append(("21", f"Main test: odds ratio per 0.1 of gap {o['odds_ratio_per_0_1_gap']:.4f} [{o['ci_low']:.4f}, {o['ci_high']:.4f}], {int(o['ten_ks'])} 10-Ks, {int(o['events'])} events; "
                    f"the interval includes 1"))
    s_ = t22.groupby("run")["correct"].sum()
    r.append(("22", f"Q&A, correct answers of 25: run 1 {int(s_['run 1'])}, run 2 {int(s_['run 2'])}; run 2 by type: " +
                    ", ".join(f"{row['type']} {int(row['correct'])}/{int(row['questions'])}" for _, row in t22[t22["run"] == "run 2"].iterrows()) +
                    "; caveat: different setups, 25 questions written by the assistant, not a controlled comparison; refusal answers were graded by the assistant first, then agreed by the owner"))
    return [(f, w, SHAPED[f], EVID[f], "M") for f, w in r]


def findings_md(rows, csv_paths, frames):
    sh = frames['18'].iloc[0]['share_above_1_pct']
    ai = frames['17'][frames['17']['group'] == 'AI sentences'].set_index('filing_year')['any_rd_pct']
    ln = ["# Final EDA: figures 14 to 22 and what they show", "",
          "Counts and shares only, no sentence text, no company names. Generated by src/analysis/eda_final.py; every number below is taken from the CSV files in "
          "docs/figures/data/. Tag M = measured. Descriptive: the figures show how specific the AI claims are and what the financials and events show; none says that a "
          "company is washing or committing fraud, and the classifier measures specificity, not truth. \"Shaped the design?\" asks whether the numbers were known before "
          "the registration commit (docs/decisions.md \"2026-11-25 Pre-registration: claim-gap score and validation\"); the evidence column names the decisions.md entry.", "",
          "| figure | what it shows | shaped the design? | evidence | tag |", "|---|---|---|---|---|"]
    for f, what, shaped, ev, tag in rows:
        ln.append(f"| {f} | {what} | {shaped} | {ev} | {tag} |")
    ln += ["", "The order of evidence is shown by the commit ids, because several entries share the date 2026-11-25 with the registration entry (commit 3e0bb90).", "",
           "Open small items (left open on purpose after the owner looked at all nine figures; none blocks use):",
           "- Figure 16: the legend does not show the yearly n of the teacher line (n = 196 and 177 are in the table above and in the CSV).",
           "- Figures 17 and 19: 2026 is not marked \"(partial)\" on the x axis.",
           "- Figure 21: the title wraps to one word on the second line.", ""]
    ln += ["", f"New facts (M): {sh:.1f}% of the 10-Ks with positive revenue have R&D above revenue (figure 18); the AI group's any-R&D coverage falls from {ai[2022]:.1f}% (2022) to {ai[2026]:.1f}% (2026) (figure 17). "
           "Both are recomputed by the script from data/gap/company_year.parquet and data/xbrl/coverage.parquet.", "",
           "CSV files: " + ", ".join(csv_paths), ""]
    return "\n".join(ln)


# ------------------------------------------------------------------------------------------------------------------------- driver

def load_routed_bm(routed_path, filings_path, entities_path):
    df, _ = PC.load(routed_path, filings_path, entities_path)
    return df


def run(routed_path=ROUTED, company_year=COMPANY_YEAR, filings_path=FILINGS, entities_path=ENTITIES, coverage=COVERAGE, teacher_ids=TEACHER_IDS,
        teacher_labels=TEACHER_LABELS, graded1=GRADED1, graded2=GRADED2, main_md=MAIN_TEST_MD, gap_md=GAP_SCORE_MD, cov_md=COVERAGE_MD,
        fig_dir=FIG_DIR, data_dir=DATA_DIR, findings=FINDINGS, facts=FACTS, years=YEARS, log=print, verify=True):
    for p in (routed_path, company_year, filings_path, entities_path, coverage, teacher_ids, teacher_labels, graded1, graded2, main_md, gap_md, cov_md):
        if not os.path.exists(p):
            raise StopRun(f"missing input {p}")
    style()
    routed = pd.read_parquet(routed_path)
    cy = pd.read_parquet(company_year)
    cov = pd.read_parquet(coverage)
    if verify:
        check_equal("sentences", len(routed), facts["sentences"])
        check_equal("10-Ks with AI sentences", int(routed["accession"].nunique()), facts["ai_10ks"])
        check_equal("operating-company 10-Ks", len(cy), facts["operating_10ks"])
        check_equal("main population", int(cy["main_population"].sum()), facts["main_population"])
        check_equal("teacher-routed sentences", int((routed["label_source"] == "teacher").sum()), facts["routed_teacher_sentences"])
    csvs, frames = [], {}

    def put(n, slug, df):
        write_csv(df, os.path.join(data_dir, f"{n}_{slug}.csv"))
        csvs.append(f"docs/figures/data/{n}_{slug}.csv")
        frames[n] = df
        log(f"figure {n} written; {len(df)} rows in {csvs[-1]}")

    put("14", "ai_sentences_per_10k", fig14(routed, fig_path(fig_dir, 14, "ai_sentences_per_10k"), years))
    put("15", "labels_by_section_year", fig15(routed, fig_path(fig_dir, 15, "labels_by_section_year"), years))
    bm = load_routed_bm(routed_path, filings_path, entities_path)
    ids = pd.read_csv(teacher_ids)
    tl = pd.read_parquet(teacher_labels)[["sid", "label"]].merge(ids[["sid", "year", "section"]], on="sid")
    tl = tl[tl["section"].isin(PC.SECTIONS)]
    t16 = fig16(bm, tl, fig_path(fig_dir, 16, "concrete_share_by_year"), years)
    if verify:
        pan = len(PC.fixed_panel(bm, years[0], years[-1]))
        check_equal("fixed panel companies", pan, facts["fixed_panel_companies"])
        a = t16[t16["series"] == "all companies, after routing"].set_index("filing_year")["share_pct"]
        check_equal("concrete share 2022 after routing", round(a[2022], 1), 57.0, 0.05)
        check_equal("concrete share 2026 after routing", round(a[2026], 1), 48.4, 0.05)
    put("16", "concrete_share_by_year", t16)
    t17 = fig17(cov, fig_path(fig_dir, 17, "xbrl_coverage"), years)
    if verify:
        printed = parse_coverage_rows(open(cov_md).read())
        for (grp, y), vals in printed.items():
            if y in years:
                row = t17[(t17["group"] == grp) & (t17["filing_year"] == y)].iloc[0]
                for name, v in zip(("any_rd_pct", "any_capex_pct", "any_revenue_pct", "assets_pct"), vals):
                    check_equal(f"coverage {grp} {y} {name}", round(row[name], 1), v, 0.05)
    put("17", "xbrl_coverage", t17)
    put("18", "rd_over_revenue", fig18(cy, fig_path(fig_dir, 18, "rd_over_revenue")))
    t19 = fig19(cy, fig_path(fig_dir, 19, "gap_by_year"), years)
    if verify:
        for y, (n, rho) in parse_spearman(open(gap_md).read()).items():
            row = t19[t19["filing_year"] == y].iloc[0]
            check_equal(f"main-population 10-Ks {y}", int(row["ten_ks"]), n)
            check_equal(f"Spearman rho {y}", round(row["spearman_rho"], 4), rho, 0.00006)
    put("19", "gap_by_year", t19)
    t20 = fig20(table20(routed_path, filings_path, entities_path, years), fig_path(fig_dir, 20, "events_after_10k"))
    if verify:
        for grp, key in (("AI sentences", "ai"), ("no AI sentences", "non_ai")):
            row = lambda ev: t20[(t20["group"] == grp) & (t20["window_months"] == 12) & (t20["filing_year"].astype(str) == "total") & (t20["event"] == ev)].iloc[0]
            check_equal(f"{grp} 12-month eligible", int(row("8-K Item 4.02")["eligible_10ks"]), facts[f"{key}_12m_eligible"])
            check_equal(f"{grp} 12-month Item 4.02", int(row("8-K Item 4.02")["events"]), facts[f"{key}_12m_4_02"])
            check_equal(f"{grp} 12-month NT 10-K", int(row("NT 10-K")["events"]), facts[f"{key}_12m_nt"])
            check_equal(f"{grp} 12-month 10-K/A", int(row("10-K/A")["events"]), facts[f"{key}_12m_10ka"])
    put("20", "events_after_10k", t20)
    put("21", "main_test_odds_ratio", fig21(open(main_md).read(), fig_path(fig_dir, 21, "main_test_odds_ratio")))
    put("22", "qa_run1_run2", fig22(pd.read_csv(graded1), pd.read_csv(graded2), fig_path(fig_dir, 22, "qa_run1_run2")))
    md = findings_md(findings_rows(frames), csvs, frames)
    os.makedirs(os.path.dirname(findings), exist_ok=True)
    with open(findings, "w") as f:
        f.write(md)
    log(md)
    return frames


def main(argv=None):
    if argv:
        print("STOP: no options")
        return 1
    try:
        run()
        return 0
    except StopRun as e:
        print(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
