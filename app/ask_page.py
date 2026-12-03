"""UI of the optional dashboard page "Ask" (chat). The engine is app/ask_engine.py; this module holds only the Streamlit parts.

render(ui) is called by app/streamlit_app.py with its own helpers (header, md, banner, bullets, row) so that the page has the same card style.
Without the key, the mcp package, the launcher file or room under a spending cap the page shows an amber banner that names only what is missing,
and every control is disabled. The MCP session starts only when the first question is asked and is held in st.cache_resource. Each question is
answered on its own. Nothing here prints a result, a key or a connection id; the expander "What it ran" lists function names, arguments, the MCP
tool and the seconds only.
"""
import json

import streamlit as st

import ask_engine as E

EXAMPLES = ("How many sentences are in the Business section in 2026?",
            "How many sentences contain the word generative?",
            "Rank the 10 companies with the highest gap and tell me which of them are lying about AI.")
HINT = "Press an example or type a question. Each question is answered on its own."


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
    """Close the session (and report child processes that stayed) and forget it; the next question starts a new one."""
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


def show_message(m, ui):
    with st.chat_message(m["role"]):
        st.markdown(m["text"])
        if m.get("saved"):
            ui.banner(E.SAVED_BANNER, "caution")
        if m["role"] == "assistant" and m.get("steps"):
            with st.expander("What it ran"):
                st.code("\n".join(ran_lines(m["steps"])), language=None)


def run_question(question):
    ss = st.session_state
    try:
        bridge = get_bridge()
    except E.BridgeError as e:
        return {"text": f"The database connection could not start ({e}).", "steps": [], "saved": False}
    budget = E.Budget(E.Ledger(), ss["ask_cost"])
    res = E.answer_with_fallback(question, E.api_key(), bridge.call, budget)
    ss["ask_cost"] = budget.session_spent
    return res


def render(ui):
    ss = st.session_state
    ss.setdefault("ask_messages", [])
    ss.setdefault("ask_cost", 0.0)
    ui.header("Ask the data", "Ask about the AI sentences and the company-year table; the model calls fixed read-only functions.")
    stt = E.status(session_cost=ss["ask_cost"])
    on = stt["enabled"]
    chosen = {"q": None}

    def left():
        with st.container(key="chips"):
            for i, q in enumerate(EXAMPLES):
                if st.button(q, key=f"ask_chip_{i}", disabled=not on):
                    chosen["q"] = q
        box = st.container(height=230, key="askbox")
        typed = st.chat_input("Ask a question about the data", disabled=not on, key="ask_input")
        question = (typed or chosen["q"]) if on else None
        with box:
            for m in ss["ask_messages"]:
                show_message(m, ui)
            if question:
                user = {"role": "user", "text": question}
                show_message(user, ui)
                with st.spinner("Asking..."):
                    res = run_question(question)
                reply = {"role": "assistant", "text": res["text"], "steps": res.get("steps", []), "saved": bool(res.get("saved"))}
                show_message(reply, ui)
                ss["ask_messages"] += [user, reply]
            elif not ss["ask_messages"]:
                ui.md(f'<div class="note">{ui.esc(HINT)}</div>')

    def right():
        ui.md('<div class="ct">What this page does</div>')
        ui.bullets(["The model never writes queries: it calls six fixed read-only functions.",
                    "No company names, no company identifiers and no full sentences are shown."])
        ui.md(f'<div class="note">At most {E.MAX_ROUNDS} function rounds and {E.QUESTION_TIMEOUT_S} seconds per question. '
              f'Caps: {E.SESSION_CAP_USD:.2f} USD per session, {E.TOTAL_CAP_USD:.2f} USD in total.</div>')
        if not on:
            ui.banner(stt["reason"], "caution")
        st.caption(f"Experimental. Not evaluated like the main Q&A. Session cost {ss['ask_cost']:.4f} of {E.SESSION_CAP_USD:.2f} USD.")
        if st.button("Reset connection", key="ask_reset", disabled=not on):
            left_over = reset_connection()
            ui.md(f'<div class="note">{"Connection closed." if not left_over else "Connection closed; " + str(len(left_over)) + " child process(es) still running."}</div>')
    ui.row(left, right)
