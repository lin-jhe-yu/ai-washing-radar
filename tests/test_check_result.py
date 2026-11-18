"""Tests for src/analysis/check_result.py on synthetic input. Run from the repo root: python tests/test_check_result.py (or pytest)."""
import contextlib
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, "src/analysis")
import check_result as C

LINE = "RESULT files=57 errors=0 sentences=391 by_section={'Business': 109, 'MD&A': 18, 'Risk Factors': 264} total_chars=21386857 elapsed_s=30.8"
EXP = {"files": 57, "errors": 0, "sentences": 391, "by_section": {"Risk Factors": 264, "Business": 109, "MD&A": 18}, "total_chars": 21386857}


def run(text, expected):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "driver.log")
        open(p, "w").write(text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = C.main([p, expected if isinstance(expected, str) else json.dumps(expected)])
        return code, buf.getvalue()


def test_ok_ignores_elapsed_and_key_order():
    code, out = run("ENV driver x\n" + LINE + "\n", EXP)
    assert code == 0 and "DIFF" not in out and out.count("OK ") == 5


def test_double_quoted_by_section_and_other_elapsed():
    line = LINE.replace("'", '"').replace("elapsed_s=30.8", "elapsed_s=999.9")
    assert run(line, EXP)[0] == 0


def test_diff_in_one_number_exits_1_and_names_the_field():
    code, out = run(LINE.replace("total_chars=21386857", "total_chars=21386858"), EXP)
    assert code == 1 and "DIFF total_chars: expected 21386857 actual 21386858" in out and out.count("OK ") == 4


def test_diff_in_by_section():
    code, out = run(LINE.replace("'Business': 109", "'Business': 108"), EXP)
    assert code == 1 and out.startswith("OK") and "DIFF by_section" in out


def test_missing_field_and_missing_result_line():
    code, out = run(LINE.replace("errors=0 ", ""), {"errors": 0})
    assert code == 1 and "actual <missing>" in out
    code, out = run("no result here\n", EXP)
    assert code == 1 and "no RESULT line" in out


def test_last_result_line_is_used_and_8k_line_parses():
    text = "RESULT files=1 errors=5\nRESULT shards=329 filings=327796 skipped_non_200=0 errors=0 ai_sentences=900 total_chars=1 elapsed_s=2.0\n"
    code, out = run(text, {"shards": 329, "filings": 327796, "errors": 0, "elapsed_s": 1})
    assert code == 0 and "elapsed_s" not in out


def test_expected_from_json_file_and_extra_actual_keys_are_ignored():
    with tempfile.TemporaryDirectory() as d:
        ep = os.path.join(d, "exp.json")
        json.dump({"files": 57}, open(ep, "w"))
        assert run(LINE, ep)[0] == 0


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
