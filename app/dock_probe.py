"""Throwaway probe of the sliding dock highlight. Not a page of the dashboard.
Run from the repo root (variant A is the default):
  DOCK_VARIANT=A ~/.venvs/dash/bin/streamlit run app/dock_probe.py   (the bar is written inside each page function)
  DOCK_VARIANT=B ~/.venvs/dash/bin/streamlit run app/dock_probe.py   (the bar is written once in the entry file after pg.run())
  DOCK_FADE=1 adds a 0.3 s fade-in of the new highlight instead of a slide (fallback test)."""
import os

import streamlit as st

VARIANT = os.environ.get("DOCK_VARIANT", "A").upper()
FADE = os.environ.get("DOCK_FADE", "") == "1"
ITEMS = [("One", "home", ""), ("Two", "database", "two"), ("Three", "forum", "three")]
PAGE_OBJS = {}
ITEM_W, GAP, PAD = 48, 6, 10

STATIC = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stHeader"] {display: none;}
.stApp {background: linear-gradient(180deg, #F4F8FB, #E3ECF3);}
.st-key-dock {position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); z-index: 1000; height: 60px; padding: 0 10px; gap: 6px; flex-wrap: nowrap !important;
  align-items: center; background: rgba(255,255,255,0.72); backdrop-filter: blur(14px); border: 1px solid rgba(31,95,134,0.12); border-radius: 22px;
  box-shadow: 0 8px 28px rgba(31,60,90,0.14); width: auto;}
.st-key-dock > [data-testid="stLayoutWrapper"] {width: 48px; flex: 0 0 48px;}
.st-key-dock > [data-testid="stLayoutWrapper"]:has(.st-key-dock_ind) {position: absolute; top: 8px; height: 44px; z-index: 0; pointer-events: none; transition: left 0.45s cubic-bezier(0.22, 1, 0.36, 1);}
.st-key-dock_ind {width: 48px; height: 44px; border-radius: 13px; background: rgba(79,140,176,0.20); border: 1px solid rgba(31,95,134,0.28); backdrop-filter: blur(6px); box-sizing: border-box;}
[class*="st-key-dock_i"]:not(.st-key-dock_ind) {width: 48px; height: 44px; position: relative; z-index: 1;}
[class*="st-key-dock_i"] a[data-testid="stPageLink-NavLink"] {width: 48px; height: 44px; min-height: 44px; padding: 0; justify-content: center; border-radius: 12px; background: transparent !important; color: #52616D;}
:is([class*="st-key-dock_i"], [class*="st-key-dock_on_"]) a[data-testid="stPageLink-NavLink"] [data-testid="stMarkdownContainer"] {display: none;}
:is([class*="st-key-dock_i"], [class*="st-key-dock_on_"]):not(.st-key-dock_ind) {width: 48px; height: 44px; position: relative; z-index: 1;}
:is([class*="st-key-dock_i"], [class*="st-key-dock_on_"]) a[data-testid="stPageLink-NavLink"] {width: 48px; height: 44px; min-height: 44px; padding: 0; justify-content: center; border-radius: 12px; background: transparent !important;}
[class*="st-key-dock_on_"] a[data-testid="stPageLink-NavLink"] {color: #1F5F86 !important; background: transparent !important;}
[data-testid="stMainBlockContainer"] {padding: 40px 50px 100px 50px;}
</style>
"""


def style_for(i):
    left = PAD + i * (ITEM_W + GAP)
    css = f'<style>.st-key-dock > [data-testid="stLayoutWrapper"]:has(.st-key-dock_ind) {{left: {left}px;}}</style>'
    if FADE:
        css += "<style>.st-key-dock_ind {animation: indfade 0.3s ease-out;} @keyframes indfade {from {opacity: 0;} to {opacity: 1;}}</style>"
        css = css.replace("transition: left 0.45s cubic-bezier(0.22, 1, 0.36, 1);", "")
    return css


def bar(current):
    st.markdown(STATIC + style_for(current), unsafe_allow_html=True)
    with st.container(horizontal=True, key="dock"):
        with st.container(key="dock_ind"):
            st.markdown("<span></span>", unsafe_allow_html=True)
        for i, (name, icon, _) in enumerate(ITEMS):
            with st.container(key=f"dock_on_i{i}" if i == current else f"dock_i{i}"):
                st.page_link(PAGE_OBJS[name], label=name, icon=f":material/{icon}:", help=name)


def content(i):
    st.markdown(f"## Dock probe, variant {VARIANT}: page {ITEMS[i][0]}")
    st.write("The highlight in the bar should glide to the item of this page.")


def make_page(i):
    def run():
        content(i)
        if VARIANT == "A":
            bar(i)
    run.__name__ = f"page_{i}"
    return run


def main():
    st.set_page_config(page_title="Dock probe", initial_sidebar_state="collapsed")
    pages = [st.Page(make_page(i), title=name, url_path=path, default=(path == "")) if path else st.Page(make_page(i), title=name, default=True)
             for i, (name, _, path) in enumerate(ITEMS)]
    PAGE_OBJS.update({name: pg for (name, _, _), pg in zip(ITEMS, pages)})
    pg = st.navigation(pages, position="hidden")
    pg.run()
    if VARIANT == "B":
        bar([name for name, _, _ in ITEMS].index(pg.title))


main()
