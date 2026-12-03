"""Tests for app/ask_context.py: pure helpers, no Streamlit, no network, no model.
Run from the repo root: python tests/test_ask_context.py (or pytest)."""
import re
import sys

sys.path.insert(0, "app")
import ask_context as AC
import ask_engine as E
import fact_cards as FC


def ids_of(page):
    return [c["id"] for c in FC.cards_for_page(page)]


def test_page_map_has_the_six_card_pages_and_nothing_else():
    assert AC.PAGE_TO_CARDS == {"Overview": "home", "Data": "data", "Trends": "trends", "The gap": "gap", "Sentences": "sent", "Evidence": "qa"}
    assert list(AC.PAGE_TO_CARDS) == FC.PAGE_NAMES
    assert "Gap and events" not in AC.PAGE_TO_CARDS and "Ask" not in AC.PAGE_TO_CARDS and "The test" not in AC.PAGE_TO_CARDS and "Home" not in AC.PAGE_TO_CARDS


def test_preselect_from_overview_gives_the_two_overview_cards():
    ids, source, dirty = AC.preselect("Overview", [], None, False)
    assert ids == ["sentences_total", "main_population"] and source == "Overview" and dirty is False
    assert ids == ids_of("Overview")


def test_preselect_from_pages_without_cards_changes_nothing():
    for page in ("Gap and events", "Ask", None, "Nowhere"):
        assert AC.preselect(page, ["rho"], "Overview", True) == (["rho"], "Overview", True)
        assert AC.preselect(page, ["rho"], None, False) == (["rho"], None, False)


def test_a_changed_selection_blocks_preselect_and_the_same_source_does_not_reselect():
    assert AC.preselect("Data", ["rho"], "Overview", True) == (["rho"], "Overview", True)
    assert AC.preselect("Data", ["rho"], "Data", False) == (["rho"], "Data", False)
    ids, source, dirty = AC.preselect("Data", ["rho"], "Overview", False)          # a new source page replaces an untouched selection
    assert ids == ids_of("Data") and source == "Data" and dirty is False


def test_preselect_is_capped_at_six_in_the_order_of_the_file():
    for page in FC.PAGE_NAMES:
        assert len(AC.preselect(page, [], None, False)[0]) <= 6
    assert AC.page_card_ids("Data") == ids_of("Data")[:6]


def test_summarize_all_of_a_page_mixed_and_more_than_four():
    assert AC.summarize([]) == []
    assert AC.summarize(["sentences_total", "main_population"]) == ["Overview, all 2"]
    mixed = AC.summarize(["sentences_total", "rho"])
    assert mixed == ["AI sentences 145,414", "Rank correlation 0.087"]
    assert AC.summarize(["odds_ratio"]) == ["Odds ratio 1.05"] and AC.summarize(["concrete_share"]) == ["Concrete share 57.0 to 48.4%"]     # one-card pages
    both = AC.summarize(["sentences_total", "main_population", "rho"])
    assert both == ["Overview, all 2", "Rank correlation 0.087"]
    many = AC.summarize(ids_of("Data") + ids_of("Overview") + ["rho", "odds_ratio"])
    assert many[:4] == ["Overview, all 2", "Data, all 3", "Rank correlation 0.087", "Odds ratio 1.05"] and len(many) == 4
    six = AC.summarize(["sentences_total", "ai_per_10k", "rd_ratio", "concrete_share", "rho", "odds_ratio"])
    assert len(six) == 5 and six[-1] == "+2 more"


def test_select_all_sets_dirty_and_respects_the_cap():
    ids, dirty = AC.select_all([], "Data")
    assert ids == ids_of("Data") and dirty is True
    ids, dirty = AC.select_all(["sentences_total", "main_population", "rho", "p0_2024", "odds_ratio"], "Data")
    assert len(ids) == 6 and dirty is True and ids[:5] == ["sentences_total", "main_population", "rho", "p0_2024", "odds_ratio"]
    assert AC.select_all(["rho"], "The gap")[0] == ["rho", "p0_2024", "odds_ratio"]
    assert AC.preselect("Overview", ids, "Data", dirty)[0] == ids                    # dirty blocks the next preselect


def test_toggle_ok_at_five_and_six():
    five = ["sentences_total", "main_population", "ai_per_10k", "rd_coverage", "rd_ratio"]
    assert AC.toggle_ok(five, "rho") is True
    six = five + ["rho"]
    assert AC.toggle_ok(six, "odds_ratio") is False
    assert AC.toggle_ok(six, "rho") is True            # a card that is already in stays allowed
    assert AC.toggle_ok([], "rho") is True


