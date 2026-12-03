"""Tests for docs/qa/fact_cards.json and app/fact_cards.py: schema, sources, recipes, model view. No network, no model.
Run from the repo root: python tests/test_fact_cards.py (or pytest)."""
import json
import os
import re
import sys

sys.path.insert(0, "app")
import ask_engine as E
import fact_cards as FC

DOC = FC.load_cards()
CARDS = DOC["cards"]
FIELDS = {"id", "page", "short", "v", "title", "value", "status", "source", "source_check", "recipe", "caveats", "explain"}
EXPECTED_IDS = ["sentences_total", "main_population", "ai_per_10k", "rd_coverage", "rd_ratio", "concrete_share", "rho", "p0_2024", "odds_ratio", "business_2026",
                "generative", "qa_run2", "ask_twice"]


def test_schema_ids_and_pages():
    assert [p["id"] for p in DOC["pages"]] == ["home", "data", "trends", "gap", "sent", "qa"]
    assert [p["name"] for p in DOC["pages"]] == ["Overview", "Data", "Trends", "The gap", "Sentences", "Evidence"] == FC.PAGE_NAMES == FC.page_names()
    assert [c["id"] for c in CARDS] == EXPECTED_IDS and len({c["id"] for c in CARDS}) == 13
    page_ids = {p["id"] for p in DOC["pages"]}
    for c in CARDS:
        assert set(c) == FIELDS, c["id"]
        assert c["page"] in page_ids and c["status"] == "M"
        for k in ("id", "short", "v", "title", "value", "source", "explain"):
            assert isinstance(c[k], str) and c[k].strip(), (c["id"], k)
        assert isinstance(c["caveats"], list) and c["caveats"] and all(isinstance(x, str) and x for x in c["caveats"])
        assert isinstance(c["source_check"], list) and c["source_check"] and all(isinstance(x, str) and x for x in c["source_check"])
    assert [c["id"] for c in FC.cards_for_page("home")] == ["sentences_total", "main_population"]
    assert [c["id"] for c in FC.cards_for_page("Evidence")] == ["qa_run2", "ask_twice"] and FC.cards_for_page("nowhere") == []
    assert [c["id"] for c in FC.cards_for_page("The gap")] == ["rho", "p0_2024", "odds_ratio"] and FC.cards_for_page("The test") == []        # the odds ratio card moved to The gap
    assert [c["id"] for c in FC.get(["rho", "nope", "p0_2024"])] == ["rho", "p0_2024"]


def test_every_source_file_exists_and_contains_every_check_string():
    for c in CARDS:
        assert os.path.isfile(c["source"]), (c["id"], c["source"])
        text = open(c["source"], encoding="utf-8").read()
        for s in c["source_check"]:
            assert s in text, (c["id"], s)


def test_recipes_use_only_the_six_functions_with_valid_arguments():
    with_recipe = []
    for c in CARDS:
        r = c["recipe"]
        if r is None:
            continue
        with_recipe.append(c["id"])
        assert r["kind"] in ("call", "share") and isinstance(r["decimals"], int)
        if r["kind"] == "call":
            assert r["fn"] in E.SPECS
            clean, err = E.validate(r["fn"], r["args"])
            assert err is None and clean == r["args"], (c["id"], err)
            assert isinstance(r["expect"], (int, float))
        else:
            assert r["years"] == [2022, 2026] and r["sections"] == ["Business", "MD&A"] and r["expect"] == [57.0, 48.4]
            for y in r["years"]:
                for sec in r["sections"]:
                    assert E.validate("group_sentences", {"by": "final_label", "year": y, "section": sec})[1] is None
    assert with_recipe == ["sentences_total", "main_population", "concrete_share", "p0_2024", "business_2026", "generative"]


def test_selection_rules_and_the_model_view():
    ids = EXPECTED_IDS
    assert FC.validate_selection(ids[:6]) is None and FC.validate_selection([]) is None
    assert "at most 6" in FC.validate_selection(ids[:7])
    assert FC.validate_selection(["rho", "rho"]) == "a card is selected twice"
    assert FC.validate_selection(["rho", "zzz"]) == "unknown card id" and FC.validate_selection("rho") is not None
    for c in CARDS:
        v = FC.model_view(c)
        assert list(v) == ["title", "value", "status", "source", "caveats", "explain"]
        text = json.dumps(v)
        for hidden in ("recipe", "expect", "source_check", '"v"', '"short"'):
            assert hidden not in text
    assert FC.ACTIONS == ["explain", "insight", "limits", "verify"] and FC.MAX_SELECTED == 6


def test_no_card_text_names_a_company_or_a_cik():
    text = json.dumps([{k: v for k, v in c.items() if k not in ("source", "source_check", "recipe")} for c in CARDS])
    assert not re.search(r"\b(Inc|Corp|Corporation|Ltd|LLC|Co\.)\b", text) and not re.search(r"\bcik\b", text, re.I) and not re.search(r"\b\d{10}\b", text)
    for name in ("Apple", "Microsoft", "Google", "Nvidia", "Tesla", "Amazon", "Meta ", "IBM"):
        assert name not in text, name


def test_the_module_has_no_streamlit_import_and_is_ascii():
    for f in ("app/fact_cards.py", "app/ask_verify.py", "docs/qa/fact_cards.json"):
        src = open(f, encoding="utf-8").read()
        assert src.isascii() and "streamlit" not in src, f


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
