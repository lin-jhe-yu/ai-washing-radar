"""Data loading for the dashboard (app/streamlit_app.py). Plain functions; no Streamlit import, so tests can import this module.

Reads only the CSV files in docs/figures/data (counts and shares; no sentence text, no company names, no cik) and the table of
docs/results/eda_findings.md (the finding text and the status tag of each figure). No network, no database, no credentials.
"""
import os
import re

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "docs", "figures", "data")
FINDINGS = os.path.join(ROOT, "docs", "results", "eda_findings.md")
GAP_MAIN_TEST = os.path.join(ROOT, "docs", "results", "gap_main_test.md")
PARTIAL_YEAR = 2026

CSV_FILES = {14: "14_ai_sentences_per_10k.csv", 15: "15_labels_by_section_year.csv", 16: "16_concrete_share_by_year.csv",
             17: "17_xbrl_coverage.csv", 18: "18_rd_over_revenue.csv", 19: "19_gap_by_year.csv", 20: "20_events_after_10k.csv",
             21: "21_main_test_odds_ratio.csv", 22: "22_qa_run1_run2.csv", 24: "24_gap_scatter.csv"}
# Columns each chart needs; a missing one stops the dashboard with a message.
REQUIRED = {14: ["filing_year", "ten_ks_with_ai", "total_sentences", "p25", "median", "p75", "p95", "max"],
            15: ["section", "filing_year", "sentences", "concrete_share_pct", "vague_share_pct", "risk_share_pct"],
            16: ["series", "filing_year", "concrete", "vague", "share_pct", "ci_low", "ci_high"],
            17: ["group", "filing_year", "ten_ks", "any_rd_pct", "any_capex_pct", "any_revenue_pct", "assets_pct"],
            18: ["ten_ks_with_ratio", "ratio_zero", "ratio_positive", "median", "max", "share_above_1_pct"],
            19: ["filing_year", "ten_ks", "gap_p25", "gap_median", "gap_p75", "spearman_rho"],
            20: ["group", "window_months", "filing_year", "eligible_10ks", "event", "events", "share_pct"],
            21: ["odds_ratio_per_0_1_gap", "ci_low", "ci_high", "ten_ks", "events"],
            22: ["run", "type", "type_code", "questions", "correct", "wrong", "other"],
            24: ["filing_year", "rank_specificity", "rank_rd_over_revenue", "gap", "n"]}
FORBIDDEN_NAMES = {"text", "sentence", "name", "cik", "company", "company_name", "title", "url", "accession"}


class DashboardDataError(Exception):
    pass


def csv_path(fig, data_dir=DATA_DIR):
    return os.path.join(data_dir, CSV_FILES[fig])


def load(fig, data_dir=DATA_DIR):
    """The CSV of one figure as a DataFrame; stops, naming the file or the columns, if it is missing or lacks a needed column."""
    p = csv_path(fig, data_dir)
    if not os.path.exists(p):
        raise DashboardDataError(f"missing CSV for figure {fig}: {p}")
    df = pd.read_csv(p)
    missing = [c for c in REQUIRED[fig] if c not in df.columns]
    if missing:
        raise DashboardDataError(f"figure {fig}: columns {missing} are missing; the file has {list(df.columns)}")
    return df


def column_names(data_dir=DATA_DIR):
    """{figure: list of column names} for every CSV (printed by the tests and by the dashboard's data check)."""
    return {fig: list(pd.read_csv(csv_path(fig, data_dir), nrows=0).columns) for fig in CSV_FILES}


def forbidden_columns(df):
    """Column names that look like sentence text, a company name or a cik."""
    bad = []
    for c in df.columns:
        low = str(c).lower()
        if low in FORBIDDEN_NAMES or low.endswith("_text") or low.endswith("_name") or low.endswith("_cik"):
            bad.append(c)
    return bad


def long_text_columns(df, limit=60):
    """Text columns holding a value longer than limit characters (a sentence would be)."""
    return [c for c in df.columns if df[c].dtype == object and df[c].astype(str).str.len().max() > limit]


def year_label(y):
    return f"{y} (partial)" if str(y) == str(PARTIAL_YEAR) else str(y)


def load_findings(path=FINDINGS):
    """{figure number: (finding text, status tag)} from the table of docs/results/eda_findings.md."""
    if not os.path.exists(path):
        raise DashboardDataError(f"missing {path}")
    out = {}
    for ln in open(path, encoding="utf-8").read().splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|(.*)\|\s*([MEA])\s*\|\s*$", ln)
        if not m:
            continue
        cells = [c.strip() for c in m.group(2).split("|")]
        out[int(m.group(1))] = (cells[0], m.group(3))
    return out


