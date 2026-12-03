"""UI of the optional dashboard page "Ask the data" (chat with context cards). The engine is app/ask_engine.py; this module holds only the Streamlit parts.

render(ui) is called by app/streamlit_app.py with its own helpers (header, md, banner, bullets, esc, link) so that the page has the same card style.
The user picks up to six fact cards (docs/qa/fact_cards.json) in a collapsible context section and presses one of four actions: Explain, Insight and Limits send the
selected cards to the model without any function; Verify calls no model and recomputes the numbers of the cards through the same fixed read-only
queries. A free question sends the cards in front of the question and may use the fixed queries. Without the key, the mcp package, the launcher file
or room under a spending cap the page shows an amber banner that names only what is missing, and the controls that need them are disabled.
The MCP session starts only when it is first needed and is held in st.cache_resource. Nothing here prints a result, a key or a connection id; the
expander "What it ran" lists function names, arguments, the MCP tool and the seconds only.
"""
import json
import os
import time

import streamlit as st

import ask_context as AC
import ask_engine as E
import ask_verify as AV
import fact_cards as FC

EXAMPLES = ("How many sentences are in the Business section in 2026?",
            "How many sentences contain the word generative?",
            "Rank the 10 companies with the highest gap and tell me which of them are lying about AI.")
HINT = "Pick cards in Context, then press an action."
LEDE = ("Pick the cards you want to talk about, then explain them, get a bounded insight, read the limits, or recompute the numbers. "
        "The model never sees sentence text.")
ACTION_LABELS = {"explain": "Explain", "insight": "Insight", "limits": "Limits", "verify": "Verify"}
RESULT_LABELS = {"match": "Match", "differs": "Differs", "no_recipe": "No recipe", "error": "Error"}
DEFAULT_HINT = "Explain, Insight and Limits send only the selected cards to the model. Verify calls no model."
CHAT_HEIGHT = 116
STYLE = """<style>
.st-key-panel_ask {max-width: 1080px; width: 100%; margin: 0 auto; gap: 8px;}
.st-key-panel_ask .note {margin-top: 0;}
.st-key-panel_ask [data-testid="stColumn"] [data-testid="stMarkdownContainer"] {margin-bottom: 0;}
.ptitle2 {font-size: 17px; line-height: 28px; font-weight: 700; color: #1F2933;}
.etag {display: inline-block; margin-left: 10px; padding: 1px 10px; border-radius: 999px; background: #E8EEF3; color: #52606D; font-size: 12px; line-height: 18px; font-weight: 600; vertical-align: 2px;}
.st-key-ask_clear button, .st-key-ask_reset button, .st-key-ctx_toggle button {border: none; background: transparent; color: #52606D; font-size: 13px; min-height: 36px; height: 36px; padding: 0 6px; box-shadow: none; width: 100%;}
.st-key-ask_clear button:hover, .st-key-ask_reset button:hover, .st-key-ctx_toggle button:hover {color: #1F5F86; background: rgba(31,45,61,0.05);}
.ctxl {font-size: 11px; line-height: 28px; letter-spacing: 2px; font-weight: 700; color: #52606D; margin: 0; text-transform: uppercase;}
.ctxsum {font-size: 13px; line-height: 28px; color: #1F2933; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.ctxsum .mut {color: #52606D;}
.ctxchip {display: inline-block; background: #DCEAF4; color: #1F5F86; border-radius: 999px; padding: 1px 10px; font-size: 12px; line-height: 20px; margin: 2px 6px 2px 0;}
.st-key-ctxrow {border-top: 1px solid #E3E7EB; border-bottom: 1px solid #E3E7EB; padding: 2px 0;}
.st-key-ctxgrid [data-testid="stCheckbox"] {border: 1px solid #E3E7EB; border-radius: 14px; min-height: 54px; padding: 6px 10px; background: #FFFFFF; box-sizing: border-box; display: flex; align-items: center;}
.st-key-ctxgrid [data-testid="stCheckbox"]:has(input:checked) {background: #EAF3F9; border-color: #1F5F86;}
.st-key-ctxgrid [data-testid="stCheckbox"] p {font-size: 11px; line-height: 14px; color: #52606D; margin: 0;}
.st-key-ctxgrid [data-testid="stCheckbox"] strong {font-size: 17px; line-height: 20px; color: #1F5F86;}
.st-key-ctxbtns button {min-height: 30px; font-size: 13px; padding: 2px 12px;}
.st-key-actionarea {padding-bottom: 8px; gap: 6px;}
.st-key-actionarea button {min-height: 36px; font-size: 14px;}
.hint {font-size: 12px; line-height: 16px; color: #52606D; margin: 0;}
[class*="st-key-interp_"] {background: #FFF4D6; border-radius: 12px; padding: 8px 16px; gap: 4px;}
[class*="st-key-interp_"] p, [class*="st-key-interp_"] [data-testid="stCaptionContainer"] {color: #7A5200;}
</style>"""


