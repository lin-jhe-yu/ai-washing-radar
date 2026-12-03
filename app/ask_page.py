"""UI of the optional dashboard page "Ask the data" (chat with context cards). The engine is app/ask_engine.py; this module holds only the Streamlit parts.

render(ui) is called by app/streamlit_app.py with its own helpers (header, md, banner, bullets, esc, link, stage_head).
The context is picked on a radar (app/charts.py radar_chart, positions in app/radar.py): six sectors, one per page of docs/qa/fact_cards.json, one dot per
fact card. A click on a dot toggles it, a click on a page name toggles its whole sector, at most six dots. The page keeps its own list of card ids in
session state (the single source of truth); the chart cannot be given a selection, so after every handled click the chart key changes.
Explain, Insight and Limits send the selected cards to the model without any function; Verify calls no model and recomputes the numbers of the cards through
the same fixed read-only queries (its result becomes a badge on each dot). A free question sends the cards in front of the question and may use the fixed
queries. Without the key, the mcp package, the launcher file or room under a spending cap the page shows an amber banner that names only what is missing, and
the controls that need them are disabled. The MCP session starts only when it is first needed and is held in st.cache_resource. Nothing here prints a result,
a key or a connection id; the expander "What it ran" lists function names, arguments, the MCP tool and the seconds only.
"""
import json
import os
import time

import streamlit as st

import ask_context as AC
import ask_engine as E
import ask_verify as AV
import charts as C
import fact_cards as FC
import radar as R

EXAMPLES = ("How many sentences are in the Business section in 2026?",
            "How many sentences contain the word generative?",
            "Rank the 10 companies with the highest gap and tell me which of them are lying about AI.")
LEDE = "Click a dot, or a page name for its whole sector, then press an action. The model never sees sentence text."
ACTION_LABELS = {"explain": "Explain", "insight": "Insight", "limits": "Limits", "verify": "Verify"}
RESULT_LABELS = {"match": "Match", "differs": "Differs", "no_recipe": "No recipe", "error": "Error"}
DEFAULT_HINT = "Explain, Insight and Limits send only the selected cards to the model. Verify calls no model."
EMPTY_CAPTION = "Click dots on the radar, then press an action. Or type a question."
LEGEND = "Sector = page. Inner ring: the number can be recomputed (Verify). Outer ring: recorded result. A dot is a card, never a company."
RADAR_SIZE = 400
FULL_TEXT = f"{R.MAX_SELECTED} dots is the most."
BUBBLES = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24' fill='none' stroke='%231F5F86' stroke-width='1.8' "
           "stroke-linecap='round' stroke-linejoin='round'><path d='M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z'/>"
           "<path d='M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1'/></svg>")
