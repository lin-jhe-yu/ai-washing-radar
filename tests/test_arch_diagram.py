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
    for title, sub in AD.MAIN:
        assert title.isascii() and sub.isascii()


def test_default_output_name_is_the_registered_one():
    assert AD.OUT == "docs/figures/23_architecture.png"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
