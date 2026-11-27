"""Tests for app/data.py (and a smoke run of app/streamlit_app.py when streamlit is installed). Reads only docs/figures/data and docs/FACTS.md;
no network, no database. Run from the repo root: python tests/test_dashboard_data.py (or pytest)."""
import os
import sys

sys.path.insert(0, "app")
import data as D

FACTS_TEXT = open("docs/FACTS.md", encoding="utf-8").read()


def test_every_csv_loads_and_has_the_needed_columns():
    for fig, cols in D.column_names().items():
        print(f"figure {fig}: {cols}")
    for fig in D.CSV_FILES:
        df = D.load(fig)
        assert len(df) > 0, fig


def test_a_missing_column_or_file_stops_with_a_message():
    import tempfile
    import shutil
    d = tempfile.mkdtemp()
    try:
        D.load(21, d)
    except D.DashboardDataError as e:
        assert "missing CSV" in str(e)
    else:
        raise AssertionError("must stop")
    open(os.path.join(d, D.CSV_FILES[21]), "w").write("odds_ratio_per_0_1_gap,ci_low\n1.0,0.9\n")
    try:
        D.load(21, d)
    except D.DashboardDataError as e:
        assert "ci_high" in str(e) and "odds_ratio_per_0_1_gap" in str(e)
    else:
        raise AssertionError("must stop")
    shutil.rmtree(d)


def test_sentence_totals_equal_facts():
    assert "145,414" in FACTS_TEXT
    assert int(D.load(14)["total_sentences"].sum()) == 145414
    assert int(D.load(15)["sentences"].sum()) == 145414


def test_main_test_numbers_equal_facts():
    m = D.main21(D.load(21))
    assert (m["odds_ratio"], m["ci_low"], m["ci_high"], m["ten_ks"], m["events"]) == (1.0507, 0.9612, 1.1458, 2700, 61)
    assert "1.0507 [0.9612, 1.1458]" in FACTS_TEXT and "2,700 10-Ks" in FACTS_TEXT and "61 events" in FACTS_TEXT


def test_qa_correct_answers_equal_facts():
    tot = D.qa_totals(D.load(22))
    assert tot["run 1"] == (18, 25) and tot["run 2"] == (23, 25)
    assert "18 of 25 correct" in FACTS_TEXT and "23 of 25 correct" in FACTS_TEXT


def test_no_csv_has_sentence_text_company_name_or_cik():
    for fig in D.CSV_FILES:
        df = D.load(fig)
        assert D.forbidden_columns(df) == [], (fig, D.forbidden_columns(df))
        assert D.long_text_columns(df) == [], (fig, D.long_text_columns(df))
    import pandas as pd
    bad = pd.DataFrame({"text": ["x"], "cik": [1], "company_name": ["a"], "n": [1]})
    assert set(D.forbidden_columns(bad)) == {"text", "cik", "company_name"}


def test_findings_parse_for_all_nine_figures_with_a_tag():
    f = D.load_findings()
    assert sorted(f) == list(range(14, 23))
    for fig, (text, tag) in f.items():
        assert text and tag == "M", (fig, tag)


def test_chart_tables_have_the_expected_shapes():
    assert list(D.trend14(D.load(14)).columns) == ["25th percentile", "median", "75th percentile", "95th percentile"]
    assert D.trend14(D.load(14)).index[-1] == "2026 (partial)"
    assert D.labels15(D.load(15), "Business").shape == (5, 3)
    assert D.concrete16(D.load(16)).shape == (5, 3)
    assert D.coverage17(D.load(17), "any_rd_pct").shape == (5, 2)
    assert D.gap19(D.load(19)).shape == (5, 3)
    assert list(D.labels15(D.load(15), "Business").columns) == ["concrete", "vague", "risk"]
    assert list(D.gap19(D.load(19)).columns) == ["25th percentile", "median", "75th percentile"]
    assert D.events20(D.load(20), 12).shape == (3, 2) and D.events20(D.load(20), 24).shape == (3, 2)
    assert D.qa22(D.load(22)).shape[0] == 5
    c = D.counts20(D.load(20), 12)
    ai = c[c["group"] == "AI sentences"].set_index("event")
    assert int(ai.loc["8-K Item 4.02", "events"]) == 174 and int(ai.loc["8-K Item 4.02", "eligible_10ks"]) == 8342


def test_the_app_and_data_modules_have_no_network_or_database_code():
    for p in ("app/data.py", "app/streamlit_app.py"):
        src = open(p, encoding="utf-8").read().lower()
        for word in ("pymongo", "requests", "urllib", "socket", "mongodb+srv", "environ", "getenv"):
            assert word not in src, (p, word)
        assert src.isascii()


def streamlit_available():
    try:
        import streamlit  # noqa: F401
        from streamlit.testing.v1 import AppTest  # noqa: F401
        return True
    except ImportError:
        return False


def test_streamlit_app_runs_without_an_exception():
    if not streamlit_available():
        print("SKIP test_streamlit_app_runs_without_an_exception: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("app/streamlit_app.py", default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 5
    assert [t.label for t in at.tabs] == ["Overview", "Trends", "Coverage and R&D", "Gap, events and the main test", "Q&A evaluation"]
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "No association detected" in " ".join(m.value for m in at.markdown)
    assert "Different setups; 25 questions written by the assistant; not a controlled comparison." in " ".join(m.value for m in at.markdown)
    assert "Status tag: M" in text


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
