"""Test for src/analysis/arch_diagram.py: it runs, writes a non-empty PNG, and neither the script nor its text has Han characters.
Run from the repo root: python tests/test_arch_diagram.py (or pytest)."""
import os
import re
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import arch_diagram as AD

HAN = re.compile("[" + chr(0x4E00) + "-" + chr(0x9FFF) + "]")


def test_writes_a_non_empty_png():
    d = tempfile.mkdtemp()
    out = AD.draw(os.path.join(d, "a.png"))
    data = open(out, "rb").read()
    assert len(data) > 5000 and data[:8] == b"\x89PNG\r\n\x1a\n"


def test_no_han_and_ascii_text():
    src = open("src/analysis/arch_diagram.py", encoding="utf-8").read()
    assert not HAN.search(src)
    for v in AD.BOXES.values():
        assert v[2].isascii() and v[3].isascii()


def test_default_output_name_is_the_registered_one():
    assert AD.OUT == "docs/figures/23_architecture.png"


def test_every_arrow_ends_at_the_middle_of_a_box_edge():
    for a, sa, b, sb, dashed in AD.ARROWS:
        for key, side in ((a, sa), (b, sb)):
            x, y, w, h = AD.rect(key)
            mid = {"left": (x, y + h / 2), "right": (x + w, y + h / 2), "top": (x + w / 2, y + h), "bottom": (x + w / 2, y)}[side]
            assert AD.edge(key, side) == mid
    pts, _ = AD.events_path()
    assert pts[-1] == AD.edge("val", "bottom") and pts[0] == AD.edge("sec", "bottom")


def test_font_sizes_and_the_two_new_boxes():
    assert AD.TITLE_FS >= 12 and AD.SUB_FS >= 10
    titles = " ".join(v[2] for v in AD.BOXES.values())
    assert "DuckDB" in titles and "Spark SQL local" in titles
    assert len(AD.BOXES) == 13
    dashed = {k for k, v in AD.BOXES.items() if v[5]}
    assert {"duck", "sparksql"} <= dashed
    assert ("pq", "right", "duck", "left", True) in AD.ARROWS and ("sparksql", "top", "mdb", "bottom", True) in AD.ARROWS
    assert any(a == "cy" and b == "duck" and d for a, _, b, _, d in AD.ARROWS)
    assert AD.EVENTS_LABEL == "events from the bulk file"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
