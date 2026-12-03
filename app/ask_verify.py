"""Deterministic Verify for the context cards of the Ask page. No Streamlit import and no model.

verify_card(card, run_function) runs the recipe of a card through run_function(name, args), the same dispatch that a model function call goes through
(app/ask_engine.make_runner: validation, pipeline, MCP call, shaping), and compares the recomputed number with the card. It returns only the number
that was recomputed, never a result text, an id or connection text; an exception is reduced to its class name.
"""
import json
import time

NUMBER_KEYS = ("count", "n", "p0", "share")


def _rows(text):
    try:
        rows = json.loads(text).get("rows")
    except (ValueError, AttributeError, TypeError):
        raise ValueError("no rows")
    if not isinstance(rows, list):
        raise ValueError("no rows")
    return rows


def _number(text):
    """The one number of a shaped result: the first of count, n, p0 or share of the first row."""
    rows = _rows(text)
    for r in rows[:1]:
        for k in NUMBER_KEYS:
            if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool):
                return r[k]
    raise ValueError("no number")


def _by_label(text):
    out = {}
    for r in _rows(text):
        if isinstance(r.get("n"), (int, float)) and isinstance(r.get("_id"), str):
            out[r["_id"]] = r["n"]
    return out


def _timed(run_function, calls, name, args):
    t0 = time.monotonic()
    try:
        return run_function(name, dict(args))
    finally:
        calls.append({"fn": name, "args": dict(args), "seconds": round(time.monotonic() - t0, 2)})


def _same(a, b, decimals):
    if isinstance(a, list) or isinstance(b, list):
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(_same(x, y, decimals) for x, y in zip(a, b))
    if decimals:
        return round(float(a), decimals) == round(float(b), decimals)
    return a == b


def _round(v, decimals):
    if isinstance(v, list):
        return [_round(x, decimals) for x in v]
    return round(float(v), decimals) if decimals else int(v)


def recompute(recipe, run_function, calls):
    if recipe["kind"] == "call":
        return _number(_timed(run_function, calls, recipe["fn"], recipe["args"]))
    if recipe["kind"] == "share":
        shares = []
        for year in recipe["years"]:
            concrete = vague = 0
            for section in recipe["sections"]:
                counts = _by_label(_timed(run_function, calls, "group_sentences", {"by": "final_label", "year": year, "section": section}))
                concrete += counts.get("concrete", 0)
                vague += counts.get("vague", 0)
            if concrete + vague == 0:
                raise ValueError("empty")
            shares.append(100.0 * concrete / (concrete + vague))
        return shares
    raise ValueError("unknown recipe")


def verify_card(card, run_function):
    """{"id", "status": match | differs | no_recipe | error, "shown", "recomputed", "calls": [{"fn", "args", "seconds"}]}."""
    out = {"id": card["id"], "status": "no_recipe", "shown": card["value"], "recomputed": None, "calls": []}
    recipe = card.get("recipe")
    if not recipe:
        return out
    decimals = recipe.get("decimals", 0)
    try:
        value = recompute(recipe, run_function, out["calls"])
        out["recomputed"] = _round(value, decimals)
        out["status"] = "match" if _same(value, recipe["expect"], decimals) else "differs"
    except Exception as e:      # the class name only
        out["status"] = "error"
        out["recomputed"] = None
        out["error"] = type(e).__name__
    return out
