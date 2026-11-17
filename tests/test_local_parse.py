"""Tests for src/parse/local_parse.py on synthetic files only. Run from the repo root: python tests/test_local_parse.py"""
import contextlib
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/parse")
import pandas as pd

import local_parse as L

BODY = ("<P>Item 1. Business</P><P>We use machine learning models to detect payment fraud for our merchants in real time.</P>"
        "<P>Item 1A. Risk Factors</P><P>Our artificial intelligence tools may produce wrong results that harm customers.</P>"
        "<P>Item 2. Properties</P><P>We lease offices.</P><P>Item 7. Management's Discussion and Analysis</P>"
        "<P>We invest in generative AI to improve support.</P><P>Item 8. Financial Statements</P><P>None.</P>")


def doc(body=BODY):
    return ("<html><body>" + body + "</body></html>").encode()


def make_input(d, n=3):
    os.makedirs(d)
    for i in range(n):
        open(os.path.join(d, f"000000000{i}-25-00000{i}.htm"), "wb").write(doc())
    open(os.path.join(d, "0000000009-25-000009.htm"), "wb").write(b"")  # empty file: recorded as an error or zero text, never a crash
    return n + 1


def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        L.main(argv)
    return buf.getvalue()


def result_line(out):
    return [ln for ln in out.splitlines() if ln.startswith("RESULT ")][0]


def test_year_run_writes_per_file_stats_under_the_year_folder_and_prints_result():
    with tempfile.TemporaryDirectory() as d:
        n = make_input(os.path.join(d, "in"))
        root = os.path.join(d, "root")
        out = run(["--local-dir", os.path.join(d, "in"), "--year", "2025", "--out-root", root, "--procs", "2"])
        line = result_line(out)
        assert line.startswith(f"RESULT files={n} errors=") and "sentences=" in line and "by_section=" in line and "total_chars=" in line
        folder = os.path.join(root, "2025")
        stats = pd.read_parquet(os.path.join(folder, "stats.parquet"))
        sents = pd.read_parquet(os.path.join(folder, "sentences.parquet"))
        assert os.path.exists(os.path.join(folder, "result.txt"))
        assert list(stats.columns[:len(L.STAT_COLS)]) == L.STAT_COLS  # the old columns keep name and order
        assert {"key", "n_sentences", "error", "total_chars", "ai_1", "ai_1a", "ai_7"} <= set(stats.columns)
        assert len(stats) == n and stats["key"].nunique() == n and set(stats["key"]) == set(os.listdir(os.path.join(d, "in")))
        good = stats[stats["key"].str.startswith("0000000000")].iloc[0]
        assert good["n_sentences"] == good["ai_1"] + good["ai_1a"] + good["ai_7"] == 3 and good["error"] == ""
        assert int(stats["n_sentences"].sum()) == len(sents)


def test_total_chars_and_sentences_equal_the_shared_parser_directly():
    import parse_lib as P
    text = P.html_to_text(doc())
    secs = P.extract_sections(text)
    expect = sum(len(P.ai_sentences(secs[k])) for k in P.SECTION_NAME)
    with tempfile.TemporaryDirectory() as d:
        make_input(os.path.join(d, "in"), n=1)
        line = result_line(run(["--local-dir", os.path.join(d, "in"), "--year", "2025", "--out-root", os.path.join(d, "r"), "--procs", "1"]))
        assert f"sentences={expect} " in line and f"total_chars={len(text)} " in line


def test_finished_year_is_skipped_and_force_reruns():
    with tempfile.TemporaryDirectory() as d:
        make_input(os.path.join(d, "in"))
        base = ["--local-dir", os.path.join(d, "in"), "--year", "2024", "--out-root", os.path.join(d, "r"), "--procs", "1"]
        first = run(base)
        folder = os.path.join(d, "r", "2024")
        stamp = os.path.getmtime(os.path.join(folder, "stats.parquet"))
        second = run(base)
        assert "SKIP year 2024" in second and result_line(second).split(" elapsed_s=")[0] == result_line(first).split(" elapsed_s=")[0]
        assert os.path.getmtime(os.path.join(folder, "stats.parquet")) == stamp
        third = run(base + ["--force"])
        assert "SKIP" not in third and result_line(third).split(" elapsed_s=")[0] == result_line(first).split(" elapsed_s=")[0]


def test_incomplete_year_without_result_file_is_rerun():
    with tempfile.TemporaryDirectory() as d:
        make_input(os.path.join(d, "in"))
        folder = os.path.join(d, "r", "2023")
        os.makedirs(folder)
        open(os.path.join(folder, "stats.parquet"), "wb").write(b"partial")
        out = run(["--local-dir", os.path.join(d, "in"), "--year", "2023", "--out-root", os.path.join(d, "r"), "--procs", "1"])
        assert "SKIP" not in out and pd.read_parquet(os.path.join(folder, "stats.parquet")).shape[0] == 4


def test_year_sets_the_bucket_prefix_and_explicit_prefix_wins():
    assert L.default_prefix("2022", "") == "raw/10-K/2022/"
    assert L.default_prefix("2022", "x/") == "x/" and L.default_prefix(None, "") == ""


def test_run_without_year_still_works_with_out():
    with tempfile.TemporaryDirectory() as d:
        make_input(os.path.join(d, "in"))
        out = run(["--local-dir", os.path.join(d, "in"), "--procs", "1", "--out", os.path.join(d, "o")])
        assert result_line(out).startswith("RESULT files=4 ") and os.path.exists(os.path.join(d, "o", "stats.parquet"))


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