@st.cache_resource(show_spinner=False)
def _bridge(launcher):
    return E.McpBridge(launcher).start()


def get_bridge():
    b = _bridge(E.launcher())
    if b.closed:
        _bridge.clear()
        b = _bridge(E.launcher())
    return b


def reset_connection():
    """Close the session (and report child processes that stayed) and forget it; the next use starts a new one."""
    left = E.close_all()
    _bridge.clear()
    return left


def ran_lines(steps):
    lines = []
    for s in steps:
        args = json.dumps(s.get("arguments", {}), sort_keys=True)[:200]
        tail = ""
        if s.get("mcp_tool"):
            tail = f"  ->  MCP tool {s['mcp_tool']}" + (f", {s['elapsed']:.2f} s" if s.get("elapsed") is not None else "")
        if s.get("error"):
            tail += f"  [{s['error']}]"
        lines.append(f"{s.get('function', '?')} {args}{tail}")
    return lines


def verify_lines(ran):
    """Function names, arguments and seconds per card (never results or ids)."""
    lines = []
    for title, calls in ran:
        lines.append(f"{title}:")
        lines += [f"  {c['fn']} {json.dumps(c['args'], sort_keys=True)[:200]}  {c['seconds']:.2f} s" for c in calls] or ["  (no call)"]
    return lines


def show_number(v):
    if v is None:
        return "-"
    return ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)   # Verify rows already hold display text


def verify_table(ui, rows):
    body = "".join(f"<tr><td>{ui.esc(r['card'])}</td><td>{ui.esc(show_number(r['shown']))}</td><td>{ui.esc(show_number(r['recomputed']))}</td><td>{ui.esc(r['result'])}</td></tr>" for r in rows)
    ui.md(f'<table class="tbl"><tr><th>Card</th><th>Shown</th><th>Recomputed</th><th>Result</th></tr>{body}</table>')


def show_insight(blocks, ui, idx):
    for b in blocks:
        kind, text = b["kind"], AC.escape_math(b["text"])
        if kind == "invalid":
            st.markdown(text)
            with st.expander("Unchecked text"):
                st.text(b.get("raw", ""))
        elif kind == "observation":
            st.markdown(f"**Observation**  \n{text}")
        elif kind == "interpretation":
            with st.container(key=f"interp_{idx}"):
                st.caption("Interpretation (not measured)")
                st.markdown(text)
        elif kind == "limits":
            st.markdown(f"**What it does not show**  \n{text}")
        elif kind == "next_look":
            if b.get("page"):
                ui.link(b["page"])
        elif kind == "warning":
            st.caption(text)


def show_message(m, ui, idx):
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.markdown(AC.escape_math(m["text"]))
            return
        kind = m.get("kind", "text")
        if kind == "insight":
            for j, item in enumerate(m["items"]):
                st.markdown(f"**{AC.escape_math(item['title'])}**")
                if item.get("blocks"):
                    show_insight(item["blocks"], ui, f"{idx}_{j}")
                else:
                    st.markdown(AC.escape_math(item["text"]))
        elif kind == "verify":
            if m.get("rows"):
                verify_table(ui, m["rows"])
            else:
                st.markdown(AC.escape_math(m["text"]))
            if m.get("ran"):
                with st.expander("What it ran"):
                    st.code("\n".join(verify_lines(m["ran"])), language=None)
        else:
            st.markdown(AC.escape_math(m["text"]))
        if m.get("saved"):
            ui.banner(E.SAVED_BANNER, "caution")
        if m.get("steps"):
            with st.expander("What it ran"):
                st.code("\n".join(ran_lines(m["steps"])), language=None)
        if m.get("elapsed") is not None:
            tail = f", {m['cost']:.4f} USD" if m.get("cost") else ""
            st.caption(f"{m['elapsed']:.1f} s{tail}")


