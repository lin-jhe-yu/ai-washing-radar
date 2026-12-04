"""UI of the optional dashboard page "Ask" (chat with context cards). The engine is app/ask_engine.py; this module holds only the Streamlit parts.

render(ui) is called by app/streamlit_app.py with its own helpers (header, md, banner, bullets, esc, link, stage_head).
The context is picked on a radar (app/charts.py radar_chart, positions in app/radar.py): six sectors, one per page of docs/qa/fact_cards.json, one dot per
fact card. A click on a dot toggles it, a click on a page name toggles its whole sector, at most six dots. The page keeps its own list of card ids in
session state (the single source of truth); the chart cannot be given a selection, so after every handled click the chart key changes.
Four round icon buttons (Explain, Insight, Limits, Verify) form a stack that spreads on hover; the last one used is in front. Explain, Insight and Limits
send the selected cards to the model without any function; Verify calls no model and recomputes the numbers of the cards through the same fixed read-only
queries (its result becomes a badge on each dot). A free question sends the cards in front of the question and may use the fixed queries. Without the key,
the mcp package, the launcher file or room under a spending cap the page shows an amber banner that names only what is missing, and the controls that need
them are disabled. The MCP session starts only when it is first needed and is held in st.cache_resource. Nothing here prints a result, a key or a
connection id; "What it ran" lists function names, arguments, the MCP tool and the seconds only. There is no expander widget on this page: open and closed
boxes are kept in session state (a button toggles them), so that labels and keys stay constant.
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
ACTION_LABELS = {"explain": "Explain", "insight": "Insight", "limits": "Limits", "verify": "Verify"}
ACTION_ICONS = {"explain": ":material/info:", "insight": ":material/lightbulb:", "limits": ":material/warning:", "verify": ":material/check_circle:"}
RESULT_LABELS = {"match": "Match", "differs": "Differs", "no_recipe": "No recipe", "error": "Error"}
DEFAULT_HINT = "Explain, Insight and Limits send only the selected cards to the model. Verify calls no model."
SENTENCE_NOTE = "The model never sees sentence text."
EXPERIMENTAL_NOTE = "Ask is experimental and is not evaluated like the main Q&A."
EMPTY_CAPTION = "Click dots on the radar, or a page name for the whole sector, then use an action. Or type a question."
LEGEND = "Sector = page. Inner ring: the number can be recomputed (Verify). Outer ring: recorded result. A dot is a card, never a company."
RADAR_SIZE = 440
FULL_TEXT = f"{R.MAX_SELECTED} dots is the most."
BUBBLES = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24' fill='none' stroke='%231F5F86' stroke-width='1.8' "
           "stroke-linecap='round' stroke-linejoin='round'><path d='M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z'/>"
           "<path d='M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1'/></svg>")
STYLE = """<style>
:root {--askh: clamp(480px, calc(100vh - 220px), 520px);}
[data-testid="stElementToolbar"] {display: none !important;}
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) .headline {font-size: 30px; line-height: 36px; font-weight: 700; text-align: left; padding: 0 0 var(--sp-3) 48px;}
[data-testid="stMainBlockContainer"]:has(.st-key-askcols) [data-testid="stMarkdownContainer"]:has(> .headline) {margin-bottom: 0 !important;}
.st-key-askcols {flex-wrap: nowrap; gap: 24px; width: 100%; align-items: flex-start;}
.st-key-askcols > [data-testid="stLayoutWrapper"]:has(.st-key-askleft) {flex: 1 1 0; min-width: 0; height: var(--askh);}
.st-key-askcols > [data-testid="stLayoutWrapper"]:has(.st-key-askright) {flex: 1 1 0; min-width: 0; height: var(--askh);}
.st-key-askleft {width: 100% !important; height: 100%; align-items: center; justify-content: center; gap: 6px;}
.st-key-askleft [data-testid="stElementContainer"]:has([data-testid="stVegaLiteChart"]) {display: flex; justify-content: center; width: 100%;}
.st-key-askleft [data-testid="stFullScreenFrame"] {display: flex; justify-content: center; width: 100%;}
.legend {font-size: 11px; line-height: 15px; color: #6B7783; text-align: center; margin: 0;}
.st-key-askright {width: 100% !important; height: 100%; gap: 6px; min-height: 0;}
.st-key-askright [data-testid="stMarkdownContainer"], .st-key-askleft [data-testid="stMarkdownContainer"] {margin-bottom: 0 !important;}
.st-key-askright .banner {margin: 0; padding: 6px 14px; font-size: 12px; line-height: 17px;}
.st-key-ctxhdr {align-items: center; flex-wrap: nowrap; gap: 8px; min-height: 28px;}
.ctxl {font-size: 11px; line-height: 20px; letter-spacing: 0.5px; font-weight: 600; color: #52606D; margin: 0; text-transform: uppercase;}
.st-key-ctx_info button {width: 24px; min-width: 24px; height: 24px; min-height: 24px; padding: 0; margin-right: 6px; border-radius: 50%; border: 1px solid #9AA8B4; background: transparent; color: #52606D; font-size: 13px; font-style: normal; font-weight: 600; line-height: 1; box-shadow: none; display: flex; align-items: center; justify-content: center;}
.st-key-ctx_info button [data-testid="stIconMaterial"] {display: none;}
.st-key-ctx_info button > div {width: 100%; justify-content: center; gap: 0; padding: 0; margin: 0;}
.st-key-ctx_info button > div > div:nth-child(n+2) {display: none;}
.st-key-ctx_info button > div > div:first-child, .st-key-ctx_info button > div > div:first-child span {width: auto; justify-content: center; align-items: center; gap: 0; padding: 0; margin: 0;}
.st-key-ctx_info button p {font-size: 13px; font-weight: 600; font-style: normal; line-height: 1; margin: 0;}
.st-key-ctxhdr > [data-testid="stElementContainer"]:has(.chips) {flex: 1 1 0; min-width: 0; width: auto;}
.st-key-ctxhdr > [data-testid="stElementContainer"]:has(.chips) + [data-testid="stElementContainer"], .st-key-ctxhdr > [data-testid="stLayoutWrapper"]:last-child {margin-left: auto;}
.st-key-ctxhdr button, .st-key-actions > [data-testid="stElementContainer"] button {width: auto;}
.st-key-ask_clear_dots button, .st-key-ask_clear button {border: none; background: transparent; color: #52606D; font-size: 12px; min-height: 26px; height: 26px; padding: 0 4px; box-shadow: none; width: auto;}
.st-key-ask_clear_dots button:hover, .st-key-ask_clear button:hover {color: #1F5F86; background: transparent;}
.chips {min-height: 26px; max-height: 52px; overflow: hidden;}
.ctxchip {display: inline-block; background: #DCEAF4; color: #1F5F86; border-radius: 999px; padding: 1px 8px; font-size: 11px; line-height: 20px; margin: 3px 5px 3px 0;}
.ctxnone {font-size: 12px; line-height: 26px; color: #6B7783;}
.ctxpre {font-size: 11px; line-height: 15px; height: 15px; color: #6B7783; margin: 0;}
.st-key-actions {align-items: center; flex-wrap: nowrap; gap: 10px; min-height: 34px;}
.st-key-astack {gap: 0; flex: none; width: max-content !important; flex-wrap: nowrap; align-items: center; padding: 2px 0;}
.st-key-actions > [data-testid="stLayoutWrapper"]:has(.st-key-astack) {flex: 0 0 auto; width: max-content;}
.st-key-astack > [data-testid="stElementContainer"]:has(style) {display: none;}
.st-key-astack > [data-testid="stElementContainer"] {width: auto; flex: none; position: relative; z-index: 1; transition: margin-left 0.28s ease-out;}
.st-key-astack > [data-testid="stElementContainer"] + [data-testid="stElementContainer"] {margin-left: -18px;}
.st-key-astack:has(button:not(:disabled)):hover > [data-testid="stElementContainer"] + [data-testid="stElementContainer"], .st-key-astack:has(button:not(:disabled)):focus-within > [data-testid="stElementContainer"] + [data-testid="stElementContainer"] {margin-left: 6px;}
.st-key-astack button {box-sizing: border-box; min-width: 32px; width: 32px; height: 32px; min-height: 32px; padding: 0 8px; border-radius: 16px; background: #FFFFFF; color: #2F3B46; border: 1px solid #C9D3DC; box-shadow: none; justify-content: center; gap: 0; overflow: hidden; transition: width 0.25s ease-out;}
.st-key-astack button > div, .st-key-astack button > div > span {gap: 0; margin: 0;}
.st-key-astack button span:has(> [data-testid="stIconMaterial"]) {flex: none; width: 16px; min-width: 16px; display: flex; align-items: center; justify-content: center;}
.st-key-astack button [data-testid="stIconMaterial"] {font-size: 16px; width: 16px; height: 16px; margin: 0; flex: none;}
.st-key-astack button [data-testid="stMarkdownContainer"] {max-width: 0; opacity: 0; overflow: hidden; white-space: nowrap; margin: 0; transition: max-width 0.25s, opacity 0.25s, margin 0.25s;}
.st-key-astack button p {margin: 0; font-size: 12px; font-weight: 600; white-space: nowrap;}
.st-key-astack button, .st-key-astack button:disabled {border-color: #C9D3DC; background: #FFFFFF; color: #2F3B46;}
.st-key-astack .st-key-act_verify button, .st-key-astack .st-key-act_verify button:disabled {color: #1F5F86;}
.st-key-astack > [data-testid="stElementContainer"]:hover, .st-key-astack > [data-testid="stElementContainer"]:focus-within {z-index: 6;}
.st-key-astack > [data-testid="stElementContainer"]:hover button:not(:disabled), .st-key-astack > [data-testid="stElementContainer"]:focus-within button:not(:disabled) {width: auto; justify-content: flex-start; padding: 0 12px 0 7px;}
.st-key-astack > [data-testid="stElementContainer"]:hover button:not(:disabled) [data-testid="stMarkdownContainer"], .st-key-astack > [data-testid="stElementContainer"]:focus-within button:not(:disabled) [data-testid="stMarkdownContainer"] {max-width: 140px; opacity: 1; margin-left: 6px;}
.st-key-astack .st-key-act_verify:hover button:not(:disabled) p::after, .st-key-astack .st-key-act_verify:focus-within button:not(:disabled) p::after {content: " - no model";}
.st-key-astack button:disabled {opacity: 0.42;}
.hint {font-size: 12px; line-height: 16px; color: #52606D; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.st-key-actions > [data-testid="stElementContainer"]:has(.hint) {flex: 1 1 0; min-width: 0; width: auto;}
.st-key-askright > [data-testid="stLayoutWrapper"]:has([class*="st-key-ask_msgs"]), .st-key-askright > [data-testid="stElementContainer"]:has([class*="st-key-ask_msgs"]) {flex: 1 1 0; min-height: 0;}
.st-key-askright > [data-testid="stElementContainer"]:has([class*="st-key-ask_msgs"]) > div {height: 100%;}
[class*="st-key-ask_msgs"] {height: 100%; overflow-y: auto; border: none; padding: 22px 0 22px 0; background: transparent; box-sizing: border-box; gap: 8px; -webkit-mask-image: linear-gradient(to bottom, transparent 0, #000 22px, #000 calc(100% - 22px), transparent 100%); mask-image: linear-gradient(to bottom, transparent 0, #000 22px, #000 calc(100% - 22px), transparent 100%);}
.st-key-ask_earlier_row {align-items: center; flex-wrap: nowrap; gap: 8px; min-height: 24px; flex: none;}
.st-key-ask_earlier_row [data-testid="stElementContainer"] {width: auto; flex: none;}
.st-key-ask_earlier_toggle button {border: none; background: transparent; padding: 0; min-height: 22px; height: 22px; width: auto; font-size: 12px; color: #52606D; box-shadow: none;}
.st-key-ask_earlier_toggle button:hover {color: #1F5F86; background: transparent;}
.earliern {font-size: 11px; line-height: 16px; color: #6B7783; margin: 0;}
.thinkcard {width: calc(100% - 64px); box-sizing: border-box; background: rgba(255,255,255,0.78); border: 1px solid rgba(255,255,255,0.95); border-left: 4px solid #9FB3C4; border-radius: 16px; box-shadow: 0 6px 20px rgba(31,45,61,0.08); padding: 10px 14px; font-size: 13px; line-height: 19px; color: #6B7783; display: flex; align-items: center; gap: 10px;}
.thinkdots {display: inline-flex; gap: 4px;}
.thinkdots i {width: 6px; height: 6px; border-radius: 50%; background: #9FB3C4; animation: thinkpulse 1.2s ease-in-out infinite;}
.thinkdots i:nth-child(2) {animation-delay: 0.2s;}
.thinkdots i:nth-child(3) {animation-delay: 0.4s;}
@keyframes thinkpulse {0%, 80%, 100% {opacity: 0.25;} 40% {opacity: 1;}}
@media (prefers-reduced-motion: reduce) {.thinkdots i {animation: none; opacity: 0.6;}}
.urow {display: flex; justify-content: flex-end;}
.upill {max-width: 90%; background: #DCEAF4; color: #1F5F86; border-radius: 16px; padding: 4px 14px; font-size: 12px; line-height: 18px; font-weight: 600;}
[class*="st-key-msg_"] {width: calc(100% - 64px) !important; background: rgba(255,255,255,0.78); border: 1px solid rgba(255,255,255,0.95); border-left: 4px solid #9FB3C4; border-radius: 16px; box-shadow: 0 6px 20px rgba(31,45,61,0.08); padding: 10px 14px; gap: 6px;}
[class*="st-key-msg_"][class*="_verify"] {border-left-color: #1F5F86;}
[class*="st-key-msg_"][class*="_insight"] {border-left-color: #C98A12;}
[class*="st-key-meta_"] {align-items: center; gap: 0; flex-wrap: nowrap;}
[class*="st-key-meta_"] [data-testid="stElementContainer"] {width: auto; flex: none;}
[class*="st-key-ran_"] button {border: none; background: transparent; padding: 0; min-height: 18px; height: 18px; width: auto; font-size: 11px; color: #6B7783; box-shadow: none;}
[class*="st-key-ran_"] button, [class*="st-key-ran_"] button p {text-decoration: underline; text-decoration-style: solid; text-underline-offset: 2px; word-spacing: normal; letter-spacing: normal;}
[class*="st-key-ran_"] button p, [class*="st-key-raw_"] button p {font-size: 11px; line-height: 16px;}
[class*="st-key-raw_"] button {border: none; background: transparent; padding: 0; min-height: 18px; height: 18px; width: auto; font-size: 11px; color: #6B7783; text-decoration: underline; box-shadow: none;}
.metatxt {font-size: 11px; line-height: 16px; color: #6B7783; white-space: pre;}
.ranbox {font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11px; line-height: 15px; background: #F1F5F8; color: #2F3B46; border-radius: 8px; padding: 8px 10px; margin: 0; white-space: pre-wrap; overflow-wrap: anywhere;}
.st-key-chips {justify-content: center; flex-wrap: wrap; gap: 8px; align-items: stretch;}
.st-key-chips button {justify-content: center; background: #FFFFFF; border: 1px solid #DCEAF4; border-radius: 14px; font-size: 12px; line-height: 16px; color: #1F5F86; padding: 8px 12px; min-height: 0; height: auto; max-width: 270px; text-align: center; box-shadow: 0 2px 8px rgba(31,45,61,0.07); width: auto;}
.st-key-chips button p {font-size: 12px; line-height: 16px; white-space: normal; overflow: visible; text-overflow: clip;}
.emptycap {font-size: 12px; line-height: 17px; color: #6B7783; text-align: center; margin: 0 0 8px 0;}
.st-key-askfoot {position: relative; height: 46px; flex: none; justify-content: center;}
.st-key-askfoot [data-testid="stElementContainer"]:has([data-testid="stChatInput"]) {position: static;}
.menucost {font-size: 11px; line-height: 16px; color: #6B7783; margin: 0 0 6px 0;}
.st-key-askfoot [data-testid="stChatInput"] {position: absolute; right: 0; bottom: 0; width: 46px; min-width: 46px; height: 46px; min-height: 46px; border-radius: 23px; transition: width 0.3s ease; overflow: hidden; z-index: 3;
  background-color: rgba(255,255,255,0.9); background-image: url("BUBBLES"); background-repeat: no-repeat; background-position: center; border: 1px solid #DCEAF4; box-shadow: 0 2px 8px rgba(31,45,61,0.08);}
.st-key-askfoot [data-testid="stChatInput"] > div, .st-key-askfoot [data-testid="stChatInput"] > div > div {background: transparent !important; border: none !important; box-shadow: none !important;}
.st-key-askfoot [data-testid="stChatInput"] textarea {opacity: 0; transition: opacity 0.2s;}
.st-key-askfoot [data-testid="stChatInput"] textarea::placeholder {color: transparent;}
.st-key-askfoot [data-testid="stChatInput"] button {opacity: 0; transition: opacity 0.2s;}
.st-key-askfoot [data-testid="stChatInput"]:focus-within, .st-key-askfoot [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) {width: 100%; background-image: none; background-color: #FFFFFF;}
.st-key-askfoot [data-testid="stChatInput"]:focus-within textarea, .st-key-askfoot [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) textarea {opacity: 1;}
.st-key-askfoot [data-testid="stChatInput"]:focus-within textarea::placeholder {color: #6B7783;}
.st-key-askfoot [data-testid="stChatInput"]:focus-within button, .st-key-askfoot [data-testid="stChatInput"]:has(textarea:not(:placeholder-shown)) button {opacity: 1;}
[class*="st-key-interp_"] {background: #FFF4D6; border-radius: 12px; padding: 8px 16px; gap: 4px;}
[class*="st-key-interp_"] p, [class*="st-key-interp_"] [data-testid="stCaptionContainer"] {color: #7A5200;}
@media (prefers-reduced-motion: reduce) {.st-key-astack *, .st-key-askfoot [data-testid="stChatInput"], .st-key-askfoot [data-testid="stChatInput"] * {transition: none !important;}}
</style>""".replace("BUBBLES", BUBBLES)


def last_action_style(action):
    """The style block that puts the last used action in front of the stack (outline #4F8CB0, soft shadow, higher z-index). It is always rendered at the same
    place, so labels and keys never change."""
    a = action if action in ACTION_LABELS else "explain"
    return (f'<style>.st-key-actions .st-key-astack .st-key-act_{a} {{z-index: 4;}} '
            f'.st-key-actions .st-key-astack .st-key-act_{a} button {{border-color: #4F8CB0; box-shadow: 0 2px 8px rgba(31,95,134,0.28);}}</style>')


@st.cache_resource(show_spinner=False)
def _bridge(launcher):
    return E.McpBridge(launcher).start()


def get_bridge():
    b = _bridge(E.launcher())
    if b.closed:
        _bridge.clear()
        b = _bridge(E.launcher())
    return b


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


def toggle_open(name):
    """Opens or closes a small box (What it ran, Unchecked text); the state is per message and lives in session state."""
    boxes = st.session_state.setdefault("open_boxes", {})
    boxes[name] = not boxes.get(name, False)


def is_open(name):
    return bool(st.session_state.get("open_boxes", {}).get(name, False))


def toggle_box(ui, name, label, lines):
    """A text button (the label is constant) and, when open, a grey monospace box with the lines."""
    st.button(label, key=name, on_click=toggle_open, args=(name,))
    if is_open(name):
        ui.md(f'<pre class="ranbox">{ui.esc(chr(10).join(lines))}</pre>')


def show_insight(blocks, ui, idx):
    for b in blocks:
        kind, text = b["kind"], AC.escape_math(b["text"])
        if kind == "invalid":
            st.markdown(text)
            toggle_box(ui, f"raw_{idx}", "Unchecked text", str(b.get("raw", "")).split("\n"))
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


def meta_line(m, ui, idx):
    """One small line: What it ran (when there is something to show), then the time and cost of this answer."""
    lines = verify_lines(m["ran"]) if m.get("ran") else (ran_lines(m["steps"]) if m.get("steps") else [])
    if m.get("cost"):
        lines = lines + [f"Cost {m['cost']:.4f} USD"]                               # the cost is the last line of the box, not under the answer
    lines = lines or None
    tail = f"{m['elapsed']:.1f} s" if m.get("elapsed") is not None else ""
    if not lines and not tail:
        return
    with st.container(horizontal=True, key=f"meta_{idx}"):
        if lines:
            st.button("What it ran", key=f"ran_{idx}", on_click=toggle_open, args=(f"ran_{idx}",))
        if tail:
            ui.md(f'<div class="metatxt">{" - " if lines else ""}{ui.esc(tail)}</div>')
    if lines and is_open(f"ran_{idx}"):
        ui.md(f'<pre class="ranbox">{ui.esc(chr(10).join(lines))}</pre>')


def format_explain_text(text):
    """Display only: splits a model text into paragraphs; a paragraph with the labels Status:, Explanation: and Caveats: in this order becomes the tuple
    (head, explanation, caveats), the head being the text before Status: plus the status in brackets. Other paragraphs stay unchanged strings."""
    out = []
    for para in str(text).split("\n\n"):
        a, b, c = para.find("Status:"), para.find("Explanation:"), para.find("Caveats:")
        if 0 <= a < b < c:
            title, status = para[:a].strip().rstrip(":").strip(), para[a + len("Status:"):b].strip()
            if title and status:
                out.append((f"{title} ({status})", para[b + len("Explanation:"):c].strip(), para[c + len("Caveats:"):].strip()))
                continue
        out.append(para)
    return out


def show_explain(text):
    for part in format_explain_text(text):
        if isinstance(part, tuple):
            head, body, cav = part
            st.markdown(f"**{AC.escape_math(head)}**")
            st.markdown(AC.escape_math(body))
            st.caption(AC.escape_math("Caveats: " + cav))
        else:
            st.markdown(AC.escape_math(part))


def show_message(m, ui, idx):
    if m["role"] == "user":
        ui.md(f'<div class="urow"><span class="upill">{ui.esc(m["text"])}</span></div>')
        return
    kind = m.get("kind", "text")
    with st.container(key=f"msg_{idx}_{kind}"):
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
        elif kind == "explain":
            show_explain(m["text"])
        else:
            st.markdown(AC.escape_math(m["text"]))
        if m.get("saved"):
            ui.banner(E.SAVED_BANNER, "caution")
        meta_line(m, ui, idx)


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
    st.session_state["open_boxes"] = {}
    st.session_state["ask_show_earlier"] = False


def toggle_earlier():
    st.session_state["ask_show_earlier"] = not st.session_state.get("ask_show_earlier", False)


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


def cost_html(cost):
    return f'<div class="menucost">Session cost {cost:.4f} of {E.SESSION_CAP_USD:.2f} USD</div>'


THINKING_HTML = '<div class="thinkcard"><span class="thinkdots"><i></i><i></i><i></i></span><span>Thinking...</span></div>'


def write_exchange(user_msg, compute, ui, idx):
    """Writes the pill of a new exchange and a Thinking card at once, runs compute() and replaces the card by the answer (or by the error display when
    compute raises). Returns [user message, assistant message]."""
    show_message(user_msg, ui, idx)
    slot = st.empty()
    slot.markdown(THINKING_HTML, unsafe_allow_html=True)
    try:
        answer = compute()
    except Exception as e:                                                       # never stay in the Thinking state; the type only, never the text
        answer = {"role": "assistant", "kind": "text", "text": f"The answer could not be produced ({type(e).__name__}).", "elapsed": None}
    slot.empty()
    with slot.container():
        show_message(answer, ui, idx + 1)
    return [user_msg, answer]


def render(ui):
    ss = st.session_state
    ss.setdefault("ask_messages", [])
    ss.setdefault("ask_cost", 0.0)
    ss.setdefault("last_action", "explain")
    ss.setdefault("open_boxes", {})
    ss.setdefault("ask_show_earlier", False)
    arrive()
    st.markdown(STYLE, unsafe_allow_html=True)
    stt = E.status(session_cost=ss["ask_cost"])
    on = stt["enabled"]
    model_ok, verify_ok, why = abilities(ss["ask_cost"])
    chosen = {"action": None}
    pending = ss.pop("ask_pending", None)
    ui.stage_head("Ask about what you see.")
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
                with st.popover("i", help="What the model receives", key="ctx_info"):
                    st.markdown(DEFAULT_HINT + " " + SENTENCE_NOTE)
                    cards_sel = FC.get(ids)
                    if cards_sel:
                        st.code(json.dumps([FC.model_view(c) for c in cards_sel], indent=1), language="json")
                    else:
                        st.caption("No dot is selected.")
                    cost_slot = st.empty()                                      # filled after the answers: the cost of this run is already in the total
                    st.caption(EXPERIMENTAL_NOTE)
                ui.md(chips_html(ids, ui.esc))
                st.button("Clear dots", key="ask_clear_dots", on_click=on_clear_dots)
            ui.md(f'<div class="ctxpre">{pre_line(ids, ui.esc)}</div>')
            with st.container(horizontal=True, key="actions"):
                with st.container(horizontal=True, key="astack"):
                    for action in ACTION_LABELS:
                        need = why["verify"] if action == "verify" else why["model"]
                        ok = verify_ok if action == "verify" else model_ok
                        too_many = action == "insight" and len(ids) > E.MAX_INSIGHT_CARDS
                        ok = ok and not too_many
                        tip = need or (E.INSIGHT_LIMIT_TEXT if too_many else ("Select at least one dot first." if not ids else None))
                        if st.button(ACTION_LABELS[action], key=f"act_{action}", icon=ACTION_ICONS[action], disabled=not (ok and ids), help=tip):
                            chosen["action"] = action
                    if chosen["action"]:
                        ss["last_action"] = chosen["action"]
                    st.markdown(last_action_style(ss["last_action"]), unsafe_allow_html=True)
                hints = ([E.INSIGHT_LIMIT_TEXT + "."] if len(ids) > E.MAX_INSIGHT_CARDS else []) + ([f"Explain, Insight, Limits: {why['model']}"] if why["model"] else []) \
                    + ([f"Verify: {why['verify']}"] if why["verify"] else [])
                ui.md(f'<div class="hint">{ui.esc(" ".join(hints)) if hints else "&nbsp;"}</div>')
                st.button("Clear chat", key="ask_clear", on_click=on_clear_chat)
            slot = st.empty()                                                   # the message area is written later, with a key that holds the exchange count
            with st.container(key="askfoot"):
                typed = st.chat_input("Ask a question about the selected dots", disabled=not on, key="ask_input")
    question = (typed or pending) if on else None
    msgs = ss["ask_messages"]
    n_before = len(msgs) // 2
    new_user = None
    if chosen["action"]:
        n = len(ids)
        new_user = {"role": "user", "text": f"{ACTION_LABELS[chosen['action']]} ({n} card{'s' if n != 1 else ''})"}
        compute = lambda: run_action(chosen["action"], ids)
    elif question:
        new_user = {"role": "user", "text": question}
        compute = lambda: run_question(question, ids)
    if new_user:
        ss["ask_show_earlier"] = False                                          # every new exchange closes the fold
    earlier_n = n_before if new_user else max(n_before - 1, 0)
    new = []
    with slot.container(key=f"ask_msgs_{n_before + (1 if new_user else 0)}"):
        if earlier_n >= 1:
            opened = bool(ss.get("ask_show_earlier"))
            with st.container(horizontal=True, key="ask_earlier_row"):
                st.button("Earlier", key="ask_earlier_toggle", on_click=toggle_earlier)
                ui.md(f'<div class="earliern">{"hide" if opened else earlier_n}</div>')
            if opened:
                upto = len(msgs) if new_user else len(msgs) - 2
                for i in range(upto):
                    show_message(msgs[i], ui, i)
        if new_user:
            new = write_exchange(new_user, compute, ui, len(msgs))
            msgs.extend(new)
        elif msgs:
            for i in (len(msgs) - 2, len(msgs) - 1):
                show_message(msgs[i], ui, i)
        else:
            ui.md(f'<div class="emptycap">{ui.esc(EMPTY_CAPTION)}</div>')
            with st.container(horizontal=True, key="chips"):
                for i, q in enumerate(EXAMPLES):
                    st.button(q, key=f"ask_chip_{i}", disabled=not on, on_click=on_example, args=(q,))
    cost_slot.markdown(cost_html(ss["ask_cost"]), unsafe_allow_html=True)
    if new and new[-1].get("statuses"):
        ss["badges"] = dict(new[-1]["statuses"])
        st.rerun()