STYLE = """<style>
:root {--askh: 438px;}
[data-testid="stElementToolbar"] {display: none !important;}
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) .headline {font-size: 36px; line-height: 42px;}
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) .lede {font-size: 13px; line-height: 18px; color: #6B7783; margin-bottom: var(--sp-3);}
.st-key-askcols > [data-testid="stLayoutWrapper"]:has(.st-key-askleft) {flex: none; width: 460px;}
.st-key-askcols > [data-testid="stLayoutWrapper"]:has(.st-key-askright) {flex: none; width: 600px;}
.st-key-askcols {justify-content: center; align-items: flex-start; flex-wrap: nowrap; gap: 40px; max-width: 1180px; width: 100%; margin: 0 auto;}
.st-key-askleft {width: 460px !important; flex: none; height: var(--askh); align-items: center; gap: 6px;}
.st-key-askleft [data-testid="stElementContainer"]:has([data-testid="stVegaLiteChart"]) {display: flex; justify-content: center; width: 100%;}
.legend {font-size: 11px; line-height: 15px; color: #6B7783; text-align: center; margin: 0;}
.st-key-askright {width: 600px !important; flex: none; height: var(--askh); gap: 6px; min-height: 0;}
.st-key-askright [data-testid="stMarkdownContainer"], .st-key-askleft [data-testid="stMarkdownContainer"] {margin-bottom: 0 !important;}
.st-key-askright .banner {margin: 0; padding: 6px 14px; font-size: 12px; line-height: 17px;}
.st-key-ctxhdr {align-items: center; flex-wrap: nowrap; gap: 10px; min-height: 28px;}
.ctxl {font-size: 11px; line-height: 20px; letter-spacing: 0.5px; font-weight: 600; color: #52606D; margin: 0; text-transform: uppercase;}
.st-key-ctxbtns {margin-left: auto; gap: 12px; flex: none; width: auto !important; align-items: center; flex-wrap: nowrap;}
.st-key-ctxhdr > [data-testid="stLayoutWrapper"]:has(.st-key-ctxbtns) {margin-left: auto;}
.st-key-ctxbtns button, .st-key-ctxhdr [data-testid="stPopover"] button {border: none; background: transparent; color: #52606D; font-size: 12px; min-height: 26px; height: 26px; padding: 0 2px; box-shadow: none; width: auto;}
.st-key-ctxbtns button:hover, .st-key-ctxhdr [data-testid="stPopover"] button:hover {color: #1F5F86; background: transparent;}
.chips {min-height: 26px; max-height: 52px; overflow: hidden;}
.ctxchip {display: inline-block; background: #DCEAF4; color: #1F5F86; border-radius: 999px; padding: 1px 8px; font-size: 11px; line-height: 20px; margin: 3px 5px 3px 0;}
.ctxnone {font-size: 12px; line-height: 26px; color: #6B7783;}
.ctxpre {font-size: 11px; line-height: 15px; height: 15px; color: #6B7783; margin: 0;}
.glass {background: rgba(255,255,255,0.78); border: 1px solid rgba(255,255,255,0.95); border-radius: 16px; box-shadow: 0 6px 20px rgba(31,45,61,0.08); padding: 10px 14px;}
.st-key-actions {align-items: center; flex-wrap: nowrap; gap: 8px; min-height: 32px;}
.st-key-actions button {font-size: 12px; font-weight: 600; padding: 4px 14px; border-radius: 999px; background: #EEF3F7; color: #1F5F86; border: 1px solid #DCEAF4; min-height: 30px; height: 30px; width: auto; box-shadow: none;}
.st-key-actions button:disabled {opacity: 0.42;}
.hint {font-size: 12px; line-height: 16px; color: #52606D; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.st-key-actions [data-testid="stElementContainer"]:has(.hint) {flex: 1 1 0; min-width: 0; width: auto;}
.st-key-askright > [data-testid="stLayoutWrapper"]:has(.st-key-askbox) {flex: 1 1 0; min-height: 0;}
.st-key-askbox {height: 100%; overflow-y: auto; border: none; padding: 0; background: transparent; box-sizing: border-box;}
.st-key-askbox [data-testid="stChatMessage"] {background: transparent; padding: 0; margin-bottom: 6px;}
.st-key-askbox [data-testid="stChatMessageAvatarUser"], .st-key-askbox [data-testid="stChatMessageAvatarAssistant"], .st-key-askbox [data-testid="stChatMessageAvatarCustom"] {display: none;}
.st-key-askbox [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {justify-content: flex-end; flex-direction: row;}
.st-key-askbox [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {flex: 0 1 auto; background: #E8F1F8; color: #1F5F86; border-radius: 999px; padding: 4px 14px; font-size: 12px;}
.st-key-askbox [data-testid="stChatMessage"]:not(:has([data-testid="stChatMessageAvatarUser"])) [data-testid="stChatMessageContent"] {background: rgba(255,255,255,0.78); border: 1px solid rgba(255,255,255,0.95); border-radius: 16px; box-shadow: 0 6px 20px rgba(31,45,61,0.08); padding: 10px 14px;}
.st-key-chips {justify-content: center; flex-wrap: wrap; gap: 8px; align-items: stretch;}
.st-key-chips button {justify-content: center; background: #FFFFFF; border: 1px solid #DCEAF4; border-radius: 14px; font-size: 12px; line-height: 16px; color: #1F5F86; padding: 8px 12px; min-height: 0; height: auto; max-width: 270px; text-align: center; box-shadow: 0 2px 8px rgba(31,45,61,0.07); width: auto;}
.st-key-chips button p {font-size: 12px; line-height: 16px; white-space: normal; overflow: visible; text-overflow: clip;}
.emptycap {font-size: 11px; line-height: 15px; color: #6B7783; text-align: center; margin: 6px 0 0 0;}
.st-key-askright [data-testid="stChatInput"] {width: 46px; min-width: 46px; height: 46px; min-height: 46px; border-radius: 23px; margin-left: auto; transition: width 0.3s ease; overflow: hidden; position: relative;
  background-color: rgba(255,255,255,0.9); background-image: url("BUBBLES"); background-repeat: no-repeat; background-position: center; border: 1px solid #DCEAF4; box-shadow: 0 2px 8px rgba(31,45,61,0.08); flex: none;}
.st-key-askright [data-testid="stChatInput"] > div, .st-key-askright [data-testid="stChatInput"] > div > div {background: transparent !important; border: none !important; box-shadow: none !important;}
.st-key-askright [data-testid="stChatInput"] textarea {opacity: 0; transition: opacity 0.2s;}
.st-key-askright [data-testid="stChatInput"] textarea::placeholder {color: transparent;}
.st-key-askright [data-testid="stChatInput"] button {opacity: 0; transition: opacity 0.2s;}
.st-key-askright [data-testid="stChatInput"]:focus-within, .st-key-askright [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) {width: 100%; background-image: none;}
.st-key-askright [data-testid="stChatInput"]:focus-within textarea, .st-key-askright [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) textarea {opacity: 1;}
.st-key-askright [data-testid="stChatInput"]:focus-within textarea::placeholder {color: #6B7783;}
.st-key-askright [data-testid="stChatInput"]:focus-within button, .st-key-askright [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) button {opacity: 1;}
.footline {font-size: 11px; line-height: 16px; color: #6B7783; margin: 0;}
@media (max-height: 700px) {
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) .headline {font-size: 30px; line-height: 36px;}
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) .lede {display: none;}}
[class*="st-key-interp_"] {background: #FFF4D6; border-radius: 12px; padding: 8px 16px; gap: 4px;}
[class*="st-key-interp_"] p, [class*="st-key-interp_"] [data-testid="stCaptionContainer"] {color: #7A5200;}
</style>""".replace("BUBBLES", BUBBLES)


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
    """Stores the list (in the order of the file); a changed selection clears the Verify badges."""
    ss = st.session_state
    new = _in_file_order(ids)
    if new != ss.get("ctx_ids", []):
        ss["badges"] = {}
    ss["ctx_ids"] = new
    if dirty is not None:
        ss["ctx_dirty"] = dirty