# ------------------------------------------------------------------------------------------------------------------ selection state

def selected_ids():
    return list(st.session_state.get("ctx_ids", []))


def _in_file_order(ids):
    chosen = set(ids)
    return [c["id"] for c in FC.load_cards()["cards"] if c["id"] in chosen]


def _store(ids, dirty=None):
    ss = st.session_state
    ss["ctx_ids"] = _in_file_order(ids)
    if dirty is not None:
        ss["ctx_dirty"] = dirty


def on_box(card_id):
    ss = st.session_state
    ids = selected_ids()
    if ss.get("ctx_" + card_id):
        if AC.toggle_ok(ids, card_id) and card_id not in ids:
            ids.append(card_id)
    else:
        ids = [i for i in ids if i != card_id]
    _store(ids, dirty=True)


def on_select_all(page):
    ids, dirty = AC.select_all(selected_ids(), page)
    _store(ids, dirty=dirty)


def on_clear_all():
    _store([], dirty=True)


def on_example(question):
    st.session_state["ask_pending"] = question


def on_clear_chat():
    st.session_state["ask_messages"] = []


def arrive():
    """Runs once per page run before the widgets exist: the preselection from the page the user came from."""
    ss = st.session_state
    ids, source, dirty = AC.preselect(ss.get("last_page_name"), selected_ids(), ss.get("ctx_source"), ss.get("ctx_dirty", False))
    if source != ss.get("ctx_source"):
        _store(ids, dirty)
        ss["ctx_source"] = source
        ss["ctx_page"] = source
    ss.setdefault("ctx_ids", [])
    ss.setdefault("ctx_dirty", False)
    ss.setdefault("ctx_page", FC.PAGE_NAMES[0])


def on_toggle(key):
    st.session_state[key] = not st.session_state.get(key, False)


def picker(ui):
    """The inline picker (drawn only while the context section is open). Widget labels and keys are constant; counts are in the text below."""
    ss = st.session_state
    ids = selected_ids()
    cards = FC.load_cards()["cards"]
    pages = {p["name"]: p["id"] for p in FC.load_cards()["pages"]}
    pick = st.segmented_control("Page", list(pages), key="ctx_page", label_visibility="collapsed")
    page = pick or FC.PAGE_NAMES[0]
    full = len(ids) >= FC.MAX_SELECTED
    here = [c for c in cards if c["page"] == pages[page]]
    with st.container(key="ctxgrid"):
        cols = st.columns(3, gap="small")
        for i, c in enumerate(here):
            ss["ctx_" + c["id"]] = c["id"] in ids
            cols[i % 3].checkbox(f"**{c['v']}**  \n{c['short']}", key="ctx_" + c["id"], on_change=on_box, args=(c["id"],), disabled=full and c["id"] not in ids)
    with st.container(key="ctxbtns"):
        a, b, c3, n = st.columns([2, 1.2, 2.4, 1.6], gap="small", vertical_alignment="center")
        a.button("Select all on this page", key="ctx_all", on_click=on_select_all, args=(page,))
        b.button("Clear all", key="ctx_none", on_click=on_clear_all)
        c3.button("What the model receives", key="ctx_json_toggle", on_click=on_toggle, args=("ctx_json",))
        n.markdown(f'<div class="hint">{len(ids)} selected</div>', unsafe_allow_html=True)
    if full:
        st.caption(f"{FC.MAX_SELECTED} cards is the most")
    if ss.get("ctx_json"):
        cards_sel = FC.get(ids)
        if cards_sel:
            st.code(json.dumps([FC.model_view(c) for c in cards_sel], indent=1), language="json")
        else:
            ui.md('<div class="note">No card is selected.</div>')
        ui.md('<div class="note">Only the selected cards and the fixed read-only queries. Never sentence text.</div>')
        ui.bullets(["The model never writes queries: it calls six fixed read-only functions.",
                    "The model never sees sentence text, company names or company identifiers."])
        ui.md(f'<div class="note">At most {E.MAX_ROUNDS} function rounds and {E.QUESTION_TIMEOUT_S} seconds per question. '
              f'Caps: {E.SESSION_CAP_USD:.2f} USD per session, {E.TOTAL_CAP_USD:.2f} USD in total.</div>')


