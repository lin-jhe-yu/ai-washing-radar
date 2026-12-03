"""Figure 24: one dot per 10-K of the main population, rank of R&D over revenue against rank of specificity (read only on local data).

Run from the repository root:  python src/analysis/gap_scatter.py [--force]
Input: data/gap/company_year.parquet (git-ignored). Writes docs/figures/data/24_gap_scatter.csv (columns filing_year, rank_specificity,
rank_rd_over_revenue, gap, n only: no accession, no cik, no company name, no text) and docs/figures/24_gap_scatter.png. Refuses to overwrite an
existing output unless --force is given. Stops, writing nothing, if the main population is not the 3,622 10-Ks of docs/FACTS.md, if gap differs
from rank_specificity minus rank_rd_over_revenue by 1e-9 or more, or if a rank lies outside 0 to 1. The plotting helpers are imported from
eda_final.py, not copied. Description only (computed after the registration); no outcome is read; nothing here says that a company is washing.
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eda_final as EF

COMPANY_YEAR = EF.COMPANY_YEAR
CSV_PATH = os.path.join(EF.DATA_DIR, "24_gap_scatter.csv")
PNG_PATH = os.path.join(EF.FIG_DIR, "24_gap_scatter.png")
COLUMNS = ["filing_year", "rank_specificity", "rank_rd_over_revenue", "gap", "n"]
BLUES = {2022: "#C6DBEF", 2023: "#9ECAE1", 2024: "#6BAED6", 2025: "#3182BD", 2026: "#08519C"}   # light to dark by year


def load_points(path=COMPANY_YEAR, expected=EF.FACTS["main_population"]):
    """The main-population rows with the five output columns, after the checks above."""
    if not os.path.exists(path):
        raise EF.StopRun(f"missing input {path}")
    t = pd.read_parquet(path)
    m = t[t["main_population"]]
    if len(m) != expected:
        raise EF.StopRun(f"the main population has {len(m)} 10-Ks, docs/FACTS.md says {expected}")
    need = m[COLUMNS]
    if need.isna().any().any():
        raise EF.StopRun("a missing value in the main population")
    diff = float((need["gap"] - (need["rank_specificity"] - need["rank_rd_over_revenue"])).abs().max())
    if not diff < 1e-9:
        raise EF.StopRun(f"gap differs from rank_specificity minus rank_rd_over_revenue by up to {diff}")
    for col in ("rank_specificity", "rank_rd_over_revenue"):
        if need[col].min() < 0 or need[col].max() > 1:
            raise EF.StopRun(f"{col} lies outside 0 to 1")
    return need.sort_values(["filing_year", "rank_rd_over_revenue", "rank_specificity"]).reset_index(drop=True)


def summary(pts):
    return {"points": len(pts), "above_pct": 100.0 * float((pts["gap"] > 0).mean()), "median_n": float(pts["n"].median()),
            "rho": float(pts["rank_specificity"].corr(pts["rank_rd_over_revenue"], method="spearman"))}


def draw(pts, path):
    s = summary(pts)
    EF.style()
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    for y, color in BLUES.items():
        g = pts[pts["filing_year"] == y]
        ax.scatter(g["rank_rd_over_revenue"], g["rank_specificity"], s=9, alpha=0.35, color=color, linewidths=0, label=EF.year_label(y))
    ax.plot([0, 1], [0, 1], linestyle="--", color="#52606D", linewidth=1.2, label="equal ranks (gap = 0)")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Rank of R&D over revenue within the filing year (0 = lowest, 1 = highest)")
    ax.set_ylabel("Rank of specificity of AI claims within the filing year (0 to 1)")
    leg = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=6, fontsize=EF.LEG_FS, frameon=False, markerscale=3, handletextpad=0.3, columnspacing=1.2)
    for h in leg.legend_handles[:-1]:
        h.set_alpha(1)
    EF.finish(fig, f"Each dot is one 10-K ({s['points']:,}): the two ranks are barely correlated (Spearman rho {s['rho']:.2f}); "
                   f"{s['above_pct']:.1f}% of the dots lie above the diagonal", path)


def run(csv_path=CSV_PATH, png_path=PNG_PATH, force=False, company_year=COMPANY_YEAR, log=print):
    for p in (csv_path, png_path):
        if os.path.exists(p) and not force:
            raise EF.StopRun(f"{p} exists; pass --force to overwrite it")
    pts = load_points(company_year)
    EF.write_csv(pts, csv_path)
    draw(pts, png_path)
    s = summary(pts)
    log(f"wrote {csv_path} ({len(pts)} rows) and {png_path}")
    log(f"points {s['points']}, share above the diagonal {s['above_pct']:.1f}%, median n {s['median_n']:.1f}, Spearman rho {s['rho']:.3f} (M)")
    return pts


if __name__ == "__main__":
    try:
        run(force="--force" in sys.argv[1:])
    except EF.StopRun as e:
        print(f"STOP: {e}")
        sys.exit(1)