def on_clear_dots():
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
    ss.setdefault("ctx_ids", [])
    ss.setdefault("ctx_dirty", False)
    ss.setdefault("badges", {})
    ss.setdefault("radar_n", 0)


def handle_radar_event(event):
    """Applies a click on the radar to the list of card ids. A click event that repeats the previous event of the same chart key is ignored; after a
    handled click the chart key changes (the chart state is reset, so the same dot can be clicked again)."""
    ss = st.session_state
    selection = dict(event.selection) if event is not None and getattr(event, "selection", None) else {}
    if not any(selection.get(k) for k in ("dot", "name")):
        return
    fingerprint = (f"radar_{ss['radar_n']}", json.dumps(selection, sort_keys=True, default=str))
    if ss.get("radar_last") == fingerprint:
        return
    ss["radar_last"] = fingerprint
    new, changed = R.apply_event(selected_ids(), selection)
    if not changed:
        return
    _store(new, dirty=True)
    ss["radar_n"] += 1
    st.rerun()


def radar_block():
    ss = st.session_state
    chart = C.radar_chart(selected_ids(), ss.get("badges", {}), RADAR_SIZE)
    event = st.altair_chart(chart, width="content", on_select="rerun", key=f"radar_{ss['radar_n']}")
    handle_radar_event(event)


def chips_html(ids, esc):
    """Read-only chips: the short name and the compact value of each selected card, in the order of the file."""
    chosen = set(ids)
    labels = [f"{p['short']} {p['v']}" for p in R.positions() if p["id"] in chosen]
    if not labels:
        return '<div class="chips"><span class="ctxnone">no dots selected</span></div>'
    return '<div class="chips">' + "".join(f'<span class="ctxchip">{esc(t)}</span>' for t in labels) + "</div>"