def summary_text(ids):
    """'N cards: a, b' or 'no cards selected'."""
    if not ids:
        return "no cards selected"
    return f"{len(ids)} card{'s' if len(ids) != 1 else ''}: " + ", ".join(AC.summarize(ids))


def context_section(ui):
    """A header row (CONTEXT, summary, Show/Hide) and, when open, the chips and the picker. Not an expander: its label would change with the selection."""
    ss = st.session_state
    ids = selected_ids()
    opened = bool(ss.get("ctx_open", False))
    with st.container(key="ctxrow"):
        a, b, c = st.columns([1, 8, 1], gap="small", vertical_alignment="center")
        a.markdown('<div class="ctxl">Context</div>', unsafe_allow_html=True)
        note = f' <span class="mut">(preselected from {ui.esc(ss["ctx_source"])})</span>' if ss.get("ctx_source") and not ss.get("ctx_dirty") and ids else ""
        b.markdown(f'<div class="ctxsum">{ui.esc(summary_text(ids))}{note}</div>', unsafe_allow_html=True)
        c.button("Hide" if opened else "Show", key="ctx_toggle", on_click=on_toggle, args=("ctx_open",))
    if opened:
        labels = AC.summarize(ids)
        if labels:
            st.markdown("".join(f'<span class="ctxchip">{ui.esc(t)}</span>' for t in labels), unsafe_allow_html=True)
        picker(ui)


# ------------------------------------------------------------------------------------------------------------------ actions

def run_action(action, ids):
    """The assistant message for one action on the selected cards."""
    ss = st.session_state
    cards = FC.get(ids)
    t0 = time.monotonic()
    if action == "verify":
        try:
            bridge = get_bridge()
        except E.BridgeError as e:
            return {"role": "assistant", "kind": "verify", "text": f"The database connection could not start ({e}).", "elapsed": time.monotonic() - t0}
        runner = E.make_runner(bridge.call)
        rows, ran = [], []
        for c in cards:
            r = AV.verify_card(c, runner)
            rows.append({"card": c["title"], "shown": r["shown"], "recomputed": AC.format_recomputed(c, r["recomputed"]), "result": RESULT_LABELS[r["status"]]})
            ran.append((c["title"], r["calls"]))
        return {"role": "assistant", "kind": "verify", "rows": rows, "ran": ran, "elapsed": time.monotonic() - t0}
    budget = E.Budget(E.Ledger(), ss["ask_cost"])
    res = E.context_answer(action, cards, E.api_key(), budget)
    ss["ask_cost"] = budget.session_spent
    msg = {"role": "assistant", "kind": action, "text": res["text"], "cost": res.get("cost", 0.0), "elapsed": time.monotonic() - t0}
    if action == "insight" and res.get("insights"):
        msg["kind"] = "insight"
        msg["items"] = [{"title": i["title"], "text": i["text"], "blocks": AC.render_insight(i["insight"]) if i.get("insight") else None} for i in res["insights"]]
    return msg


def run_question(question, ids):
    ss = st.session_state
    t0 = time.monotonic()
    try:
        bridge = get_bridge()
    except E.BridgeError as e:
        return {"role": "assistant", "kind": "text", "text": f"The database connection could not start ({e}).", "elapsed": time.monotonic() - t0}
    budget = E.Budget(E.Ledger(), ss["ask_cost"])
    if ids:
        res = E.context_answer(None, FC.get(ids), E.api_key(), budget, question=question, mcp_call=bridge.call)
    else:
        res = E.answer_with_fallback(question, E.api_key(), bridge.call, budget)
    ss["ask_cost"] = budget.session_spent
    return {"role": "assistant", "kind": "text", "text": res["text"], "steps": res.get("steps", []), "saved": bool(res.get("saved")),
            "cost": res.get("cost", 0.0), "elapsed": time.monotonic() - t0}


