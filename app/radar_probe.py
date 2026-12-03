"""Throwaway probe of the radar picker. Not a page of the dashboard.
Run from the repo root: ~/.venvs/dash/bin/streamlit run app/radar_probe.py
The page keeps its own list of selected card ids; the chart cannot be given a selection, so after every handled click the chart key changes."""
import os
import sys
import time

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radar as R

BLUE = "#1F5F86"
DOMAIN = 1.32
WIDE_PX = 440


def build(size, selected, badges, doc):
    """The layered Altair chart. size is the side of the square in px; names under the dots only when size >= 440."""
    rpx = size / 2 / DOMAIN                      # px of the outer ring
    dom = alt.Scale(domain=[-DOMAIN, DOMAIN])
    ax = dict(axis=None, scale=dom)
    X, Y = alt.X("x:Q", **ax), alt.Y("y:Q", **ax)
    pos = R.positions(doc)
    sel = set(selected)
    dots = pd.DataFrame([{"x": p["x"], "y": p["y"], "card_id": p["id"], "short": p["v"], "name": p["short"], "title": p["title"], "value": p["value"],
                          "kind": "can be recomputed" if p["has_recipe"] else "recorded result", "selected": p["id"] in sel,
                          "fill": BLUE if p["id"] in sel else "#FFFFFF"} for p in pos])
    base = alt.Chart(pd.DataFrame([{"x": 0.0, "y": 0.0}])).mark_circle(size=(2 * rpx) ** 2, color="#EAF1F6", opacity=0.55).encode(X, Y)
    layers = [base]
    for ring in R.RINGS:
        rows = pd.DataFrame(R.ring_points(ring))
        dash = [] if ring == 1.0 else [4, 4]
        layers.append(alt.Chart(rows).mark_line(color="#9DB5C6", strokeWidth=1, strokeDash=dash).encode(X, Y, order=alt.Order("i:Q")))
    seps = pd.DataFrame(R.sector_lines())
    layers.append(alt.Chart(seps).mark_rule(color="#C5D3DD", strokeWidth=1).encode(X, Y, x2="x2:Q", y2="y2:Q"))
    beams = dots[dots["selected"]][["x", "y"]].assign(x0=0.0, y0=0.0)
    if len(beams):
        layers.append(alt.Chart(beams).mark_rule(color=BLUE, strokeWidth=1.5, opacity=0.45).encode(x=alt.X("x0:Q", **ax), y=alt.Y("y0:Q", **ax), x2="x:Q", y2="y:Q"))
    name_sel = alt.selection_point(name="name", fields=["page_id"], on="click", clear=False)
    names = pd.DataFrame(R.page_label_positions(doc))
    layers.append(alt.Chart(names).mark_text(fontSize=12, fontWeight="bold", color="#35566B", cursor="pointer").encode(X, Y, text="name:N", tooltip=alt.value(None))
                  .add_params(name_sel))
    dot_sel = alt.selection_point(name="dot", fields=["card_id"], on="click", clear=False)
    layers.append(alt.Chart(dots).mark_circle(size=330, stroke=BLUE, strokeWidth=2, opacity=1, cursor="pointer")
                  .encode(X, Y, fill=alt.Fill("fill:N", scale=None), tooltip=["title:N", "value:N", "kind:N"]).add_params(dot_sel))
    layers.append(alt.Chart(dots).mark_text(fontSize=11, dy=19, color="#1A2B38").encode(X, Y, text="short:N"))
    if size >= WIDE_PX:
        layers.append(alt.Chart(dots).mark_text(fontSize=10, dy=31, color="#6B7783").encode(X, Y, text="name:N"))
    if badges:
        brows = pd.DataFrame([{"x": p["x"] + 0.06, "y": p["y"] + 0.06, "mark": "\u2713" if badges[p["id"]] == "match" else "-", "kind": badges[p["id"]]}
                              for p in pos if p["id"] in badges])
        colour = alt.Color("kind:N", scale=alt.Scale(domain=["match", "no_recipe"], range=[BLUE, "#8A96A0"]), legend=None)
        layers.append(alt.Chart(brows).mark_circle(size=170, stroke="#FFFFFF", strokeWidth=1).encode(X, Y, color=colour, tooltip=alt.value(None)))
        layers.append(alt.Chart(brows).mark_text(fontSize=11, color="#FFFFFF", fontWeight="bold").encode(X, Y, text="mark:N"))
    return alt.layer(*layers).properties(width=size, height=size).configure_view(stroke=None).configure(background="transparent")


def set_selection(ids):
    st.session_state["sel"] = list(ids)[: R.MAX_SELECTED]
    st.session_state["badges"] = {}


def main():
    st.set_page_config(page_title="Radar probe", layout="wide")
    ss = st.session_state
    ss.setdefault("sel", [])
    ss.setdefault("badges", {})
    ss.setdefault("n", 0)
    ss["runs"] = ss.get("runs", 0) + 1
    doc = R.load()
    st.markdown("**Radar probe** (throwaway; not a dashboard page)")
    c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 2])
    options = [340, 400, 440, 480, 520]
    wanted = st.query_params.get("size", "400")                      # ?size=480 sets the default
    size = c5.select_slider("Chart size (px)", options=options, value=int(wanted) if wanted.isdigit() and int(wanted) in options else 400)
    if c1.button("Clear", key="b_clear"):
        set_selection([])
    if c2.button("Preselect Overview", key="b_pre"):
        set_selection([c["id"] for c in doc["cards"] if c["page"] == "home"])
    if c3.button("Fake verify", key="b_fake"):
        ss["badges"] = R.fake_verify(ss["sel"], doc)
    if c4.button("Clear badges", key="b_cb"):
        ss["badges"] = {}
    left, right = st.columns([2, 1])
    with left:
        t0 = time.time()
        event = st.altair_chart(build(size, ss["sel"], ss["badges"], doc), width="content", on_select="rerun", key=f"radar_{ss['n']}")
        build_s = time.time() - t0
    with right:
        st.markdown(f'<div id="probe-sel">Selected ({len(ss["sel"])}): {", ".join(ss["sel"]) or "none"}</div>', unsafe_allow_html=True)
        st.markdown(f'<div id="probe-runs">script runs: {ss["runs"]}; chart key: radar_{ss["n"]}; build {build_s * 1000:.0f} ms</div>', unsafe_allow_html=True)
        st.markdown(f'<div id="probe-badges">badges: {ss["badges"]}</div>', unsafe_allow_html=True)
        st.markdown(f'<div id="probe-event">last event: {ss.get("last_event", "none")}</div>', unsafe_allow_html=True)
    selection = event.selection if event is not None else {}
    new, changed = R.apply_event(ss["sel"], selection, doc)
    if changed:
        ss["last_event"] = str({k: v for k, v in dict(selection).items() if v})
        ss["sel"] = new
        ss["badges"] = {}
        ss["n"] += 1
        st.rerun()


main()