# ------------------------------------------------------------------------------------------------------------------- chart tables

def trend14(df):
    t = df.set_index(df["filing_year"].map(year_label))[["p25", "median", "p75", "p95"]]
    return t.rename(columns={"p25": "25th percentile", "p75": "75th percentile", "p95": "95th percentile"})


def labels15(df, section):
    g = df[df["section"] == section]
    t = g.set_index(g["filing_year"].map(year_label))[["concrete_share_pct", "vague_share_pct", "risk_share_pct"]]
    return t.rename(columns={"concrete_share_pct": "concrete", "vague_share_pct": "vague", "risk_share_pct": "risk"})  # display names only


def concrete16(df):
    """Share of concrete among concrete plus vague by year: all companies and the fixed panel after routing, and the teacher labels."""
    keep = df[df["series"].isin(["all companies, after routing", "fixed panel, after routing", "teacher labels, batch 1"])]
    t = keep.pivot(index="filing_year", columns="series", values="share_pct")
    t.index = [year_label(y) for y in t.index]
    return t


def teacher_ci16(df):
    g = df[df["series"] == "teacher labels, batch 1"].copy()
    g["n"] = g["concrete"] + g["vague"]
    g["filing_year"] = g["filing_year"].map(year_label)
    return g[["filing_year", "n", "share_pct", "ci_low", "ci_high"]].reset_index(drop=True)


def coverage17(df, column):
    t = df.pivot(index="filing_year", columns="group", values=column)
    t.index = [year_label(y) for y in t.index]
    return t


def stats18(df):
    return df.iloc[0].to_dict()


def gap19(df):
    t = df.set_index(df["filing_year"].map(year_label))[["gap_p25", "gap_median", "gap_p75"]]
    return t.rename(columns={"gap_p25": "25th percentile", "gap_median": "median", "gap_p75": "75th percentile"})


def rho19(df):
    return df[["filing_year", "ten_ks", "spearman_rho"]].assign(filing_year=lambda d: d["filing_year"].map(year_label)).reset_index(drop=True)


def events20(df, months):
    """Share of 10-Ks with each event, AI against no AI 10-Ks, complete windows, all years together (the 'total' rows)."""
    g = df[(df["window_months"] == months) & (df["filing_year"].astype(str) == "total")]
    return g.pivot(index="event", columns="group", values="share_pct")


def counts20(df, months):
    g = df[(df["window_months"] == months) & (df["filing_year"].astype(str) == "total")]
    return g[["group", "event", "events", "eligible_10ks", "share_pct"]].reset_index(drop=True)


def main21(df):
    r = df.iloc[0]
    return {"odds_ratio": float(r["odds_ratio_per_0_1_gap"]), "ci_low": float(r["ci_low"]), "ci_high": float(r["ci_high"]),
            "ten_ks": int(r["ten_ks"]), "events": int(r["events"])}


def qa22(df):
    """Correct answers by type and run (columns run 1, run 2) and the question count per type."""
    t = df.pivot(index="type", columns="run", values="correct")
    q = df[df["run"] == "run 2"].set_index("type")["questions"]
    t["questions"] = q
    return t


def qa_totals(df):
    g = df.groupby("run")[["correct", "questions"]].sum()
    return {run: (int(r["correct"]), int(r["questions"])) for run, r in g.iterrows()}


# ------------------------------------------------------------------------------------------------------------------- redesign: pages, long tables

PAGES = ["Overview", "Data", "Trends", "The gap", "Sentences", "Evidence", "Ask", "The test", "Gap and events"]   # registered pages; the last two are not in the dock
# Page headline (numbers must appear in the finding text of the listed figures; tests check this) and the figures each page uses.
HEADLINES = {
    "Overview": ("No association detected between the gap and a later Item 4.02 filing; the test has low power.", [21]),
    "Data": ("AI sentences per 10-K with at least one: median 2 (2022) to 9 (2026); 10-Ks with AI text 1308 (2022) to 3840 (2026).", [14, 17, 18]),
    "Trends": ("Concrete share in Business and MD&A after routing: all companies 57.0% (2022) to 48.4% (2026); the cause is not separated.", [15, 16]),
    "Gap and events": ("The gap is centred on zero by construction; event rates are similar for Item 4.02 and lower for NT 10-K and 10-K/A.", [19, 20]),
    "The gap": ("One dot per 10-K: the rank of specificity against the rank of R&D over revenue; the two ranks are barely correlated (Spearman rho 0.087).", [24]),
    "The test": ("Odds ratio per 0.1 of gap 1.0507 [0.9612, 1.1458]; the interval includes 1.", [21]),
    "Evidence": ("Correct answers of 25: run 1 18, run 2 23.", [22]),
}
EVENT_NAMES = {"8-K Item 4.02": "8-K\nItem 4.02", "NT 10-K": "Late notice\n(NT 10-K)", "10-K/A": "Amended 10-K\n(10-K/A)"}
GROUP_NAMES = {"AI sentences": "AI sentences", "no AI sentences": "No AI sentences"}