GOOD = {"status": "ok", "observation": "There are 145,414 AI sentences.", "interpretation": "That is a count of sentences.", "limits": "It does not show quality.",
        "next_look": "Data", "warnings": []}


def test_render_insight_ok_has_four_blocks_and_marks_the_interpretation():
    blocks = AC.render_insight(GOOD)
    assert [b["kind"] for b in blocks] == ["observation", "interpretation", "limits", "next_look"]
    interp = blocks[1]
    assert interp["not_measured"] is True and interp["withheld"] is False and interp["text"] == GOOD["interpretation"]
    assert blocks[3]["page"] == "Data"
    assert all(b["withheld"] is False for b in blocks)


def test_render_insight_next_look_with_a_wrong_name_has_no_page():
    assert AC.render_insight(dict(GOOD, next_look="none"))[3]["page"] is None
    assert AC.render_insight(dict(GOOD, next_look="evidence."))[3]["page"] == "Evidence"
    assert AC.render_insight(dict(GOOD, next_look="the test."))[3]["page"] is None             # an old page name is not a dock page


def test_render_insight_withheld_interpretation_and_observation_and_warnings():
    g = dict(GOOD, interpretation=E.WITHHELD_INTERPRETATION, warnings=["the interpretation contained a word that states a cause"])
    blocks = AC.render_insight(g)
    assert blocks[1]["withheld"] is True and blocks[1]["kind"] == "interpretation" and blocks[1]["not_measured"] is True
    assert blocks[-1]["kind"] == "warning" and blocks[-1]["text"].startswith("Guard: ")
    g = dict(GOOD, observation=E.WITHHELD_OBSERVATION, warnings=["a", "b"])
    blocks = AC.render_insight(g)
    assert blocks[0]["withheld"] is True and blocks[-1]["text"] == "Guard: a; b"


def test_render_insight_invalid_has_one_block_and_the_raw_text_only_in_raw():
    raw = "free text that ignored the format $5"
    blocks = AC.render_insight({"status": "invalid", "observation": "", "interpretation": "", "limits": "", "next_look": "", "warnings": ["a labeled section is missing"], "raw": raw})
    assert len(blocks) == 1 and blocks[0]["kind"] == "invalid" and blocks[0]["text"] == "The answer did not follow the four-section format."
    assert blocks[0]["raw"] == raw
    assert raw not in str({k: v for k, v in blocks[0].items() if k != "raw"})


def test_escape_math():
    assert AC.escape_math("cost $5 and $6") == "cost \\$5 and \\$6"
    assert AC.escape_math("no dollar") == "no dollar"
    assert AC.escape_math("already \\$5") == "already \\$5"
    assert AC.escape_math("$a") == "\\$a" and AC.escape_math("a$") == "a\\$"
    assert AC.escape_math("$$") == "\\$\\$"
    assert AC.escape_math(AC.escape_math("$5 $6")) == "\\$5 \\$6"
    assert AC.escape_math("") == "" and AC.escape_math(None) == "None"


def test_format_recomputed_is_display_only():
    assert AC.format_recomputed({}, 145414) == "145,414" and AC.format_recomputed({}, 3622) == "3,622" and AC.format_recomputed({}, 7) == "7"
    assert AC.format_recomputed({}, [57.03, 48.43]) == "57.0% and 48.4%"
    assert AC.format_recomputed({}, 0.5675) == "0.5675" and AC.format_recomputed({}, None) == "-"


def test_availability_names_only_what_is_missing():
    ok = AC.availability(True, True, True, False)
    assert ok == {"model": "", "verify": ""}
    none = AC.availability(False, False, False, False)
    assert none["model"] == "Needs the API key variable." and none["verify"] == "Needs the Python package mcp and the launcher file."
    assert AC.availability(True, True, True, True)["model"] == "Needs room under the spending cap."
    assert AC.availability(True, False, True, False) == {"model": "", "verify": "Needs the Python package mcp."}


def test_the_module_is_ascii_and_has_no_streamlit_or_network_code():
    src = open("app/ask_context.py", encoding="utf-8").read()
    assert src.isascii() and not re.search(r"^\s*(import|from)\s+(streamlit|requests|urllib|socket|pymongo)", src, re.M)
    assert "environ" not in src


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
