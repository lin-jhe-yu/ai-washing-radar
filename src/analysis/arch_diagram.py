"""Draw the architecture diagram docs/figures/23_architecture.png (matplotlib only; boxes and arrows; all text is ASCII).

Run from the repository root:  python src/analysis/arch_diagram.py [output.png]
Layout: the pipeline runs left to right in the top row (SEC to Parquet), turns down under Parquet and runs right to left in the
second row (labeling, company-year table, MongoDB Atlas, Claude with MCP). A third row holds the checks (Spark SQL local, validation,
EDA and slides); DuckDB sits at the end of the top row. Dashed boxes and arrows are checks and reads, not pipeline stages.
Every arrow ends at the middle of a box edge. No data is read.
The same nodes are written as a Mermaid block in README.md and docs/ARCHITECTURE.md; change the three together.
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = "docs/figures/23_architecture.png"
TITLE_FS, SUB_FS, NOTE_FS = 12, 10, 10
W, H, GAP = 2.55, 1.7, 0.3
ROW_Y = {1: 6.9, 2: 4.2, 3: 1.5}


def col_x(c):
    return 0.2 + c * (W + GAP)


# key: (column, row, title, subtitle, fill colour, dashed)
BOXES = {
    "sec": (0, 1, "SEC EDGAR", "index, bulk file,\ndocuments, XBRL", "#e8e8e8", False),
    "dl": (1, 1, "Download VM", "5 requests per second", "#e8e8e8", False),
    "gcs": (2, 1, "Cloud Storage", "raw 10-K files,\n8-K Parquet shards", "#d6e4f0", False),
    "spark": (3, 1, "Spark on GKE", "parse, sections,\nAI sentences", "#cfe8d5", False),
    "pq": (4, 1, "Parquet", "sentences and\nper-file stats", "#d6e4f0", False),
    "duck": (5, 1, "DuckDB", "Gate 2 query, SQL\nre-implementation of\nthe gap score", "#ffffff", True),
    "label": (4, 2, "Labeling and\nstudent classifier", "Gemini teacher labels,\nstudent, routing", "#f6e3b4", False),
    "cy": (3, 2, "Company-year\ntable", "XBRL (companyfacts.zip)\nR&D over revenue,\nclaim-gap score", "#f6e3b4", False),
    "mdb": (2, 2, "MongoDB Atlas", "sentences, company-\nyear, Atlas Search", "#d6e4f0", False),
    "claude": (1, 2, "Claude with\nMongoDB MCP", "Q&A, read-only user", "#f0d4d4", False),
    "sparksql": (2, 3, "Spark SQL local", "reads the Parquet; same\ncount as MongoDB", "#ffffff", True),
    "val": (3, 3, "Validation", "outcome events,\nregistered main test", "#e3d4f0", False),
    "eda": (4, 3, "EDA, slides,\nchecks", "figures 14 to 22,\nQ&A evaluation", "#ffffff", True),
}


def rect(key):
    c, r, *_ = BOXES[key]
    return col_x(c), ROW_Y[r], W, H


def edge(key, side):
    """Middle of one edge of a box: side is left, right, top or bottom."""
    x, y, w, h = rect(key)
    return {"left": (x, y + h / 2), "right": (x + w, y + h / 2), "top": (x + w / 2, y + h), "bottom": (x + w / 2, y)}[side]


# (from box, side, to box, side, dashed)
ARROWS = [("sec", "right", "dl", "left", False), ("dl", "right", "gcs", "left", False), ("gcs", "right", "spark", "left", False),
          ("spark", "right", "pq", "left", False), ("pq", "bottom", "label", "top", False), ("label", "left", "cy", "right", False),
          ("cy", "left", "mdb", "right", False), ("mdb", "left", "claude", "right", False), ("cy", "bottom", "val", "top", False),
          ("val", "right", "eda", "left", False), ("pq", "right", "duck", "left", True), ("cy", "top", "duck", "bottom", True),
          ("sparksql", "top", "mdb", "bottom", True)]
EVENTS_LABEL = "events from the bulk file"


def events_path():
    """Polyline from the bottom of SEC down, right under the third row and up into the bottom of the validation box."""
    sx, sy = edge("sec", "bottom")
    vx, vy = edge("val", "bottom")
    low = ROW_Y[3] - 0.55
    return [(sx, sy), (sx, low), (vx, low), (vx, vy)], ((sx + vx) / 2, low)


def box(ax, key):
    c, r, title, sub, color, dashed = BOXES[key]
    x, y, w, h = rect(key)
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.1", facecolor=color, edgecolor="#333333", linewidth=1.3,
                                linestyle="--" if dashed else "-"))
    ax.text(x + w / 2, y + h - 0.12, title, ha="center", va="top", fontsize=TITLE_FS, fontweight="bold")
    ax.text(x + w / 2, y + 0.12, sub, ha="center", va="bottom", fontsize=SUB_FS)


def arrow(ax, p, q, dashed=False):
    ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle="-|>", color="#333333", lw=1.4, linestyle="--" if dashed else "-",
                                                     shrinkA=0, shrinkB=0, mutation_scale=16))


def draw(out=OUT):
    fig, ax = plt.subplots(figsize=(17.4, 9.4))
    ax.set_xlim(0, 17.4)
    ax.set_ylim(0, 9.6)
    ax.axis("off")
    for key in BOXES:
        box(ax, key)
    for a, sa, b, sb, dashed in ARROWS:
        arrow(ax, edge(a, sa), edge(b, sb), dashed)
    pts, mid = events_path()
    for p, q in zip(pts[:-2], pts[1:-1]):
        ax.plot([p[0], q[0]], [p[1], q[1]], color="#333333", lw=1.4)
    arrow(ax, pts[-2], pts[-1])
    ax.plot([pts[-3][0], pts[-2][0]], [pts[-3][1], pts[-2][1]], color="#333333", lw=1.4)
    ax.text(mid[0], mid[1], EVENTS_LABEL, ha="center", va="center", fontsize=NOTE_FS, style="italic",
            bbox=dict(facecolor="white", edgecolor="none", pad=2))
    ax.text(0.2, 0.2, "Solid boxes: pipeline stages. Dashed boxes and arrows: checks and reads. Not used: Airflow, Pub/Sub, Neo4j.",
            fontsize=NOTE_FS, style="italic")
    ax.set_title("AI-Washing Radar: pipeline from SEC filings to the Q&A access layer", fontsize=14, fontweight="bold")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return out


if __name__ == "__main__":
    print(draw(sys.argv[1] if len(sys.argv) > 1 else OUT))
