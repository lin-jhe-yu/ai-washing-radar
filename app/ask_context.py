"""Pure helpers for the context bar of the Ask page. No Streamlit import and no network.

The page keeps the selected card ids in session state; these functions decide the preselection, the labels of the context bar, the cap of six
cards, how a guarded Insight is split into display blocks, and how dollar signs are escaped before model text is shown.
"""
import re

import ask_engine as E
import fact_cards as FC

PAGE_TO_CARDS = {"Overview": "home", "Data": "data", "Trends": "trends", "The gap": "gap", "Sentences": "sent", "Evidence": "qa"}
MAX_LABELS = 4
INVALID_TEXT = "The answer did not follow the four-section format."
_UNESCAPED_DOLLAR = re.compile(r"(?<!\\)\$")


def _order():
    """All cards in the order of the file."""
    return FC.load_cards()["cards"]


def page_card_ids(page):
    """The ids of the cards of one page (page name or id), in the order of the file, at most MAX_SELECTED."""
    return [c["id"] for c in FC.cards_for_page(page)][:FC.MAX_SELECTED]


def preselect(last_page_name, current_ids, source_page, dirty):
    """(ids, source_page, dirty). The cards of the page the user came from are selected once per arrival, and only when the user has not changed the selection."""
    page = PAGE_TO_CARDS.get(last_page_name)
    if page is None or source_page == last_page_name or dirty:
        return list(current_ids), source_page, dirty
    return page_card_ids(page), last_page_name, False


def summarize(ids):
    """Labels for the context bar: 'Page name, all N' for a page with several cards that are all selected, else 'short v' per card; at most 4 labels, then '+N more'."""
    chosen = set(ids)
    cards = _order()
    labels, full = [], set()
    for p in FC.load_cards()["pages"]:
        page_cards = [c for c in cards if c["page"] == p["id"]]
        if page_cards and all(c["id"] in chosen for c in page_cards):
            full.add(p["id"])
            if len(page_cards) > 1:                  # a page with one card is shown as that card
                labels.append(f"{p['name']}, all {len(page_cards)}")
                continue
            full.discard(p["id"])
    for c in cards:
        if c["id"] in chosen and c["page"] not in full:
            labels.append(f"{c['short']} {c['v']}")
    if len(labels) > MAX_LABELS:
        return labels[:MAX_LABELS] + [f"+{len(labels) - MAX_LABELS} more"]
    return labels


def toggle_ok(ids, card_id):
    """False when adding the card would exceed the cap of six; a card that is already selected can always be kept."""
    return card_id in ids or len(ids) < FC.MAX_SELECTED


def select_all(ids, page):
    """(ids, dirty) after "Select all on this page": the page's cards are added up to the cap of six, and the selection counts as changed by the user."""
    ids = list(ids)
    for cid in page_card_ids(page):
        if cid not in ids and toggle_ok(ids, cid):
            ids.append(cid)
    return ids, True


def _page_name(text):
    name = str(text).strip().rstrip(".").strip().casefold()
    for n in FC.PAGE_NAMES:
        if n.casefold() == name:
            return n
    return None


def render_insight(guarded):
    """Display blocks for a guarded Insight. kind: observation, interpretation, limits, next_look, warning or invalid."""
    if guarded.get("status") != "ok":
        return [{"kind": "invalid", "text": INVALID_TEXT, "withheld": False, "raw": str(guarded.get("raw", ""))}]
    blocks = [{"kind": "observation", "text": guarded["observation"], "withheld": guarded["observation"] == E.WITHHELD_OBSERVATION},
              {"kind": "interpretation", "text": guarded["interpretation"], "withheld": guarded["interpretation"] == E.WITHHELD_INTERPRETATION, "not_measured": True},
              {"kind": "limits", "text": guarded["limits"], "withheld": False},
              {"kind": "next_look", "text": guarded["next_look"], "withheld": False, "page": _page_name(guarded["next_look"])}]
    if guarded.get("warnings"):
        blocks.append({"kind": "warning", "text": "Guard: " + "; ".join(guarded["warnings"]), "withheld": False})
    return blocks


def escape_math(text):
    """Every dollar sign that is not already escaped becomes a backslash and a dollar sign, so two of them never turn text into a formula."""
    return _UNESCAPED_DOLLAR.sub(lambda m: "\\$", str(text))


def format_recomputed(card, value):
    """Display text for a Verify number (display only; the comparison uses the stored value): thousands separators for counts, '57.0% and 48.4%' for a pair of shares."""
    if value is None:
        return "-"
    if isinstance(value, list):
        return " and ".join(f"{float(x):.1f}%" for x in value)
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:,}"
    return str(value)


def availability(key_ok, mcp_ok, launcher_ok, capped):
    """{'model': text or '', 'verify': text or ''}: what is missing for the model actions and for Verify (names only, never a value)."""
    model = []
    if not key_ok:
        model.append("the API key variable")
    if capped:
        model.append("room under the spending cap")
    verify = []
    if not mcp_ok:
        verify.append("the Python package mcp")
    if not launcher_ok:
        verify.append("the launcher file")
    return {"model": ("Needs " + " and ".join(model) + ".") if model else "", "verify": ("Needs " + " and ".join(verify) + ".") if verify else ""}
