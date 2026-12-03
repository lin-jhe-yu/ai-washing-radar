"""Context cards for the optional Ask page: loader and checks. No Streamlit import.

The cards are typed once in docs/qa/fact_cards.json; tests/test_fact_cards.py checks each card against its source file. model_view() is the
only form of a card that a model sees: it never contains the recipe, the expected value, the source check strings, v or short.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS_PATH = os.path.join(ROOT, "docs", "qa", "fact_cards.json")
ACTIONS = ["explain", "insight", "limits", "verify"]
PAGE_NAMES = ["Home", "Data", "Trends", "The gap", "The test", "Sentences", "Q&A"]
MAX_SELECTED = 6
MODEL_FIELDS = ("title", "value", "status", "source", "caveats", "explain")


def load_cards(path=CARDS_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def page_names(path=CARDS_PATH):
    return [p["name"] for p in load_cards(path)["pages"]]


def _page_id(page, doc):
    for p in doc["pages"]:
        if page in (p["id"], p["name"]):
            return p["id"]
    return None


def cards_for_page(page, path=CARDS_PATH):
    """The cards of one page (the page id or the page name)."""
    doc = load_cards(path)
    pid = _page_id(page, doc)
    return [c for c in doc["cards"] if c["page"] == pid] if pid else []


def get(ids, path=CARDS_PATH):
    """The cards for the ids, in the order given; unknown ids are skipped (validate_selection reports them)."""
    by_id = {c["id"]: c for c in load_cards(path)["cards"]}
    return [by_id[i] for i in ids if i in by_id]


def validate_selection(ids, path=CARDS_PATH):
    """None when the selection is allowed, else a short error text: known ids, no duplicates, at most 6."""
    if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
        return "the selection must be a list of card ids"
    if len(ids) > MAX_SELECTED:
        return f"at most {MAX_SELECTED} cards can be selected"
    if len(set(ids)) != len(ids):
        return "a card is selected twice"
    known = {c["id"] for c in load_cards(path)["cards"]}
    if any(i not in known for i in ids):
        return "unknown card id"
    return None


def model_view(card):
    """Only title, value, status, source, caveats and explain."""
    view = {k: card[k] for k in MODEL_FIELDS}
    view["caveats"] = list(card["caveats"])
    return view
