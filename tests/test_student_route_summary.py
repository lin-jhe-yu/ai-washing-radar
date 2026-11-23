"""Tests for src/classify/student_route_summary.py with a small synthetic parquet only (never touches data/).
Run from the repo root: python tests/test_student_route_summary.py (or pytest)."""
import io
import os
import sys
import tempfile

sys.path.insert(0, "src/classify")
import pandas as pd

import student_route_summary as M


def frame():
    """12 sentences: Business 2022 (4), Business 2023 (2), MD&A 2022 (2), Risk Factors 2023 (4)."""
    rows = [
        ("Business", 2022, "concrete", "concrete", "student"), ("Business", 2022, "vague", "concrete", "teacher"),
        ("Business", 2022, "vague", "vague", "student"), ("Business", 2022, "risk", "vague", "teacher"),
        ("Business", 2023, "concrete", "concrete", "student"), ("Business", 2023, "vague", "vague", "student_invalid"),
        ("MD&A", 2022, "concrete", "vague", "teacher"), ("MD&A", 2022, "vague", "vague", "student"),
        ("Risk Factors", 2023, "risk", "risk", "student"), ("Risk Factors", 2023, "risk", "risk", "student"),
        ("Risk Factors", 2023, "vague", "risk", "teacher"), ("Risk Factors", 2023, "concrete", "concrete", "student"),
    ]
    return pd.DataFrame([{"sid": f"s{i}", "year": y, "section": s, "label": b, "final_label": a, "label_source": src}
                         for i, (s, y, b, a, src) in enumerate(rows)])


def write(d, df, name="r.parquet"):
    p = os.path.join(d, name)
    df.to_parquet(p, index=False)
    return p


def test_tables_are_right_on_a_hand_made_example():
    df = M.load(write(tempfile.mkdtemp(), frame()), 12)
    t = M.label_table(df).set_index(["section", "year"])
    r = t.loc[("Business", 2022)]
    assert (r["before concrete"], r["before risk"], r["before vague"]) == (1, 1, 2) and (r["after concrete"], r["after risk"], r["after vague"]) == (2, 0, 2) and r["n"] == 4
    assert t.loc[("Risk Factors", 2023), "after risk"] == 3 and t["n"].sum() == 12
    cs = M.concrete_share(df).set_index("year")
    assert cs.loc[2022, "n"] == 6 and cs.loc[2022, "before concrete"] == 2 and cs.loc[2022, "before vague"] == 3
    assert abs(cs.loc[2022, "before share"] - 40.0) < 1e-9 and abs(cs.loc[2022, "after share"] - 100 * 2 / (2 + 4)) < 1e-9
    assert abs(cs.loc["all years", "before share"] - 100 * 3 / 7) < 1e-9 and cs.loc[2023, "n"] == 2  # Risk Factors is not in this table
    st = M.source_table(df)
    assert st.loc["Business", "student"] == 3 and st.loc["Business", "teacher"] == 2 and st.loc["Business", "student_invalid"] == 1
    assert st.loc["All", "All"] == 12 and st.loc["MD&A", "teacher"] == 1
    only = M.concrete_share(df, ["MD&A"]).set_index("year")
    assert only.loc[2022, "before share"] == 50.0 and only.loc[2022, "after share"] == 0.0


def test_stops_on_a_missing_column_a_wrong_total_and_bad_values():
    d = tempfile.mkdtemp()
    for col in ("final_label", "label_source", "section", "year", "label"):
        try:
            M.load(write(d, frame().drop(columns=[col])), 12)
        except M.StopRun as e:
            assert col in str(e)
        else:
            raise AssertionError("must stop")
    try:
        M.load(write(d, frame()), 145414)
    except M.StopRun as e:
        assert "expected 145414" in str(e)
    else:
        raise AssertionError("must stop")
    bad = frame()
    bad.loc[0, "label_source"] = "other"
    try:
        M.load(write(d, bad), 12)
    except M.StopRun as e:
        assert "label_source" in str(e)
    else:
        raise AssertionError("must stop")
    try:
        M.load(os.path.join(d, "nope.parquet"), 12)
    except M.StopRun as e:
        assert "student_route.py" in str(e)
    else:
        raise AssertionError("must stop")
    assert M.EXPECTED_ROWS == 145414


def test_the_section_is_appended_once_and_the_text_above_is_unchanged():
    d = tempfile.mkdtemp()
    md = os.path.join(d, "routing.md")
    above = "# Student routing\n\nExisting text.\n\n```\nsome table\n```\n"
    open(md, "w").write(above)
    p = write(d, frame())
    buf = io.StringIO()
    M.run(p, md, 12, log=lambda m: print(m, file=buf))
    first = open(md).read()
    assert first.startswith(above.rstrip("\n") + "\n\n## Post-routing summary") and first.count(M.HEADING) == 1
    M.run(p, md, 12, log=lambda m: None)
    assert open(md).read() == first  # a rerun replaces its own section, nothing is duplicated
    changed = frame()
    changed.loc[0, "final_label"] = "vague"
    M.run(write(d, changed, "r2.parquet"), md, 12, log=lambda m: None)
    second = open(md).read()
    assert second != first and second.count(M.HEADING) == 1 and second.startswith(above.rstrip("\n"))
    assert M.HEADING in buf.getvalue() and "appended to:" in buf.getvalue()
    # the md file is created if it does not exist
    new = os.path.join(d, "new.md")
    M.run(p, new, 12, log=lambda m: None)
    assert open(new).read().startswith(M.HEADING)


def test_no_sentence_text_and_all_counts_in_the_output():
    df = frame()
    df["sentence"] = [f"secret sentence text {i}" for i in range(12)]  # a text column in the input must never reach the output
    d = tempfile.mkdtemp()
    md = os.path.join(d, "r.md")
    buf = io.StringIO()
    M.run(write(d, df), md, 12, log=lambda m: print(m, file=buf))
    text = open(md).read() + buf.getvalue()
    assert "secret" not in text and "sentence text" not in text.replace("no sentence text", "")
    for part in ("### 1. Label by section and filing year", "### 2. Business and MD&A only", "### 3. label_source counts by section",
                 "Business and MD&A together:", "MD&A alone:", "Business alone:", "all years", "student_invalid", "12 sentences"):
        assert part in text, part


def test_the_routing_script_is_not_touched_by_this_one():
    src = open("src/classify/student_route_summary.py").read()
    assert "student_route" in src and "import student_route" not in src and "from student_route" not in src  # no import, no call
    assert "label_sentences" not in src and "GEMINI" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