def _long(t):
    return t.reset_index(names="year").melt(id_vars="year", var_name="series", value_name="value")


def long14(df):
    return _long(trend14(df))


def long15(df, section, with_n=False):
    """Share of concrete, vague and risk sentences by year; with_n adds the number of sentences to the year label (second line)."""
    g = df[df["section"] == section]
    t = labels15(df, section)
    if with_n:
        t.index = [f"{year_label(y)}\nn={int(n):,}" for y, n in zip(g["filing_year"], g["sentences"])]
    return _long(t)


def long16(df):
    names = {"all companies, after routing": "All companies", "fixed panel, after routing": "Fixed panel",
             "teacher labels, batch 1": "Teacher batch 1"}
    g = df[df["series"].isin(names)].copy()
    g["series"] = g["series"].map(names)
    g["year"] = g["filing_year"].map(year_label)
    return g[["year", "series", "share_pct", "ci_low", "ci_high"]].rename(columns={"share_pct": "value"}).reset_index(drop=True)


def long17(df, column="any_rd_pct"):
    t = coverage17(df, column).rename(columns=GROUP_NAMES)
    return _long(t)


def long19(df):
    t = gap19(df)
    t.index = [f"{year_label(y)}\nn={int(n)}" for y, n in zip(df["filing_year"], df["ten_ks"])]
    return _long(t)


def long20(df, months=12):
    t = events20(df, months).rename(columns=GROUP_NAMES)
    t.index = [EVENT_NAMES.get(e, e) for e in t.index]
    return t.reset_index(names="event").melt(id_vars="event", var_name="series", value_name="value")


def long22(df):
    g = df.copy()
    g["type"] = [f"{t} (n={int(q)})" for t, q in zip(g["type"], g["questions"])]
    g["series"] = g["run"].map({"run 1": "Run 1", "run 2": "Run 2"})
    return g[["type", "series", "correct"]].rename(columns={"correct": "value"}).reset_index(drop=True)


def scatter24(df, years=None):
    """The points of figure 24 (one row per 10-K) for the chosen filing years (all years if None), with a text column 'year' for the colour."""
    g = df if years is None else df[df["filing_year"].isin(list(years))]
    g = g.copy()
    g["year"] = g["filing_year"].map(year_label)
    return g[["year", "filing_year", "rank_specificity", "rank_rd_over_revenue", "gap", "n"]].reset_index(drop=True)


def years24(df):
    return sorted(int(y) for y in df["filing_year"].unique())


def stats24(g):
    """Number of points, median number of AI sentences and share of points with gap above 0 for a filtered table (None values if it is empty)."""
    if len(g) == 0:
        return {"points": 0, "median_n": None, "above_pct": None}
    return {"points": int(len(g)), "median_n": float(g["n"].median()), "above_pct": 100.0 * float((g["gap"] > 0).mean())}


def forest21(df):
    m = main21(df)
    return pd.DataFrame({"label": ["Gap score"], "odds_ratio": [m["odds_ratio"]], "low": [m["ci_low"]], "high": [m["ci_high"]]})


def main_test_by_year(path=GAP_MAIN_TEST):
    """10-Ks and events by filing year: the table '| filing year | 10-Ks | events |' of docs/results/gap_main_test.md (counts only)."""
    if not os.path.exists(path):
        raise DashboardDataError(f"missing {path}")
    rows = []
    for ln in open(path, encoding="utf-8").read().splitlines():
        m = re.match(r"\|\s*(\d{4})\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*$", ln)
        if m:
            rows.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    if not rows:
        raise DashboardDataError(f"no table of 10-Ks and events by filing year in {path}")
    return pd.DataFrame(rows, columns=["filing_year", "ten_ks", "events"])


def headline_numbers(text):
    """Numbers in a headline that must appear in the finding text (4.02 is an item number, not a result)."""
    return re.findall(r"\d+(?:\.\d+)?%?", text.replace("4.02", ""))
