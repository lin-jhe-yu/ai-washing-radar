"""Draw the architecture diagram docs/figures/23_architecture.png (matplotlib only; boxes and arrows; all text is ASCII).

Run from the repository root:  python src/analysis/arch_diagram.py [output.png]
Left to right: sources -> download -> Cloud Storage -> Spark on GKE parse -> Parquet -> labeling and student classifier ->
company-year table with XBRL -> MongoDB Atlas -> Claude with MCP. Two branches: the validation branch (outcome events and the
registered main test) and the EDA and slides branch (figures, the ask-it-twice check, the Q&A evaluation). No data is read.
The same diagram is written as a Mermaid block in docs/ARCHITECTURE.md and README.md; change the three together.
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = "docs/figures/23_architecture.png"
MAIN = [("SEC EDGAR", "index, bulk file,\ndocuments, XBRL"),
        ("Download VM", "5 requests per s,\nmanifest"),
        ("Cloud Storage", "raw 10-K files,\n8-K Parquet shards"),
        ("Spark on GKE", "parse, sections,\nAI sentences"),
        ("Parquet", "sentences and\nper-file stats"),
        ("Labeling and\nstudent classifier", "teacher labels,\nembedding student"),
        ("Company-year table", "XBRL R&D over revenue,\nclaim-gap score"),
        ("MongoDB Atlas", "sentences, company-\nyear, Atlas Search"),
        ("Claude with\nMongoDB MCP", "Q&A, read-only user")]
COLORS = ["#e8e8e8", "#e8e8e8", "#d6e4f0", "#cfe8d5", "#d6e4f0", "#f6e3b4", "#f6e3b4", "#d6e4f0", "#f0d4d4"]


def box(ax, x, y, w, h, title, sub, color, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", facecolor=color, edgecolor="#333333",
                                linewidth=1.2, linestyle="--" if dashed else "-"))
    ax.text(x + w / 2, y + h * 0.68, title, ha="center", va="center", fontsize=9, fontweight="bold")
    ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=7)


def arrow(ax, p, q, text=None, style="-|>", rad=0.0):
    ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle=style, color="#333333", lw=1.2, connectionstyle=f"arc3,rad={rad}",
                                                     shrinkA=0, shrinkB=0))
    if text:
        ax.text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 0.12, text, ha="center", va="bottom", fontsize=7, style="italic")


def draw(out=OUT):
    fig, ax = plt.subplots(figsize=(17.8, 6.2))
    ax.set_xlim(0, 17.8)
    ax.set_ylim(0, 6.2)
    ax.axis("off")
    w, h, gap, y = 1.65, 1.25, 0.32, 3.6
    xs = [0.2 + i * (w + gap) for i in range(len(MAIN))]
    for (title, sub), x, c in zip(MAIN, xs, COLORS):
        box(ax, x, y, w, h, title, sub, c)
    for i in range(len(MAIN) - 1):
        arrow(ax, (xs[i] + w + 0.02, y + h / 2), (xs[i + 1] - 0.02, y + h / 2))
    # validation branch: events from the SEC bulk file and the company-year table feed the registered main test
    vx, vy = xs[6] - 0.1, 1.45
    box(ax, vx, vy, 2.1, 1.25, "Validation", "outcome events (Item 4.02,\nNT 10-K, 10-K/A), main test", "#e3d4f0")
    arrow(ax, (xs[6] + w / 2, y - 0.02), (vx + 0.75, vy + 1.27))
    arrow(ax, (xs[0] + w / 2, y - 0.02), (vx - 0.02, vy + 0.62), "events from the bulk file", rad=0.25)
    # EDA and slides branch
    ex = xs[8] - 0.85
    box(ax, ex, vy, 2.4, 1.25, "EDA, slides, checks", "figures 14 to 22, Q&A evaluation,\nask it twice (Spark SQL local\nagainst MongoDB)", "#e8e8e8", dashed=True)
    arrow(ax, (vx + 2.12, vy + 0.62), (ex - 0.02, vy + 0.62))
    arrow(ax, (xs[7] + w / 2, y - 0.02), (xs[7] + w / 2 + 0.2, vy + 1.27), rad=0.0)
    ax.text(0.2, 0.55, "Solid boxes: pipeline stages. Dashed box: analysis and reporting. Not used: Airflow, Pub/Sub, Neo4j.", fontsize=8, style="italic")
    ax.set_title("AI-Washing Radar: pipeline from SEC filings to the Q&A access layer", fontsize=11, fontweight="bold")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return out


if __name__ == "__main__":
    print(draw(sys.argv[1] if len(sys.argv) > 1 else OUT))
