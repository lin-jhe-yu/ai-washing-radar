"""Find which step of html_to_text loses the 'ITEM ' prefix before 'RISK FACTORS'.
Usage (from repo root): python src/analysis/inspect_heading.py
"""
import re
import sys

import lxml.html
import pandas as pd

sys.path.insert(0, "src/parse")
import parse_lib as P

ACCS = [("0001493152-20-004015", 2020), ("0001493152-21-006430", 2021)]
HEAD_RAW = re.compile(rb"(?i)item\s*1a\.?\s*(?:<[^>]{0,300}>|\s|&nbsp;|&#160;)*risk\s*factors")


def plain(raw):
    return lxml.html.fromstring(raw).text_content()


def with_block(raw):
    raw = P.BLOCK_END.sub(lambda m: m.group(0) + b"\n", raw)
    return lxml.html.fromstring(raw).text_content()


def with_ix(raw):
    raw = P.IX_HEADER.sub(b"", raw)
    raw = P.BLOCK_END.sub(lambda m: m.group(0) + b"\n", raw)
    return lxml.html.fromstring(raw).text_content()


def around(text, n=24):
    out = []
    for m in re.finditer(r"A\.\s*RISK\s*FACTORS", text, re.I):
        out.append(repr(text[max(0, m.start() - n):m.end() + 6]))
    return out[:4]


for acc, year in ACCS:
    raw = open(f"data/dev/raw/10-K/{year}/{acc}.html", "rb").read()
    print("=" * 90)
    print(acc, f"raw bytes {len(raw):,}")
    ms = list(HEAD_RAW.finditer(raw))
    print(f"raw matches of 'ITEM 1A ... RISK FACTORS' (tags allowed in between): {len(ms)}")
    for k, m in enumerate(ms[:3], 1):
        pos = m.start()
        print(f"  match {k}: raw bytes around the heading:", repr(raw[max(0, pos - 80):pos + 70]))
        snippet = b"<html><body>" + raw[max(0, pos - 300):pos + 200] + b"</body></html>"
        print(f"           snippet alone through html_to_text:", repr(P.html_to_text(snippet)[-110:]))
    for name, fn in (("plain lxml", plain), ("+ newline after block ends", with_block), ("+ drop ix:header", with_ix), ("full html_to_text", P.html_to_text)):
        print(f"  {name:28s}:", around(fn(raw)))
