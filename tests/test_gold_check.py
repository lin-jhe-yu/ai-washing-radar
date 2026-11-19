"""Tests for src/classify/gold_check.py on a synthetic temp CSV (never touches data/gold). Run: python tests/test_gold_check.py"""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import pandas as pd

import gold_check as G


def write(rows, d, name="sheet.csv"):
    path = os.path.join(d, name)
    pd.DataFrame(rows, columns=["gold_id", "section", "sentence", "label", "note"]).to_csv(path, index=False)
    return path


def good_rows(n=54):
    return [[i, "Business", "synthetic text", ["concrete", "vague", "risk", "not_ai"][i % 4], ""] for i in range(1, n + 1)]


def test_clean_sheet_passes_and_is_not_modified():
    with tempfile.TemporaryDirectory() as d:
        rows = good_rows()
        rows[0][4] = "unsure about this"
        rows[1][4] = "changed from vague"
        path = write(rows, d)
        before = open(path, "rb").read()
        r = G.check_sheet(path)
        assert r["ok"] and r["rows"] == 54
        assert sum(r["label_counts"].values()) == 54
        assert r["unsure_notes"] == 1 and r["changed_from_notes"] == 1
        assert r["sha256"] == hashlib.sha256(before).hexdigest()
        assert open(path, "rb").read() == before
        assert G.main(["x", path]) == 0


def test_problems_are_found_by_id():
    with tempfile.TemporaryDirectory() as d:
        rows = good_rows()
        rows[2][3] = "Vague"        # id 3: wrong case
        rows[4][3] = ""             # id 5: blank
        rows[6][3] = "risk "        # id 7: trailing space
        rows[8][3] = "maybe"        # id 9: wrong value
        rows[10][0] = 1             # row 11 duplicates id 1
        path = write(rows, d)
        r = G.check_sheet(path)
        p = r["problems"]
        assert not r["ok"]
        assert p["wrong_case"] == ["3"] and p["blank"] == ["5"] and p["leading_trailing_space"] == ["7"]
        assert p["wrong_value"] == ["9"] and p["duplicate_ids"] == ["1"]
        assert G.main(["x", path]) == 1


def test_wrong_row_count():
    with tempfile.TemporaryDirectory() as d:
        r = G.check_sheet(write(good_rows(53), d))
        assert not r["ok"] and r["problems"]["row_count"] == 53


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
