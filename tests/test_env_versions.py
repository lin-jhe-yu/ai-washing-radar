"""Tests for the library-version log line and the libxml2 entity decoding. Run from the repo root: python tests/test_env_versions.py (or pytest).
Background: apt python3-lxml (libxml2 2.9.x) and pip lxml (libxml2 2.14.x) decode some HTML entities differently
(docs/decisions.md, 2026-11-17). The decoding test is skipped unless libxml2 is 2.14 or newer."""
import re
import sys
import unittest

sys.path.insert(0, "src/parse")
import lxml.etree
import parse_lib as P


def test_env_versions_format():
    assert re.fullmatch(r"lxml \d+\.\d+\.\d+ libxml2 \d+\.\d+\.\d+", P.env_versions()), P.env_versions()


def test_ligature_entities_are_decoded_by_libxml2_2_14_or_newer():
    if lxml.etree.LIBXML_VERSION < (2, 14):
        raise unittest.SkipTest(f"libxml2 {lxml.etree.LIBXML_VERSION} is older than 2.14: it leaves these entities undecoded "
                                "(explained in docs/decisions.md, 2026-11-17, Cause of the 485-character difference)")
    t = P.html_to_text(b"<p>filed &filig;led and e&fflig;ective</p>")
    assert "ﬁ" in t and "ﬀ" in t and "&" not in t, t


if __name__ == "__main__":
    ran = skipped = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            try:
                v()
                ran += 1
            except unittest.SkipTest as e:
                skipped += 1
                print(f"SKIPPED {k}: {e}")
    print(f"{ran} tests passed, {skipped} skipped")
