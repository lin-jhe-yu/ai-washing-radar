"""Tests for src/analysis/compare_stats.py on synthetic data. Run from the repo root: python tests/test_compare_stats.py (or pytest)."""
import contextlib
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import pandas as pd

import compare_stats as C


def table(n=5):
    return pd.DataFrame({"accession": [f"a{i}" for i in range(n)], "total_chars": [100 * (i + 1) for i in range(n)],
                         "ai_1": [i for i in range(n)], "error": [""] * n})


def run(left, right, **kw):
    with tempfile.TemporaryDirectory() as d:
        lp, rp = os.path.join(d, "l.parquet"), os.path.join(d, "r")
        left.to_parquet(lp, index=False)
        os.makedirs(rp)
        # split the right side into part files, with Spark-style marker files that must be skipped
        half = len(right) // 2
        right.iloc[:half].to_parquet(os.path.join(rp, "part-0000.snappy.parquet"), index=False)
        right.iloc[half:].to_parquet(os.path.join(rp, "part-0001.snappy.parquet"), index=False)
        open(os.path.join(rp, "_SUCCESS"), "w").close()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = C.main([lp, rp] + [x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))])
        return code, buf.getvalue()


def test_identical_exit_0_and_folder_with_marker_files_is_read():
    code, out = run(table(), table().sample(frac=1, random_state=1))
    assert code == 0 and out.strip().endswith("IDENTICAL") and "rows: left 5, right 5; joined on accession: 5" in out


def test_difference_is_counted_listed_and_exit_1():
    r = table()
    r.loc[1, "total_chars"] += 7
    r.loc[3, "total_chars"] -= 2
    code, out = run(table(), r)
    assert code == 1 and out.strip().endswith("DIFFERENT")
    assert "total_chars: 2 files, net 5" in out and "ai_1: 0 files, net 0" in out
    assert "a1 total_chars: left=200 right=207" in out and "a3 total_chars: left=400 right=398" in out


def test_accessions_on_one_side_only_and_duplicates():
    r = pd.concat([table().iloc[1:], table().iloc[[1]], pd.DataFrame({"accession": ["z"], "total_chars": [1], "ai_1": [0], "error": [""]})],
                  ignore_index=True)
    res = C.compare(table(), r)
    assert res["only_left"] == ["a0"] and res["only_right"] == ["z"] and res["duplicates"] == (0, 1) and not res["identical"]


def test_extra_columns_on_one_side_do_not_count_and_strings_are_compared():
    l = table()
    l["key"] = "x.html"
    r = table()
    r.loc[2, "error"] = "ValueError: boom"
    res = C.compare(l, r)
    assert res["only_left_cols"] == ["key"] and res["differ"]["error"] == 1 and res["numeric"] == ["total_chars", "ai_1"]
    assert C.compare(l, table())["identical"]


def test_list_is_capped():
    l = table(80)
    r = l.copy()
    r["total_chars"] += 1
    code, out = run(l, r, max_lines=50)
    assert code == 1 and out.count(" total_chars: left=") == 50 and "30 more not shown" in out


def test_missing_accession_column_is_an_error():
    try:
        C.compare(pd.DataFrame({"x": [1]}), table())
    except ValueError as e:
        assert "accession" in str(e)
    else:
        raise AssertionError("expected ValueError")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
