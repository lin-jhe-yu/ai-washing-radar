"""EDA figures for the check-in deck.
Usage (from repo root): python src/analysis/eda_figures.py
Reads : data/bulk/filings.parquet, data/dev/section_stats.csv, data/dev/ai_sentences.csv, docs/labels/labels_lawrence.csv
Writes: docs/figures/*.png and docs/figures/eda_numbers.txt
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT = Path("docs/figures")
OUT.mkdir(parents=True, exist_ok=True)
NOTES = []
plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def note(s):
    NOTES.append(s)
    print(s)


def wilson(k, n, z=1.96):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (c - h, c + h)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name)
    plt.close(fig)
    print("  saved", name)


def has_item(s, it):
    return it in [x.strip() for x in str(s).split(",")]


def population():
    f = pd.read_parquet("data/bulk/filings.parquet")
    d = f.drop_duplicates("accession").copy()

    # 1. distinct filings per year
    g = d[d.form.isin(["10-K", "8-K"])].groupby(["form", "year"]).size().unstack(0)
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    for a, form in zip(ax, ["10-K", "8-K"]):
        a.bar(g.index.astype(str), g[form], color="#4C78A8" if form == "10-K" else "#F58518")
        a.set_title(f"{form}: distinct filings per filing year")
        a.set_ylabel("filings")
        for x, v in zip(g.index.astype(str), g[form]):
            a.text(x, v, f"{v:,}", ha="center", va="bottom", fontsize=7)
    ax[1].text(0.98, 0.02, "2026 is a partial year", transform=ax[1].transAxes, ha="right", fontsize=8)
    save(fig, "01_filings_per_year.png")
    note(f"[1] distinct 10-K {int(g['10-K'].sum()):,}, 8-K {int(g['8-K'].sum()):,}; "
         f"index rows minus distinct accessions = {len(f[f.form.isin(['10-K','8-K'])]) - int(g.sum().sum()):,} co-registrant duplicates")

    # 2. 8-K items
    k8 = d[d.form == "8-K"].copy()
    ex = k8["items"].fillna("").str.split(",").explode().str.strip()
    top = ex[ex != ""].value_counts().head(12)
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    ax.barh(top.index[::-1], top.values[::-1] / len(k8) * 100, color="#F58518")
    ax.set_xlabel("% of 8-K filings that list the item (one filing can list several)")
    ax.set_title(f"8-K items, 2020-2026 (n={len(k8):,} filings)")
    save(fig, "02_8k_items.png")
    n202 = int(k8["items"].apply(lambda s: has_item(s, "2.02")).sum())
    note(f"[2] 8-K with Item 2.02 (earnings release): {n202:,} ({n202 / len(k8):.1%})")

    # 3. outcome-type events
    ev = pd.DataFrame({
        "NT 10-K (late filing)": d[d.form == "NT 10-K"].groupby("year").size(),
        "8-K Item 4.02 (non-reliance)": k8[k8["items"].apply(lambda s: has_item(s, "4.02"))].groupby("year").size(),
        "10-K/A (amended)": d[d.form == "10-K/A"].groupby("year").size()}).fillna(0)
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ev.plot(kind="bar", ax=ax, width=0.8)
    ax.set_title("Possible outcome events by filing year")
    ax.set_ylabel("filings")
    ax.set_xticklabels([str(x) for x in ev.index], rotation=0)
    ax.legend(fontsize=8, frameon=False)
    save(fig, "03_outcome_events.png")
    note("[3] events by year:\n" + ev.astype(int).to_string())

    # 4. filing year minus report year (10-K)
    k = d[d.form == "10-K"].copy()
    k["gap"] = k.year - pd.to_numeric(k.report_date.str[:4], errors="coerce")
    cat = k.gap.clip(upper=2).value_counts().sort_index()
    fig, ax = plt.subplots(figsize=(5, 3.4))
    labels = ["0 (same year)", "1 (prior fiscal year)", "2+ (late)"]
    ax.bar(labels[:len(cat)], cat.values / cat.sum() * 100, color="#54A24B")
    for i, v in enumerate(cat.values):
        ax.text(i, v / cat.sum() * 100, f"{v:,}", ha="center", va="bottom", fontsize=8)
    ax.set_ylabel("% of 10-K filings")
    ax.set_title("10-K: filing year minus fiscal-period year")
    save(fig, "04_filing_vs_fiscal_year.png")
    note(f"[4] gap=0: {(k.gap == 0).mean():.1%}; gap=1: {(k.gap == 1).mean():.1%}; gap>=2: {(k.gap >= 2).mean():.1%}")

    # 5. inline XBRL share
    ix = k.groupby("year").is_inline_xbrl.apply(lambda s: pd.to_numeric(s, errors="coerce").mean() * 100)
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.plot(ix.index.astype(str), ix.values, marker="o", color="#B279A2")
    ax.set_ylim(0, 100)
    ax.set_ylabel("% inline XBRL")
    ax.set_title("10-K filings with inline XBRL")
    save(fig, "05_inline_xbrl_share.png")
    note("[5] inline XBRL share: " + ", ".join(f"{y}: {v:.0f}%" for y, v in ix.items()))

    # 6. whole-package size
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    for form, c in (("10-K", "#4C78A8"), ("8-K", "#F58518")):
        s = pd.to_numeric(d[d.form == form]["size"], errors="coerce").dropna()
        ax.hist(np.log10(s.clip(lower=1) / 1e3), bins=60, alpha=0.6, label=f"{form} (median {s.median() / 1e3:,.0f} KB)", color=c)
    ax.set_xlabel("log10 of whole filing package size (KB)")
    ax.set_ylabel("filings")
    ax.set_title("Size of the whole filing package (includes exhibits, images, XBRL)")
    ax.legend(frameon=False)
    save(fig, "06_package_size.png")


def dev_sample():
    st = pd.read_csv("data/dev/section_stats.csv")
    st["any_ai"] = (st.ai_1 + st.ai_1a + st.ai_7) > 0
    st["ai_1a7"] = (st.ai_1a + st.ai_7) > 0

    # 7. AI share by year with Wilson intervals
    rows = []
    for y, g in st.groupby("year"):
        for col in ("any_ai", "ai_1a7"):
            k, n = int(g[col].sum()), len(g)
            lo, hi = wilson(k, n)
            rows.append((y, col, k / n, lo, hi, n))
    r = pd.DataFrame(rows, columns=["year", "kind", "p", "lo", "hi", "n"])
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    for kind, lab, c in (("any_ai", "AI sentence in Items 1, 1A or 7", "#4C78A8"), ("ai_1a7", "AI sentence in Items 1A or 7 (pilot definition)", "#E45756")):
        s = r[r.kind == kind]
        ax.errorbar(s.year, s.p * 100, yerr=[(s.p - s.lo) * 100, (s.hi - s.p) * 100], marker="o", capsize=3, label=lab, color=c)
    ax.set_ylabel("% of 10-Ks (95% Wilson interval)")
    ax.set_title(f"Dev sample: share of 10-Ks with AI language (n={int(r.n.iloc[0])} per year)")
    ax.legend(frameon=False, fontsize=8)
    save(fig, "07_ai_share_by_year.png")
    note("[7] dev sample AI share (any section): " + ", ".join(f"{int(a)}: {b:.0%}" for a, b in r[r.kind == "any_ai"][["year", "p"]].values))

    # 8. extraction success
    ok = st.groupby("year").apply(lambda g: pd.Series({"Item 1": (g.len_1 >= 1000).mean(), "Item 1A": (g.len_1a >= 1000).mean(), "Item 7": (g.len_7 >= 1000).mean()}), include_groups=False) * 100
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ok.plot(kind="bar", ax=ax, width=0.8)
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of 10-Ks with section >= 1,000 chars")
    ax.set_title("Section extraction success (failures are counted as missing)")
    ax.set_xticklabels([str(x) for x in ok.index], rotation=0)
    ax.legend(frameon=False, fontsize=8, ncol=3)
    save(fig, "08_section_extraction.png")
    note(f"[8] extraction success overall: Item 1 {(st.len_1 >= 1000).mean():.0%}, 1A {(st.len_1a >= 1000).mean():.0%}, 7 {(st.len_7 >= 1000).mean():.0%}")

    # 9. outliers: AI sentences per filing
    s = pd.read_csv("data/dev/ai_sentences.csv")
    per = s.groupby(["company", "year"]).size().sort_values(ascending=False)
    top = per.head(10)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.barh([f"{c[:28]} ({y})" for (c, y) in top.index[::-1]], top.values[::-1], color="#E45756")
    ax.set_xlabel("AI sentences in one 10-K")
    ax.set_title(f"Outliers: top filing holds {per.iloc[0] / len(s):.0%} of {len(s):,} AI sentences")
    save(fig, "09_ai_sentence_outliers.png")
    note(f"[9] filings with >=1 AI sentence: {len(per)}; top filing {per.index[0][0]} {int(per.index[0][1])} = {int(per.iloc[0])} of {len(s):,} sentences; median {per.median():.0f}")

    # 10. sentence length
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    for sec, c in (("Risk Factors", "#E45756"), ("Business", "#4C78A8"), ("MD&A", "#54A24B")):
        ax.hist(s[s.section == sec].sentence.str.len().clip(upper=1500), bins=50, alpha=0.55, label=f"{sec} (n={(s.section == sec).sum()})", color=c)
    ax.set_xlabel("sentence length (characters, capped at 1,500)")
    ax.set_ylabel("sentences")
    ax.set_title("AI sentence length by section")
    ax.legend(frameon=False)
    save(fig, "10_sentence_length.png")
    end_ok = s.sentence.str.contains('[.!?:;"\u201d)]\\s*$', regex=True)
    note(f"[10] AI sentences with no terminal punctuation: {(~end_ok).mean():.1%}; median length {int(s.sentence.str.len().median())} chars")


def labels():
    L = pd.read_csv("docs/labels/labels_lawrence.csv")
    ct = pd.crosstab(L.section, L.label)
    pct = ct.div(ct.sum(axis=1), axis=0) * 100
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    order = [c for c in ("concrete", "vague", "risk", "not_ai") if c in pct.columns]
    pct[order].plot(kind="barh", stacked=True, ax=ax, color=["#54A24B", "#F2CF5B", "#E45756", "#9D9D9D"][:len(order)])
    for i, sec in enumerate(pct.index):
        ax.text(101, i, f"n={int(ct.loc[sec].sum())}", va="center", fontsize=8)
    ax.set_xlabel("% of labeled sentences")
    ax.set_title("Labeled sentences by section (hand-balanced sample, not corpus shares)")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="lower center", bbox_to_anchor=(0.5, -0.45))
    save(fig, "11_labels_by_section.png")
    note("[11] label counts:\n" + ct.to_string())


for fn in (population, dev_sample, labels):
    try:
        fn()
    except Exception as e:
        print(f"!! {fn.__name__} failed: {type(e).__name__}: {e}")
(OUT / "eda_numbers.txt").write_text("\n\n".join(NOTES))
print("done ->", OUT)