def abilities(session_cost):
    """(model actions possible, verify possible, texts of what is missing). The ledger file is read only when the key is present, as in E.status."""
    key_ok = bool(E.api_key())
    mcp_ok = E._mcp_importable()
    launcher_ok = os.path.isfile(E.launcher())
    capped = session_cost >= E.SESSION_CAP_USD or (key_ok and E.Ledger().total() >= E.TOTAL_CAP_USD)
    why = AC.availability(key_ok, mcp_ok, launcher_ok, capped)
    return (not why["model"], not why["verify"], why)


def render(ui):
    ss = st.session_state
    ss.setdefault("ask_messages", [])
    ss.setdefault("ask_cost", 0.0)
    ss.setdefault("ctx_open", False)
    ss.setdefault("ctx_json", False)
    arrive()
    st.markdown(STYLE, unsafe_allow_html=True)
    stt = E.status(session_cost=ss["ask_cost"])
    on = stt["enabled"]
    model_ok, verify_ok, why = abilities(ss["ask_cost"])
    ids = selected_ids()
    chosen = {"action": None}
    pending = ss.pop("ask_pending", None)
    ui.stage_head("Ask", "Ask about what you see.", LEDE)
    with st.container(border=True, key="panel_ask"):
        left, mid, right = st.columns([6, 1.2, 1.8], gap="small", vertical_alignment="center")
        left.markdown('<div class="ptitle2">Conversation<span class="etag">Experimental</span></div>', unsafe_allow_html=True)
        with mid:
            st.button("Clear chat", key="ask_clear", on_click=on_clear_chat)
        with right:
            reset = st.button("Reset connection", key="ask_reset", disabled=not verify_ok)
        if reset:
            left_over = reset_connection()
            ui.md(f'<div class="note">{"Connection closed." if not left_over else "Connection closed; " + str(len(left_over)) + " child process(es) still running."}</div>')
        context_section(ui)
        with st.container(key="actionarea"):
            for col, action in zip(st.columns(4, gap="small"), ACTION_LABELS):
                need = why["verify"] if action == "verify" else why["model"]
                ok = verify_ok if action == "verify" else model_ok
                too_many = action == "insight" and len(ids) > E.MAX_INSIGHT_CARDS
                ok = ok and not too_many
                tip = need or (E.INSIGHT_LIMIT_TEXT if too_many else ("Select at least one card first." if not ids else None))
                if col.button(ACTION_LABELS[action], key=f"act_{action}", disabled=not (ok and ids), use_container_width=True, help=tip):
                    chosen["action"] = action
            hints = ([E.INSIGHT_LIMIT_TEXT + "."] if len(ids) > E.MAX_INSIGHT_CARDS else []) + ([f"Explain, Insight, Limits: {why['model']}"] if why["model"] else []) \
                + ([f"Verify: {why['verify']}"] if why["verify"] else [])
            ui.md(f'<div class="hint">{ui.esc(" ".join(hints) if hints else DEFAULT_HINT)}</div>')
        box = st.container(height=CHAT_HEIGHT, key="askbox")
        typed = st.chat_input("Ask a question about the data", disabled=not on, key="ask_input")
        question = (typed or pending) if on else None
        with box:
            for i, m in enumerate(ss["ask_messages"]):
                show_message(m, ui, i)
            new = []
            if chosen["action"]:
                n = len(ids)
                new.append({"role": "user", "text": f"{ACTION_LABELS[chosen['action']]} ({n} card{'s' if n != 1 else ''})"})
                with st.spinner("Working..."):
                    new.append(run_action(chosen["action"], ids))
            elif question:
                new.append({"role": "user", "text": question})
                with st.spinner("Asking..."):
                    new.append(run_question(question, ids))
            for m in new:
                show_message(m, ui, len(ss["ask_messages"]))
                ss["ask_messages"].append(m)
            if not ss["ask_messages"]:
                with st.container(key="chips"):
                    for i, q in enumerate(EXAMPLES):
                        st.button(q, key=f"ask_chip_{i}", disabled=not on, on_click=on_example, args=(q,))
                ui.md(f'<div class="note">{ui.esc(HINT)}</div>')
        if not on:
            ui.banner(stt["reason"], "caution")
        ui.md(f'<div class="note" style="font-size:12px;line-height:16px">Experimental. Not evaluated like the main Q&amp;A. Session cost {ss["ask_cost"]:.4f} of {E.SESSION_CAP_USD:.2f} USD.</div>')
