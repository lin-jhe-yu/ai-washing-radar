"""Pure helpers for the radar picker of the Ask page (probe stage). No Streamlit import and no network.

Geometry: unit coordinates, the outer ring has radius 1, angles run clockwise from the top. Six sectors of 60 degrees in the order of the pages of
docs/qa/fact_cards.json. Inside a sector the cards of a page sit at 50 percent of the arc for one card, at 20 and 80 percent for two and at 15, 50 and
85 percent for three. A card with a recipe sits on the inner ring (0.46), the others on the outer ring (0.80). Two cards of the same ring in one sector
are staggered by minus and plus 0.07.
"""
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS_PATH = os.path.join(ROOT, "docs", "qa", "fact_cards.json")
MAX_SELECTED = 6
INNER, OUTER = 0.46, 0.80
STAGGER = 0.07
RINGS = (0.36, 0.66, 1.0)
FRACTIONS = {1: [0.5], 2: [0.2, 0.8], 3: [0.15, 0.5, 0.85]}


def load(path=CARDS_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def polar(angle_deg, radius):
    """(x, y) of a point at an angle clockwise from the top."""
    a = math.radians(angle_deg)
    return radius * math.sin(a), radius * math.cos(a)


def positions(doc=None):
    """One dict per card in the order of the file: id, page_id, page, short, v, title, value, has_recipe, angle, radius, x, y."""
    doc = doc or load()
    out = []
    for si, page in enumerate(doc["pages"]):
        cards = [c for c in doc["cards"] if c["page"] == page["id"]]
        fr = FRACTIONS[len(cards)]
        rows = []
        for c, f in zip(cards, fr):
            has = c["recipe"] is not None
            rows.append({"id": c["id"], "page_id": page["id"], "page": page["name"], "short": c["short"], "v": c["v"], "title": c["title"], "value": c["value"],
                         "has_recipe": has, "angle": si * 60 + f * 60, "radius": INNER if has else OUTER})
        for ring in (INNER, OUTER):
            same = [r for r in rows if r["radius"] == ring]
            if len(same) == 2:
                same[0]["radius"] = round(ring - STAGGER, 4)
                same[1]["radius"] = round(ring + STAGGER, 4)
        for r in rows:
            r["x"], r["y"] = polar(r["angle"], r["radius"])
        out.extend(rows)
    return out


def page_label_positions(doc=None, radius=1.14):
    """The page name around the outer ring: id, name (uppercase), x, y at the middle of the sector."""
    doc = doc or load()
    res = []
    for si, page in enumerate(doc["pages"]):
        x, y = polar(si * 60 + 30, radius)
        res.append({"page_id": page["id"], "name": page["name"].upper(), "x": x, "y": y})
    return res


def sector_lines():
    """Six segments from the centre to the outer ring, at the sector borders."""
    res = []
    for i in range(6):
        x, y = polar(i * 60, 1.0)
        res.append({"x": 0.0, "y": 0.0, "x2": x, "y2": y})
    return res


def ring_points(radius, n=121):
    """Points of a circle for a line mark (closed)."""
    return [dict(zip(("x", "y"), polar(360.0 * i / (n - 1), radius)), ring=radius, i=i) for i in range(n)]


def toggle_card(selected, card_id, limit=MAX_SELECTED):
    """The list after a click on a dot: removed when selected, else added when there is room."""
    sel = list(selected)
    if card_id in sel:
        sel.remove(card_id)
    elif len(sel) < limit:
        sel.append(card_id)
    return sel


def toggle_sector(selected, page_card_ids, limit=MAX_SELECTED):
    """The list after a click on a page name: all cards of the page are removed when all are selected, else the missing ones are added up to the limit."""
    sel = list(selected)
    if page_card_ids and all(i in sel for i in page_card_ids):
        return [i for i in sel if i not in page_card_ids]
    for i in page_card_ids:
        if i not in sel and len(sel) < limit:
            sel.append(i)
    return sel


def apply_event(selected, selection, doc=None, limit=MAX_SELECTED):
    """Apply a Vega selection result {'dot': [{'card_id': ..}], 'name': [{'page_id': ..}]} to the list. Returns (list, changed)."""
    doc = doc or load()
    sel = list(selected)
    changed = False
    for row in (selection or {}).get("dot", []) or []:
        cid = row.get("card_id")
        if cid:
            sel = toggle_card(sel, cid, limit)
            changed = True
    for row in (selection or {}).get("name", []) or []:
        pid = row.get("page_id")
        ids = [c["id"] for c in doc["cards"] if c["page"] == pid]
        if ids:
            sel = toggle_sector(sel, ids, limit)
            changed = True
    return sel, changed


def fake_verify(selected, doc=None):
    """{card_id: 'match' | 'no_recipe'} for the selected cards (fake: a recipe means match)."""
    doc = doc or load()
    has = {c["id"]: c["recipe"] is not None for c in doc["cards"]}
    return {i: ("match" if has.get(i) else "no_recipe") for i in selected}


# badge look per Verify result: (symbol, circle fill, symbol colour); amber and blue only, no red or green
BADGE_STYLES = {"match": ("\u2713", "#FFFFFF", "#1F5F86"), "no_recipe": ("-", "#E3E7EB", "#52606D"),
                "differs": ("!", "#E9C46A", "#7A5200"), "error": ("?", "#E3E7EB", "#52606D")}
BADGE_OFFSET = 0.07


def badge_rows(badges, doc=None):
    """One row per card that has a known Verify result: x and y at the upper right of the dot, the result, the symbol and its colours."""
    pos = {p["id"]: p for p in positions(doc)}
    rows = []
    for cid, result in (badges or {}).items():
        if cid in pos and result in BADGE_STYLES:
            sym, fill, mark = BADGE_STYLES[result]
            rows.append({"card_id": cid, "x": pos[cid]["x"] + BADGE_OFFSET, "y": pos[cid]["y"] + BADGE_OFFSET, "result": result, "symbol": sym, "fill": fill, "mark": mark})
    return rows


def beam_rows(selected, doc=None):
    """One segment from the centre to every selected dot (and only to selected dots), in the order of the file."""
    chosen = set(selected)
    return [{"card_id": p["id"], "x0": 0.0, "y0": 0.0, "x": p["x"], "y": p["y"]} for p in positions(doc) if p["id"] in chosen]