def pre_line(ids, esc):
    ss = st.session_state
    if len(ids) >= R.MAX_SELECTED:
        return esc(FULL_TEXT)
    if ss.get("ctx_source") and not ss.get("ctx_dirty") and ids:
        return esc(f"Preselected from {ss['ctx_source']}.")
    return "&nbsp;"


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
        rows, ran, statuses = [], [], {}
        for c in cards:
            r = AV.verify_card(c, runner)
            statuses[c["id"]] = r["status"]
            rows.append({"card": c["title"], "shown": r["shown"], "recomputed": AC.format_recomputed(c, r["recomputed"]), "result": RESULT_LABELS[r["status"]]})
            ran.append((c["title"], r["calls"]))
        return {"role": "assistant", "kind": "verify", "rows": rows, "ran": ran, "statuses": statuses, "elapsed": time.monotonic() - t0}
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
    arrive()
    st.markdown(STYLE, unsafe_allow_html=True)
    stt = E.status(session_cost=ss["ask_cost"])
    on = stt["enabled"]
    model_ok, verify_ok, why = abilities(ss["ask_cost"])
    chosen = {"action": None}
    pending = ss.pop("ask_pending", None)
    ui.stage_head("Ask", "Ask about what you see.", LEDE)
    with st.container(horizontal=True, key="askcols"):
        with st.container(key="askleft"):
            radar_block()
            ui.md(f'<div class="legend">{ui.esc(LEGEND)}</div>')
        ids = selected_ids()
        with st.container(key="askright"):
            if not on:
                ui.banner(stt["reason"], "caution")
            with st.container(horizontal=True, key="ctxhdr"):
                st.markdown('<div class="ctxl">Context</div>', unsafe_allow_html=True)
                with st.popover("What the model receives", help="The JSON of the selected cards that the model gets"):
                    st.markdown(DEFAULT_HINT)
                    cards_sel = FC.get(ids)
                    if cards_sel:
                        st.code(json.dumps([FC.model_view(c) for c in cards_sel], indent=1), language="json")
                    else:
                        st.caption("No dot is selected.")
                with st.container(horizontal=True, key="ctxbtns"):
                    st.button("Clear dots", key="ask_clear_dots", on_click=on_clear_dots)
                    st.button("Clear chat", key="ask_clear", on_click=on_clear_chat)
                    reset = st.button("Reset connection", key="ask_reset", disabled=not verify_ok)
            if reset:
                reset_connection()
            ui.md(chips_html(ids, ui.esc))
            ui.md(f'<div class="ctxpre">{pre_line(ids, ui.esc)}</div>')
            with st.container(horizontal=True, key="actions"):
                for action in ACTION_LABELS:
                    need = why["verify"] if action == "verify" else why["model"]
                    ok = verify_ok if action == "verify" else model_ok
                    too_many = action == "insight" and len(ids) > E.MAX_INSIGHT_CARDS
                    ok = ok and not too_many
                    tip = need or (E.INSIGHT_LIMIT_TEXT if too_many else ("Select at least one dot first." if not ids else None))
                    if st.button(ACTION_LABELS[action], key=f"act_{action}", disabled=not (ok and ids), help=tip):
                        chosen["action"] = action
                hints = ([E.INSIGHT_LIMIT_TEXT + "."] if len(ids) > E.MAX_INSIGHT_CARDS else []) + ([f"Explain, Insight, Limits: {why['model']}"] if why["model"] else []) \
                    + ([f"Verify: {why['verify']}"] if why["verify"] else [])
                if hints:
                    ui.md(f'<div class="hint">{ui.esc(" ".join(hints))}</div>')
            box = st.container(key="askbox")
            typed = st.chat_input("Ask a question about the selected dots", disabled=not on, key="ask_input")
            ui.md(f'<div class="footline">Experimental. Not evaluated like the main Q&amp;A. Session cost {ss["ask_cost"]:.4f} of {E.SESSION_CAP_USD:.2f} USD.</div>')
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
            with st.container(horizontal=True, key="chips"):
                for i, q in enumerate(EXAMPLES):
                    st.button(q, key=f"ask_chip_{i}", disabled=not on, on_click=on_example, args=(q,))
            ui.md(f'<div class="emptycap">{ui.esc(EMPTY_CAPTION)}</div>')
    if new and new[-1].get("statuses"):
        ss["badges"] = dict(new[-1]["statuses"])
        st.rerun()
