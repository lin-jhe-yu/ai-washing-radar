"""Tests for app/data.py (and a smoke run of app/streamlit_app.py when streamlit is installed). Reads only docs/figures/data and docs/FACTS.md;
no network, no database. Run from the repo root: python tests/test_dashboard_data.py (or pytest)."""
import importlib.util
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, "app")
import data as D

APP_PATH = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")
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


def test_findings_parse_for_all_ten_figures_with_a_tag():
    f = D.load_findings()
    assert sorted(f) == list(range(14, 23)) + [24]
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
    for p in ("app/data.py", "app/streamlit_app.py", "app/charts.py"):
        src = open(p, encoding="utf-8").read().lower()
        # "os.environ" instead of "environ": the banner of the Sentences page says "in the environment" (the page reads the variable in app/atlas_search.py)
        for word in ("pymongo", "requests", "urllib", "socket", "mongodb+srv", "os.environ", "getenv", "mdb_mcp_connection_string"):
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
    from streamlit.util import calc_hash
    at = AppTest.from_file(APP_PATH, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    # st.navigation pages (position hidden): AppTest has no public call for them; the page hash is the hash of the url path (streamlit.navigation.page).
    paths = {"Overview": "", "Data": "data", "Trends": "trends", "The gap": "the-gap", "Sentences": "sentences", "Evidence": "evidence", "Ask": "ask",
             "The test": "the-test", "Gap and events": "gap-and-events"}
    assert list(paths) == D.PAGES == ["Overview", "Data", "Trends", "The gap", "Sentences", "Evidence", "Ask", "The test", "Gap and events"]
    saved_var = os.environ.pop("MDB_MCP_CONNECTION_STRING", None)          # the pages are checked in the "Not enabled" state
    saved_key = os.environ.pop("GEMINI_API_KEY", None)
    seen = {}
    for page, path in paths.items():
        at._page_hash = calc_hash(path)
        at.run()
        assert not at.exception, (page, [e.value for e in at.exception])
        seen[page] = " ".join(m.value for m in at.markdown)
        assert not at.sidebar.markdown, page                                   # no sidebar content: the dock replaces it
        assert "eyebrow" not in seen[page].replace(".eyebrow", ""), page        # no small label above the headline on any page
        assert ".st-key-dock" in seen[page] and (page in ("Overview", "Sentences", "Ask") or 'class="pt"' in seen[page]), page
        assert page in ("Overview", "Sentences", "Ask") or 'class="bd bd-M"' in seen[page], page      # these pages show no figure badge
    at._page_hash = calc_hash("ask")                                           # back on Ask (the loop ended on another page) for the widget checks below
    at.run()
    assert "A higher claim gap shows no association with later Item 4.02 filings. 145,414 sentences, 12,342 10-Ks, one registered test." in seen["Overview"]
    assert 'class="headline">AI claims are getting less concrete.<' in seen["Overview"]
    for word in ("145,414", "12,342", "3,622", "19.3% to 72.3%", "Concrete share (percent): 57.0% to 48.4%", "No association detected: 1.05 [0.96, 1.15]",
                 "only large associations could have been detected", "fixed panel of 654 companies", "source: docs/FACTS.md and docs/decisions.md",
                 "one registered test"):
        assert word in seen["Overview"], word
    assert 'class="pt">The test<' in seen["The test"] and "No association detected; only large associations could have been detected." in seen["The test"]
    assert "Different setups; 25 questions written by the assistant; not a controlled comparison." in seen["Evidence"] and 'class="pt">Evidence<' in seen["Evidence"]
    assert "does not start at zero" in seen["Trends"] and "from 30 to 65 percent" in seen["Trends"]
    assert ">Figure 21<" in seen["The test"].replace("</span>", "<") or "Figure 21<span" in seen["The test"]
    assert "Figures 14, 17, 18<span" in seen["Data"] and "Figures 15, 16<span" in seen["Trends"] and "Figure 22<span" in seen["Evidence"]
    if saved_var is not None:
        os.environ["MDB_MCP_CONNECTION_STRING"] = saved_var
    if saved_key is not None:
        os.environ["GEMINI_API_KEY"] = saved_key
    ask = seen["Ask"]
    ask_caps = " ".join(c.value for c in at.caption)                            # popover paragraphs written with st.caption
    assert 'class="headline">Ask about what you see.<' in ask and "The model never sees sentence text." in ask and "not evaluated like the main Q&A" in ask_caps
    assert "Not enabled: missing the environment variable GEMINI_API_KEY" in ask and "The rest of the dashboard works without it." in ask
    assert "Not enabled:" not in seen["Evidence"] and "Not enabled:" not in seen["Overview"] and "Not enabled:" not in seen["The gap"]
    for word in ('class="pt">Sentences<', "What this page does", "One search on the Atlas Search index text_idx with the chosen filters, at most 5 results, read-only user.",
                 "Sentence text is quoted from public filings and can name companies or products. Labels describe how specific a sentence is, not whether it is true.",
                 "Not enabled: needs the read-only connection string in the environment. The rest of the dashboard works without it.", "Search is not enabled."):
        assert word in seen["Sentences"], word
    assert "No company names appear here" not in seen["Sentences"] and "No company names appear here" not in ask
    assert 'class="ctxl">Context<' in ask and ("no dots selected" in ask or 'class="ctxchip"' in ask)      # the loop arrives from Evidence: its dots are preselected
    labels = [b.label for b in at.button]
    actions = [x for x in labels if x in ("Explain", "Insight", "Limits", "Verify")]
    assert actions == ["Explain", "Insight", "Limits", "Verify"] and "Clear chat" in labels and "Reset connection" not in labels and "Clear dots" in labels
    assert "Show" not in labels and "Hide" not in labels and "Select all on this page" not in labels and "+ Add" not in labels and len(at.checkbox) == 0     # no Show/Hide section, no picker
    assert len(at.get("vega_lite_chart")) == 1                                                 # the radar is the only chart on the page
    mcp_here = importlib.util.find_spec("mcp") is not None
    assert all(b.disabled for b in at.button if b.label in ("Explain", "Insight", "Limits"))  # the model actions need the key
    assert all(b.disabled == (not mcp_here) for b in at.button if b.label == "Verify")       # Verify needs the mcp package and the launcher, not the key
    banner = [m.value for m in at.markdown if "Not enabled:" in m.value][0].split(">", 1)[1]    # the text after the opening tag of the div
    assert "GEMINI_API_KEY" in banner and "=" not in banner and "sk-" not in banner and "AIza" not in banner     # names what is missing, never a value
    import ask_page as AP
    for q in AP.EXAMPLES:                                                                      # the empty state shows the three example questions and the caption
        assert q in labels, q
    assert len(AP.EXAMPLES) == 3 and AP.EMPTY_CAPTION in ask and AP.EMPTY_CAPTION == "Click dots on the radar, or a page name for the whole sector, then use an action. Or type a question."
    assert not hasattr(AP, "LEDE") and 'class="lede"' not in ask                                 # no muted line under the Ask headline
    assert "Sector = page. Inner ring: the number can be recomputed (Verify). Outer ring: recorded result. A dot is a card, never a company." in ask
    assert "Ask is experimental and is not evaluated like the main Q&A." in ask_caps          # in the "i" popover
    assert "Session cost 0.0000 of 0.50 USD" in ask and "Experimental" not in ask             # in the "i" popover; the footer line is gone
    assert "Reset connection" not in ask and "Reset connection" not in ask_caps and [p for p in at.get("popover")] and len([p for p in at.get("popover")]) == 1     # no "..." popover, only the "i" one
    assert "footline" not in ask and not [m for m in at.markdown if m.value.lstrip().startswith("Experimental")]
    page_src = open(os.path.join(os.path.dirname(APP_PATH), "ask_page.py"), encoding="utf-8").read()
    assert "footline" not in page_src and "footer_html" not in page_src
    import ask_page as AP2
    ap = AP2.STYLE
    assert "width: 24px; min-width: 24px; height: 24px" in ap.split(".st-key-ctx_info button {")[1].split("}")[0]                                      # the "i" is a 24 px circle
    abtn = ap.split(".st-key-astack button {")[1].split("}")[0]
    assert "height: 32px" in abtn and "min-width: 32px" in abtn and "padding: 0 8px" in abtn and "border-radius: 16px" in abtn                         # round 32 px action buttons
    assert ap.count("flex: 1 1 0; min-width: 0; height: var(--askh);") == 2 and "flex: 3 1 0" not in ap and "flex: 2 1 0" not in ap                   # the two columns have equal weight
    assert not hasattr(AP2, "reset_connection") and "st-key-more" not in ap
    box = ap.split('[class*="st-key-ask_msgs"] {')[1].split("}")[0]
    assert "mask-image: linear-gradient(to bottom, transparent 0, #000 22px, #000 calc(100% - 22px), transparent 100%)" in box and "-webkit-mask-image" in box and "padding: 22px 0 22px 0" in box   # fade at the top and the bottom
    blue = [l for l in ap.split("\n") if "st-key-astack" in l and ("#4F8CB0" in l or "#1F5F86" in l)]
    assert not [l for l in blue if "border" in l.split("{")[1] and "#1F5F86" in l.split("{")[1].split("border")[1].split(";")[0]]       # no blue outline rule at rest
    assert "border-color: #C9D3DC" in ap.split(".st-key-astack button, .st-key-astack button:disabled {")[1].split("}")[0]               # one rule for the grey outline of all four
    verify_rule = ap.split(".st-key-astack .st-key-act_verify button, .st-key-astack .st-key-act_verify button:disabled {")[1].split("}")[0]
    assert "color: #1F5F86" in verify_rule and "border" not in verify_rule                                                               # Verify: icon colour only
    assert "#4F8CB0" in AP2.last_action_style("verify") and "act_verify" in AP2.last_action_style("verify") and ap.count("border-color: #4F8CB0") == 0   # the last used one gets the ring
    assert 'USD' not in open(os.path.join(os.path.dirname(APP_PATH), "ask_page.py"), encoding="utf-8").read().split("def meta_line")[1].split("def format_explain_text")[0].split("tail =")[1].split("\n")[0]
    assert 'width: calc(100% - 64px) !important' in page_src and '[class*="st-key-msg_"]' in page_src          # answer cards keep a 64 px gap on the right
    assert "text-decoration: underline" in page_src.split('[class*="st-key-ran_"] button, [class*="st-key-ran_"] button p')[1].split("}")[0] and "word-spacing: normal" in page_src
    code = (ask + open(os.path.join(os.path.dirname(APP_PATH), "ask_page.py"), encoding="utf-8").read()).lower()
    assert not re.search(r"#d62728|#2ca02c|\bred\b|\bgreen\b", code), "no red or green on the Ask page"
    import hashlib
    import ask_engine as AE
    assert hashlib.sha256(AE.SYSTEM_PROMPT.encode("utf-8")).hexdigest() == "4e857f96756dd18de5669c88d3346de071a3360ec42edc006f2b441bc163cd39"
    assert "Not enabled:" not in seen["The gap"]
    assert 'class="pt">The gap<' in seen["The gap"] and "Figure 24<span" in seen["The gap"]
    for word in ("No company names appear on this page.", "A high gap is not evidence that a claim is false: R&amp;D may be booked elsewhere and many points rest on few AI sentences.",
                 "3,622 points; median 4 AI sentences per 10-K.", "Above the dashed diagonal the claims rank higher than the R&amp;D intensity"):
        assert word in seen["The gap"], word
    assert "No company names appear on this page." not in seen["The test"]
    for word in ("The dot is the estimate; the line is the 95 percent interval.", "The dashed line at 1 means no association.",
                 "The interval includes 1, so no association was detected.", "<td>2025</td><td>750</td><td>12</td>"):
        assert word in seen["The test"], word


def test_headline_numbers_appear_in_the_finding_text():
    findings = D.load_findings()
    for page, (text, figs) in D.HEADLINES.items():
        assert text.isascii() and "washing" not in text.lower() and "fraud" not in text.lower(), page
        joined = " ".join(findings[f][0] for f in figs)
        for num in D.headline_numbers(text):
            assert num in joined, (page, num)


def test_long_tables_use_plain_names_and_fixed_series():
    for df in (D.long14(D.load(14)), D.long19(D.load(19)), D.long17(D.load(17)), D.long20(D.load(20)), D.long22(D.load(22)), D.long16(D.load(16))):
        assert "series" in df.columns and not df["series"].str.contains("_pct|_p25|_p75|gap_").any()
    assert set(D.long15(D.load(15), "Business")["series"]) == {"concrete", "vague", "risk"}
    assert set(D.long22(D.load(22))["series"]) == {"Run 1", "Run 2"}
    assert any("(n=2)" in t for t in D.long22(D.load(22))["type"])
    f = D.forest21(D.load(21))
    assert f.shape == (1, 4) and f["low"][0] < 1.0 < f["high"][0]


def test_colours_use_no_red_or_green():
    import charts as C
    for c in (C.BLUE, C.GREY, C.YELLOW, C.BROWN):
        r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
        assert not (r > g + 60 and r > b + 60 and b < 80 and g < 100), c   # pure red
        assert not (g > r + 40 and g > b + 40), c                            # green
    cfg = open(".streamlit/config.toml", encoding="utf-8").read()
    assert 'base = "light"' in cfg and 'primaryColor = "#2B6F97"' in cfg


def is_red_or_green(hexcolor):
    import colorsys
    r, g, b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    deg = h * 360
    if s < 0.25 or v < 0.2:
        return False
    return deg <= 20 or deg >= 340 or 75 <= deg <= 165


def test_no_colour_in_the_css_or_in_the_chart_specs_is_red_or_green():
    import json
    import re
    import charts as C
    assert is_red_or_green("#FF0000") and is_red_or_green("#00AA00") and not is_red_or_green("#2B6F97") and not is_red_or_green("#B5651D")
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    colours = set(re.findall(r"#[0-9A-Fa-f]{6}\b", src))
    specs = [C.chart14(D.long14(D.load(14))), C.chart15(D.long15(D.load(15), "Business")), C.chart16(D.long16(D.load(16))), C.chart17(D.long17(D.load(17))),
             C.chart19(D.long19(D.load(19))), C.chart20(D.long20(D.load(20), 12)), C.chart21(D.forest21(D.load(21))), C.chart22(D.long22(D.load(22))), C.chart24(D.scatter24(D.load(24)))]
    for ch in specs:
        colours |= set(re.findall(r"#[0-9A-Fa-f]{6}\b", json.dumps(ch.to_dict())))
    assert len(colours) > 15
    bad = sorted(c for c in colours if is_red_or_green(c))
    assert bad == [], bad


def all_chart_specs():
    import charts as C
    return [C.chart14(D.long14(D.load(14))), C.chart15(D.long15(D.load(15), "Business")), C.chart16(D.long16(D.load(16))), C.chart17(D.long17(D.load(17))),
            C.chart19(D.long19(D.load(19))), C.chart20(D.long20(D.load(20), 12)), C.chart21(D.forest21(D.load(21))), C.chart22(D.long22(D.load(22))), C.chart24(D.scatter24(D.load(24)))]


def test_grey_is_only_used_for_no_ai_sentences_and_run_1():
    """#8A8F98 may colour only the series 'No AI sentences' and 'Run 1': checked in every scale of every chart and in marks and the CSS."""
    import charts as C
    allowed = {"No AI sentences", "Run 1"}
    grey = C.GREY.upper()
    found = []

    def walk(node):
        if isinstance(node, dict):
            dom, rng = node.get("domain"), node.get("range")
            if isinstance(dom, list) and isinstance(rng, list) and len(dom) == len(rng):
                for d, r in zip(dom, rng):
                    if isinstance(r, str) and r.upper() == grey:
                        found.append(d)
            for k, v in node.items():
                if isinstance(v, str) and v.upper() == grey and k in ("color", "fill", "stroke"):
                    found.append(f"mark {k}")
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    for ch in all_chart_specs():
        walk(ch.to_dict())
    assert found, "the grey series must exist (no-AI and run 1)"
    assert set(found) <= allowed, sorted(set(found) - allowed)
    assert {"No AI sentences", "Run 1"} <= set(found)
    assert grey not in open("app/streamlit_app.py", encoding="utf-8").read().upper()


def test_main_test_table_by_filing_year_equals_the_results_file():
    t = D.main_test_by_year()
    assert t.to_dict("records") == [{"filing_year": 2022, "ten_ks": 590, "events": 14}, {"filing_year": 2023, "ten_ks": 647, "events": 18},
                                    {"filing_year": 2024, "ten_ks": 713, "events": 17}, {"filing_year": 2025, "ten_ks": 750, "events": 12}]
    text = open("docs/results/gap_main_test.md", encoding="utf-8").read()
    for r in t.itertuples():
        assert f"| {r.filing_year} | {r.ten_ks} | {r.events} |" in text
    m = D.main21(D.load(21))
    assert int(t["ten_ks"].sum()) == m["ten_ks"] == 2700 and int(t["events"].sum()) == m["events"] == 61
    import tempfile
    d = tempfile.mkdtemp()
    open(os.path.join(d, "x.md"), "w").write("no table here\n")
    try:
        D.main_test_by_year(os.path.join(d, "x.md"))
    except D.DashboardDataError:
        pass
    else:
        raise AssertionError("must stop")


def test_every_chart_builds_a_vega_spec():
    import charts as C
    for ch in (C.chart14(D.long14(D.load(14))), C.chart15(D.long15(D.load(15), "MD&A")), C.chart16(D.long16(D.load(16))), C.chart17(D.long17(D.load(17))),
               C.chart19(D.long19(D.load(19))), C.chart20(D.long20(D.load(20), 24)), C.chart21(D.forest21(D.load(21))), C.chart22(D.long22(D.load(22))), C.chart24(D.scatter24(D.load(24)))):
        assert ch.to_dict()["$schema"]


def test_gap_scatter_csv_has_3622_points_and_no_identifying_columns():
    df = D.load(24)
    assert len(df) == 3622 and "3,622" in FACTS_TEXT
    assert list(df.columns) == ["filing_year", "rank_specificity", "rank_rd_over_revenue", "gap", "n"]
    for bad in ("accession", "cik", "name", "text", "sentence"):
        assert not any(bad in str(c).lower() for c in df.columns), bad
    assert D.forbidden_columns(df) == [] and D.long_text_columns(df) == []
    assert df.notna().all().all()
    assert sorted(df["filing_year"].unique()) == [2022, 2023, 2024, 2025, 2026]
    assert df.groupby("filing_year").size().tolist() == [590, 647, 713, 795, 877]


def test_gap_scatter_gap_identity_and_rank_ranges():
    df = D.load(24)
    assert (df["gap"] - (df["rank_specificity"] - df["rank_rd_over_revenue"])).abs().max() < 1e-9
    for col in ("rank_specificity", "rank_rd_over_revenue"):
        assert df[col].between(0, 1).all(), col
    assert (df["n"] >= 1).all()


def test_gap_scatter_tables_filter_by_year_and_report_counts():
    df = D.load(24)
    allp = D.scatter24(df)
    assert len(allp) == 3622 and set(allp["year"]) == {"2022", "2023", "2024", "2025", "2026 (partial)"}
    st = D.stats24(allp)
    assert st["points"] == 3622 and st["median_n"] == 4.0 and round(st["above_pct"], 1) == 50.7
    two = D.scatter24(df, [2022, 2023])
    assert len(two) == 590 + 647 and D.stats24(two)["points"] == 1237
    assert D.stats24(D.scatter24(df, [])) == {"points": 0, "median_n": None, "above_pct": None}
    assert D.years24(df) == [2022, 2023, 2024, 2025, 2026]


def test_gap_scatter_chart_has_a_dashed_diagonal_and_five_blue_years():
    import json
    import charts as C
    spec = json.dumps(C.chart24(D.scatter24(D.load(24))).to_dict())
    assert "strokeDash" in spec and "[6, 4]" in spec.replace("[6,4]", "[6, 4]")
    assert len(C.YEAR_BLUES) == len(C.YEAR_DOMAIN) == 5 and "0.35" in spec


def test_logo_files_are_plain_svg_without_external_references_or_scripts():
    import re
    import xml.etree.ElementTree as ET
    for name in ("logo.svg", "logo_small.svg"):
        path = os.path.join("assets", name)
        assert os.path.isfile(path), path
        text = open(path, encoding="utf-8").read()
        root = ET.fromstring(text)                                    # valid XML
        assert root.tag.endswith("}svg"), name
        tags = {el.tag.split("}")[-1].lower() for el in root.iter()}
        assert "script" not in tags and "foreignobject" not in tags and "image" not in tags and "use" not in tags, (name, tags)
        for el in root.iter():
            for key, val in el.attrib.items():
                assert not key.split("}")[-1].lower().startswith("on"), (name, key)       # no event handler
                assert "href" not in key.lower(), (name, key)                              # no link or external reference
                assert "javascript:" not in val.lower() and not re.search(r"url\(\s*['\"]?(https?:|//|data:)", val), (name, key)
        assert not re.search(r"@import|url\(\s*['\"]?(https?:|//)", text), name


def test_the_ask_page_preselects_the_cards_of_the_page_the_user_came_from():
    if not streamlit_available():
        print("SKIP test_the_ask_page_preselects_the_cards_of_the_page_the_user_came_from: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    saved_key = os.environ.pop("GEMINI_API_KEY", None)
    try:
        fresh = AppTest.from_file(APP_PATH, default_timeout=60)
        fresh._page_hash = calc_hash("ask")
        fresh.run()
        assert not fresh.exception, [e.value for e in fresh.exception]
        text = " ".join(m.value for m in fresh.markdown)
        assert "no dots selected" in text and "preselected from" not in text
        at = AppTest.from_file(APP_PATH, default_timeout=60).run()               # Overview
        at._page_hash = calc_hash("the-gap")
        at.run()
        at._page_hash = calc_hash("gap-and-events")                              # a page without cards does not replace the last page with cards
        at.run()
        at._page_hash = calc_hash("ask")
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        text = " ".join(m.value for m in at.markdown)
        assert "preselected from" not in text      # last_page_name is Gap and events: no card page, no change
        at._page_hash = calc_hash("the-gap")
        at.run()
        at._page_hash = calc_hash("ask")
        at.run()
        text = " ".join(m.value for m in at.markdown)
        assert "Preselected from The gap." in text and text.count('class="ctxchip"') == 3
        assert [b.label for b in at.button if b.label in ("Explain", "Insight", "Limits", "Verify")] == ["Explain", "Insight", "Limits", "Verify"]
    finally:
        if saved_key is not None:
            os.environ["GEMINI_API_KEY"] = saved_key


def test_the_logo_is_in_the_page_and_the_sidebar_is_empty():
    if not streamlit_available():
        print("SKIP test_the_logo_is_in_the_page_and_the_sidebar_is_empty: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP_PATH, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.sidebar.markdown
    main = " ".join(m.value for m in at.markdown)
    assert 'alt="AI-Washing Radar logo"' in main and "data:image/svg+xml;base64," in main and "Specificity of AI claims" not in main    # the logo only, no text
    assert "c2pa" not in main                                          # the metadata block is not embedded


def test_the_dock_has_seven_equal_items_the_separator_is_a_border_and_nothing_is_raised():
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    assert src.count('icon=f":material/{icon}:"') == 1 and "dock_sep" not in src and "dsep" not in src and "translateY(-6px)" not in src and "::before" not in src
    assert ".st-key-dock_ask, .st-key-dock_on_ask {margin-left: 6px; padding-left: 6px; border-left: 1px solid #D5DAE0;}" in src
    assert "width: 48px" in src and "height: 44px" in src and "letter-spacing: -0.6px" in src and "font-size: 44px" in src
    assert "SF Pro Text" in src and 'not([data-testid="stIconMaterial"])' in src            # the font stack is not applied to icon elements


def test_the_dock_has_seven_items_and_the_old_pages_are_not_in_it():
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    import re
    items = re.search(r"DOCK_ITEMS = \[(.*?)\]\n", src, re.S).group(1)
    names = re.findall(r'\("([^"]+)", "([a-z_]+)"\)', items)
    assert [n for n, _ in names] == ["Overview", "Data", "Trends", "The gap", "Sentences", "Evidence", "Ask"]
    assert [i for _, i in names] == ["home", "database", "trending_up", "scatter_plot", "manage_search", "verified", "forum"]
    assert "position=\"hidden\"" in src and "initial_sidebar_state=\"collapsed\"" in src


def test_the_dock_is_written_once_in_the_entry_file_with_one_persistent_highlight():
    import glob
    import re
    for path in glob.glob("app/*.py"):
        assert "with_dock" not in open(path, encoding="utf-8").read(), path
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    assert len(re.findall(r"\bdock\(", src)) == 2 and "dock(pg.title)" in src and src.index("pg.run()") < src.index("dock(pg.title)")     # the definition and one call after the page
    assert src.count('st.container(key="dock_ind")') == 1 and "transition: left 0.45s cubic-bezier(0.22, 1, 0.36, 1), width 0.45s cubic-bezier(0.22, 1, 0.36, 1)" in src
    assert "rgba(79,140,176,0.20)" in src and "border: 1px solid rgba(31,95,134,0.28)" in src and "blur(6px)" in src and "animation: indfade 0.3s ease-out" in src
    assert "color: #1F5F86 !important" in src and "color: #3E4C59" in src and "transition: color 0.3s" in src
    assert "background: #1F5F86" not in src and "color: #FFFFFF !important" not in src.split(".st-key-dock a [data-testid=\"stIconMaterial\"]")[1].split("</style>")[0]


def test_the_highlight_position_follows_the_dock_index_and_the_ask_separator():
    import ast
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    ns = {}
    wanted = ("DOCK_ITEMS", "DOCK_PAD", "DOCK_STEP", "DOCK_ASK_EXTRA")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) in wanted or (isinstance(t, ast.Tuple) and any(getattr(e, "id", None) in wanted for e in t.elts)) for t in node.targets):
            exec(compile(ast.Module([node], []), "x", "exec"), ns)
        if isinstance(node, ast.FunctionDef) and node.name == "dock_left":
            exec(compile(ast.Module([node], []), "x", "exec"), ns)
    f = ns["dock_left"]
    assert [f(n) for n, _ in ns["DOCK_ITEMS"]] == [10, 64, 118, 172, 226, 280, 347]
    assert f("The test") is None and f("Gap and events") is None


def test_every_page_has_seven_dock_links_and_ask_is_last():
    if not streamlit_available():
        print("SKIP test_every_page_has_seven_dock_links_and_ask_is_last: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    saved_var = os.environ.pop("MDB_MCP_CONNECTION_STRING", None)
    saved_key = os.environ.pop("GEMINI_API_KEY", None)
    try:
        at = AppTest.from_file(APP_PATH, default_timeout=60).run()
        for path in ("", "data", "trends", "the-gap", "sentences", "evidence", "ask", "the-test", "gap-and-events"):
            at._page_hash = calc_hash(path)
            at.run()
            assert not at.exception, (path, [e.value for e in at.exception])
            dock_links = [(p.proto.label, p.proto.icon) for p in at.get("page_link") if p.proto.icon.startswith(":material/")]
            assert [n for n, _ in dock_links] == ["Overview", "Data", "Trends", "The gap", "Sentences", "Evidence", "Ask"], path
            assert dock_links[-1] == ("Ask", ":material/forum:"), path
    finally:
        if saved_var is not None:
            os.environ["MDB_MCP_CONNECTION_STRING"] = saved_var
        if saved_key is not None:
            os.environ["GEMINI_API_KEY"] = saved_key


def test_the_css_has_the_five_spacing_tokens_and_the_stage_spacing_rules():
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    for token in ("--sp-1: 8px", "--sp-2: 12px", "--sp-3: 16px", "--sp-4: 24px", "--sp-5: 32px"):
        assert token in src, token
    assert "clamp(0px, calc((100vh - 700px) / 4), 56px)" in src and "@media (max-height: 700px)" in src
    assert "padding: 20px 24px" in src and "clamp(250px, calc(75vh - 202px), 460px)" in src and "height: 80px" in src
    assert "margin: var(--sp-1) auto var(--sp-5) auto" in src          # eyebrow to headline and headline to lede 8 px, lede to the first panel 32 px


def test_the_overview_has_no_hard_coded_chart_width_and_fills_its_panels():
    import re
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    body = src[src.index("def overview():"):src.index("def page_data():")]
    for m in re.finditer(r"\bwidth\s*=\s*(\d+)", body):
        assert int(m.group(1)) <= 600, m.group(0)                      # a width above 600 px would have to come from a computed value, not a literal
    assert body.count("fill=True") >= 4 and "height=\"stretch\"" in src
    charts = open("app/charts.py", encoding="utf-8").read()
    assert 'height="container" if fill else height' in charts and 'width="container"' in charts


def _ask_test(extra_state=None):
    """An AppTest on the Ask page in the Not enabled state (no key, no connection string); extra_state is set after the first run."""
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at._page_hash = calc_hash("ask")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    for k, v in (extra_state or {}).items():
        at.session_state[k] = v
    if extra_state:
        at.run()
        assert not at.exception, [e.value for e in at.exception]
    return at


def _without_keys():
    saved = {k: os.environ.pop(k, None) for k in ("GEMINI_API_KEY", "MDB_MCP_CONNECTION_STRING")}
    return saved


def _restore(saved):
    for k, v in saved.items():
        if v is not None:
            os.environ[k] = v


def test_the_ask_actions_have_constant_keys_and_labels_and_the_right_disabled_state():
    if not streamlit_available():
        print("SKIP test_the_ask_actions_have_constant_keys_and_labels_and_the_right_disabled_state: streamlit is not installed")
        return
    import ask_engine as AE
    import ask_page as AP
    saved = _without_keys()
    try:
        keys = ["act_explain", "act_insight", "act_limits", "act_verify"]
        labels = ["Explain", "Insight", "Limits", "Verify"]

        def acts(at):
            return [(b.key, b.label, b.disabled) for b in at.button if b.key in keys]
        at = _ask_test({"ctx_ids": [], "ctx_dirty": True})
        a = acts(at)
        assert [k for k, _, _ in a] == keys and [l for _, l, _ in a] == labels
        assert all(d for _, _, d in a)                                                      # no dot selected: all four disabled
        at = _ask_test({"ctx_ids": ["sentences_total", "main_population", "concrete_share", "p0_2024"], "ctx_dirty": True})
        a = {k: d for k, _, d in acts(at)}
        assert a["act_insight"] is True                                                      # 4 dots: Insight takes up to 3
        assert AE.INSIGHT_LIMIT_TEXT in " ".join(m.value for m in at.markdown) or a["act_insight"]
        assert a["act_explain"] and a["act_limits"]                                          # Not enabled: the model actions are disabled
        mcp_here = importlib.util.find_spec("mcp") is not None
        assert a["act_verify"] == (not mcp_here)                                             # Verify stays active (when mcp and the launcher exist)
        before = acts(at)
        at.session_state["last_action"] = "limits"
        at.run()
        assert [(k, l) for k, l, _ in acts(at)] == [(k, l) for k, l, _ in before]           # an action used does not change keys or labels
        assert at.session_state["last_action"] == "limits"
        assert AP.ACTION_ICONS == {"explain": ":material/info:", "insight": ":material/lightbulb:", "limits": ":material/warning:", "verify": ":material/check_circle:"}
    finally:
        _restore(saved)


def test_the_last_used_action_is_in_front_and_explain_is_the_default():
    if not streamlit_available():
        print("SKIP test_the_last_used_action_is_in_front_and_explain_is_the_default: streamlit is not installed")
        return
    import ask_page as AP
    saved = _without_keys()
    try:
        at = _ask_test()
        text = " ".join(m.value for m in at.markdown)
        assert "st-key-act_explain {z-index: 4;}" in text and "st-key-act_verify {z-index: 4;}" not in text
        assert at.session_state["last_action"] == "explain"
        at = _ask_test({"last_action": "verify"})
        text = " ".join(m.value for m in at.markdown)
        assert "st-key-act_verify {z-index: 4;}" in text and "st-key-act_explain {z-index: 4;}" not in text
        assert AP.last_action_style("nonsense") == AP.last_action_style("explain")
        css = AP.last_action_style("insight")
        assert "#4F8CB0" in css and "box-shadow" in css and css.count("st-key-act_insight") == 2
    finally:
        _restore(saved)


def test_what_it_ran_is_a_session_toggle_and_there_is_no_expander_on_the_ask_page():
    if not streamlit_available():
        print("SKIP test_what_it_ran_is_a_session_toggle_and_there_is_no_expander_on_the_ask_page: streamlit is not installed")
        return
    saved = _without_keys()
    try:
        msgs = [{"role": "user", "text": "Verify (1 card)"},
                {"role": "assistant", "kind": "verify", "rows": [{"card": "Sentences", "shown": "145,414", "recomputed": "145,414", "result": "Match"}],
                 "ran": [("Sentences", [{"fn": "count_sentences", "args": {"year": 2026}, "seconds": 0.5}])], "statuses": {}, "elapsed": 1.2}]
        at = _ask_test({"ask_messages": msgs})
        assert not at.get("expander"), "no st.expander on the Ask page"
        assert [b.label for b in at.button if b.key == "ran_1"] == ["What it ran"]
        assert not at.session_state["open_boxes"].get("ran_1")
        text = " ".join(m.value for m in at.markdown)
        assert 'class="ranbox"' not in text and 'class="upill"' in text and "1.2 s" in text and " - 1.2 s" in text
        at.button(key="ran_1").click().run()
        assert at.session_state["open_boxes"]["ran_1"] is True
        text = " ".join(m.value for m in at.markdown)
        assert 'class="ranbox"' in text and "count_sentences" in text
        assert not at.get("expander")
        at.button(key="ran_1").click().run()
        assert at.session_state["open_boxes"]["ran_1"] is False
    finally:
        _restore(saved)
    src = open(os.path.join(os.path.dirname(APP_PATH), "ask_page.py"), encoding="utf-8").read()
    assert "st.expander" not in src and ".expander(" not in src


def test_format_explain_text_splits_the_three_labels_and_leaves_other_text_unchanged():
    import ask_page as AP
    p1 = ("AI sentences: Status: M Explanation: All AI-related sentences found in the three sections of the 10-Ks of filing years 2022 to 2026. "
          "Caveats: AI-related sentences of the 10-K sections Business, MD&A and Risk Factors; 2026 is a partial year.")
    p2 = ("10-Ks in the main population: Status: M Explanation: The 10-Ks for which the claim gap is defined. "
          "Caveats: Operating companies with an AI sentence in Business or MD&A, R&D not negative and revenue positive.")
    assert AP.format_explain_text(p1) == [("AI sentences (M)", "All AI-related sentences found in the three sections of the 10-Ks of filing years 2022 to 2026.",
                                           "AI-related sentences of the 10-K sections Business, MD&A and Risk Factors; 2026 is a partial year.")]
    assert AP.format_explain_text(p1 + "\n\n" + p2)[1] == ("10-Ks in the main population (M)", "The 10-Ks for which the claim gap is defined.",
                                                           "Operating companies with an AI sentence in Business or MD&A, R&D not negative and revenue positive.")
    assert AP.format_explain_text("Plain text without labels.") == ["Plain text without labels."]
    partial = "Title: Status: M Explanation: only these two labels."
    assert AP.format_explain_text(partial) == [partial]
    assert AP.format_explain_text("Title: Explanation: x Caveats: y Status: M") == ["Title: Explanation: x Caveats: y Status: M"]


def _seed_exchanges(n):
    msgs = []
    for k in range(n):
        msgs += [{"role": "user", "text": f"Question {k}"}, {"role": "assistant", "kind": "text", "text": f"Answer {k}", "steps": [{"function": "f", "arguments": {}, "mcp_tool": None, "elapsed": None}], "elapsed": 0.5}]
    return msgs


def _pills(at):
    return [m.value for m in at.markdown if 'class="upill"' in m.value]


def _fake_enabled(AP, AE, run_action=None, show_message=None):
    saved = (AP.abilities, AE.status, AP.run_action, AP.show_message)
    AP.abilities = lambda cost: (True, True, {"model": None, "verify": None})
    AE.status = lambda session_cost=0.0: {"enabled": True, "reason": ""}
    if run_action:
        AP.run_action = run_action
    if show_message:
        AP.show_message = show_message
    return saved


def test_the_conversation_shows_only_the_latest_exchange_and_folds_the_earlier_ones():
    if not streamlit_available():
        print("SKIP test_the_conversation_shows_only_the_latest_exchange_and_folds_the_earlier_ones: streamlit is not installed")
        return
    saved = _without_keys()
    try:
        for n in (0, 1):
            at = _ask_test({"ask_messages": _seed_exchanges(n)})
            assert not [b for b in at.button if b.key == "ask_earlier_toggle"], n
        at = _ask_test({"ask_messages": _seed_exchanges(3)})
        ctl = [b for b in at.button if b.key == "ask_earlier_toggle"]
        assert len(ctl) == 1 and ctl[0].label == "Earlier"
        assert len(_pills(at)) == 1 and "Question 2" in _pills(at)[0]
        assert any('class="earliern">2<' in m.value for m in at.markdown)
        assert not at.session_state["ask_show_earlier"]
        at.button(key="ask_earlier_toggle").click().run()
        assert at.session_state["ask_show_earlier"] is True
        ctl = [b for b in at.button if b.key == "ask_earlier_toggle"]
        assert len(ctl) == 1 and ctl[0].label == "Earlier"                                        # constant label and key
        pills = _pills(at)
        assert [("Question %d" % k) in pills[k] for k in range(3)] == [True] * 3 and len(pills) == 3        # time order, the latest last
        at.button(key="ran_1").click().run()                                                      # What it ran keeps the fold state
        assert at.session_state["ask_show_earlier"] is True and len(_pills(at)) == 3
        at.button(key="ask_earlier_toggle").click().run()
        assert at.session_state["ask_show_earlier"] is False and len(_pills(at)) == 1 and len(at.session_state["ask_messages"]) == 6
        at.button(key="ask_earlier_toggle").click().run()
        at.button(key="ask_clear").click().run()                                                  # Clear chat: no exchange, closed fold
        assert at.session_state["ask_messages"] == [] and at.session_state["ask_show_earlier"] is False and not [b for b in at.button if b.key == "ask_earlier_toggle"]
    finally:
        _restore(saved)


def test_a_new_exchange_closes_the_fold_writes_the_pill_first_and_survives_a_failing_action():
    if not streamlit_available():
        print("SKIP test_a_new_exchange_closes_the_fold_writes_the_pill_first_and_survives_a_failing_action: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    import ask_engine as AE
    import ask_page as AP
    saved = _without_keys()
    events = []
    orig_show = AP.show_message

    def spy_show(m, ui, idx):
        events.append(("show", m["role"], idx))
        return orig_show(m, ui, idx)

    def fake_action(action, ids):
        events.append(("answer",))
        import streamlit as st
        st.session_state["ask_cost"] = st.session_state["ask_cost"] + 0.0013
        return {"role": "assistant", "kind": "explain", "text": "ok", "cost": 0.0013, "elapsed": 0.5}
    orig = _fake_enabled(AP, AE, fake_action, spy_show)
    try:
        at = AppTest.from_file(APP_PATH, default_timeout=60)
        at._page_hash = calc_hash("ask")
        at.run()
        at.session_state["ctx_ids"] = ["sentences_total"]
        at.session_state["ctx_dirty"] = True
        at.session_state["ask_messages"] = _seed_exchanges(2)
        at.session_state["ask_show_earlier"] = True
        at.run()
        assert len(_pills(at)) == 2                                                                 # open: both shown
        events.clear()
        at.button(key="act_explain").click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["ask_show_earlier"] is False and len(at.session_state["ask_messages"]) == 6   # a new exchange closes the fold
        i_pill, i_ans = events.index(("show", "user", 4)), events.index(("answer",))
        i_card = events.index(("show", "assistant", 5))
        assert i_pill < i_ans < i_card, events                                                      # the pill is written before the answer is computed
        assert len(_pills(at)) == 1 and "Explain (1 card)" in _pills(at)[0]
        assert "Session cost 0.0013 of 0.50 USD" in " ".join(m.value for m in at.markdown)         # the cost of the same run is unchanged
        assert "Thinking..." not in " ".join(m.value for m in at.markdown)                         # the placeholder is gone
        def boom(action, ids):
            raise RuntimeError("secret detail")
        AP.run_action = boom
        at.button(key="act_explain").click().run()
        assert not at.exception, [e.value for e in at.exception]
        msgs = at.session_state["ask_messages"]
        assert len(msgs) == 8 and msgs[-1]["text"] == "The answer could not be produced (RuntimeError)." and "secret" not in msgs[-1]["text"]
        assert "Thinking..." not in " ".join(m.value for m in at.markdown)
    finally:
        AP.abilities, AE.status, AP.run_action, AP.show_message = orig
        _restore(saved)
    src = open(os.path.join(os.path.dirname(APP_PATH), "ask_page.py"), encoding="utf-8").read()
    assert 'key=f"ask_msgs_{' in src and '[class*="st-key-ask_msgs"]' in src and "st-key-askbox" not in src and "st.expander" not in src
    ap = AP.STYLE
    assert "prefers-reduced-motion: reduce) {.thinkdots i {animation: none" in ap and "@keyframes thinkpulse" in ap
    box = ap.split('[class*="st-key-ask_msgs"] {')[1].split("}")[0]
    assert "transparent 0, #000 22px, #000 calc(100% - 22px), transparent 100%" in box and "padding: 22px 0 22px 0" in box


def test_the_cost_in_the_info_popover_includes_the_answer_of_the_same_run():
    if not streamlit_available():
        print("SKIP test_the_cost_in_the_info_popover_includes_the_answer_of_the_same_run: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    import ask_engine as AE
    import ask_page as AP
    saved = _without_keys()
    orig = (AP.abilities, AE.status, AP.run_action)

    def fake_action(action, ids):
        import streamlit as st
        st.session_state["ask_cost"] = st.session_state["ask_cost"] + 0.0013
        return {"role": "assistant", "kind": "explain", "text": "ok", "cost": 0.0013, "elapsed": 0.5}
    try:
        AP.abilities = lambda cost: (True, True, {"model": None, "verify": None})
        AE.status = lambda session_cost=0.0: {"enabled": True, "reason": ""}
        AP.run_action = fake_action
        at = AppTest.from_file(APP_PATH, default_timeout=60)
        at._page_hash = calc_hash("ask")
        at.run()
        at.session_state["ctx_ids"] = ["sentences_total"]
        at.session_state["ctx_dirty"] = True
        at.run()
        assert "Session cost 0.0000 of 0.50 USD" in " ".join(m.value for m in at.markdown)
        at.button(key="act_explain").click().run()
        assert not at.exception, [e.value for e in at.exception]
        text = " ".join(m.value for m in at.markdown)
        assert "Session cost 0.0013 of 0.50 USD" in text and "Experimental" not in text          # the info popover has the cost of the answer of the same run
        assert "0.0013 USD" not in text.replace("Session cost 0.0013 of 0.50 USD", "") and "0.5 s" in text        # under the answer only the time
        at.button(key="ran_1").click().run()                                                                      # the cost is the last line of the What it ran box
        assert "Cost 0.0013 USD" in " ".join(m.value for m in at.markdown)
        pop = [m.value for m in at.markdown if "Session cost" in m.value]
        assert len(pop) == 1 and "Session cost 0.0013 of 0.50 USD" in pop[0]
        assert "not evaluated like the main Q&A" in " ".join(c.value for c in at.caption)
        assert at.session_state["last_action"] == "explain"
        assert [b.label for b in at.button if b.key.startswith("act_")] == ["Explain", "Insight", "Limits", "Verify"]
    finally:
        AP.abilities, AE.status, AP.run_action = orig
        _restore(saved)


def test_the_gap_page_links_to_the_test_and_to_gap_and_events():
    if not streamlit_available():
        print("SKIP test_the_gap_page_links_to_the_test_and_to_gap_and_events: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    saved = _without_keys()
    try:
        at = AppTest.from_file(APP_PATH, default_timeout=60)
        at._page_hash = calc_hash("the-gap")
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        labels = [p.proto.label for p in at.get("page_link")]
        assert "Registered test: details" in labels and "Event rates after the 10-K" in labels
        src = open("app/streamlit_app.py", encoding="utf-8").read()
        assert 'key="gap_links"' in src and "font-size: 13px; color: #1F5F86" in src
    finally:
        _restore(saved)


def test_the_dock_shows_the_page_name_inside_the_highlight_for_the_active_item_only():
    if not streamlit_available():
        print("SKIP test_the_dock_shows_the_page_name_inside_the_highlight_for_the_active_item_only: streamlit is not installed")
        return
    from streamlit.testing.v1 import AppTest
    from streamlit.util import calc_hash
    import re
    src = open("app/streamlit_app.py", encoding="utf-8").read()
    widths = dict(re.findall(r'"([A-Za-z ]+)": (\d+)', re.search(r"DOCK_W = \{(.*?)\}", src).group(1)))
    assert set(widths) == {"Overview", "Data", "Trends", "The gap", "Sentences", "Evidence", "Ask"}
    assert 'padding: 0 14px 0 12px; gap: 8px' in src and "font-size: 13px; line-height: 18px; font-weight: 600" in src
    saved = _without_keys()
    try:
        at = AppTest.from_file(APP_PATH, default_timeout=60).run()
        for name, path in (("Overview", ""), ("Data", "data"), ("The gap", "the-gap"), ("Ask", "ask")):
            at._page_hash = calc_hash(path)
            at.run()
            text = " ".join(m.value for m in at.markdown)
            assert f"--hw: {widths[name]}px" in text, name                                  # the highlight is as wide as the active item with its name
            on = [p for p in at.get("page_link") if p.proto.icon.startswith(":material/") and p.proto.label == name]
            assert len(on) == 1
        at._page_hash = calc_hash("the-test")
        at.run()
        assert "--hw: 48px" in " ".join(m.value for m in at.markdown)                       # a page that is not in the dock: no wide highlight
    finally:
        _restore(saved)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
