"""Dashboard, visual style "B": nine pages, one screen each, page #F5F5F7, soft white cards, a pale blue pill for the active navigation item.
Reads only the CSV files in docs/figures/data and docs/results/eda_findings.md; needs no credentials and no network.

Run from the repository root:  streamlit run app/streamlit_app.py
Pages (st.navigation, sidebar): Home (Overview), Data (figures 14, 17, 18), Trends (15, 16), Gap and events (19, 20), The gap (24, one dot per 10-K), Sentences (optional search page), The test (21), Q&A (22), Ask (optional chat page).
Each page: a title, a subtitle that states the finding (numbers checked against docs/results/eda_findings.md by the tests), a large chart in the left
card, a takeaway card on the right (2:1 row, equal heights), an optional caution banner, and status badges at the bottom of the right card.
The dashboard describes how specific AI claims are; it never says that a company is washing or committing fraud.
"""
import base64
import html
import os
import re
import sys
from types import SimpleNamespace

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ask_page as AP
import atlas_search as A
import charts as C
import data as D

LOGO_VARIANT = "small"   # "small" (assets/logo_small.svg, 28 px) or "full" (assets/logo.svg, 40 px)
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
LOGO_FILES = {"small": ("logo_small.svg", 28), "full": ("logo.svg", 40)}
TAB_ICON = os.path.join(ASSETS, "logo_small_64.png")   # 64 x 64 PNG made from logo_small.svg with sips

st.set_page_config(page_title="AI-Washing Radar", page_icon=TAB_ICON if os.path.isfile(TAB_ICON) else None, layout="wide", initial_sidebar_state="expanded")

FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
TAGS = {"M": "measured", "E": "estimated", "A": "assumed"}


def css():
    return """<style>
:root {--page: #F5F5F7; --side: #EDEEF1; --text: #1F2933; --sec: #52606D; --blue: #2B6F97; --pill: #E8F1F8;
       --shadow: 0 2px 12px rgba(31,41,51,0.06);}
html, body, .stApp, [data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"] {font-family: FONTSTACK; font-size: 15px; color: var(--text); background: var(--page);}
header[data-testid="stHeader"], footer, #MainMenu, [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"] {display: none !important;}
section[data-testid="stSidebar"] {background: var(--side); border-right: none; width: 248px !important; min-width: 248px !important;}
section[data-testid="stSidebar"] > div {width: 248px !important;}
[data-testid="stSidebarHeader"], [data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapsedControl"] {display: none !important;}
[data-testid="stSidebarContent"] {padding: 24px 16px;}
[data-testid="stSidebarNav"] {padding: 0; max-height: none;}
[data-testid="stSidebarContent"] {display: flex; flex-direction: column;}
[data-testid="stSidebarUserContent"] {order: -1; padding: 0; margin: 0; height: 72px; flex: none;}
[data-testid="stSidebarNavSeparator"] {display: none;}
[data-testid="stSidebarNav"] {order: 0;}
.brand {display: flex; align-items: center; gap: 8px; height: 48px; padding: 0 12px; margin: 0;}
.brand img {display: block; flex: none;}
.brand .bn {font-size: 16px; line-height: 20px; font-weight: 600; color: var(--text);}
.brand .bt {font-size: 12px; line-height: 16px; color: #52606D;}
[data-testid="stSidebarNav"] ul {padding: 0; margin: 0; gap: 4px;}
[data-testid="stSidebarNavLink"] {height: 40px; min-height: 40px; border-radius: 10px; margin: 0 0 4px 0; padding: 0 12px; color: var(--sec); font-size: 15px; background: transparent;}
[data-testid="stSidebarNavLink"] span {color: inherit; font-size: 15px;}
[data-testid="stSidebarNavLink"]:hover {background: rgba(31,41,51,0.04);}
[data-testid="stSidebarNavLink"][aria-current="page"] {background: var(--pill); color: var(--blue); font-weight: 600;}
[data-testid="stSidebarNavLink"][aria-current="page"] span {color: var(--blue); font-weight: 600;}
[data-testid="stMainBlockContainer"] {padding: 40px 32px 24px 32px; max-width: 1240px; width: 100%; margin: 0 auto; display: flex; flex-direction: column; box-sizing: border-box;}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {flex: 1 1 auto; display: flex; flex-direction: column; min-height: 0;}
.pt {font-size: 28px; line-height: 40px; font-weight: 700; color: var(--text);}
.ps {font-size: 15px; line-height: 24px; color: var(--sec); margin: 0 0 8px 0;}
.st-key-row {flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column;}
.st-key-row > [data-testid="stVerticalBlock"] {flex: 1 1 auto; display: flex; flex-direction: column;}
.st-key-row [data-testid="stHorizontalBlock"] {flex: 1 1 auto; align-items: stretch;}
.st-key-row [data-testid="stColumn"] {display: flex; flex-direction: column;}
.st-key-row [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {flex: 1 1 auto; display: flex; flex-direction: column;}
.st-key-card_l, .st-key-card_r {flex: 1 1 auto; background: #FFFFFF; border-radius: 20px; box-shadow: var(--shadow); padding: 24px; box-sizing: border-box;}
.st-key-card_l {justify-content: center;}
.st-key-card_r > [data-testid="stLayoutWrapper"] {margin-top: auto;}
[data-testid="stExpander"] {border: 1px solid #E3E7EB; border-radius: 12px; background: transparent; margin-top: 8px;}
[data-testid="stExpander"] summary {font-size: 15px; padding: 4px 12px;}
[data-testid="stExpander"] summary p {font-size: 15px;}
.tbl {border-collapse: collapse; width: 100%; font-size: 14px; margin: 4px 0 8px 0;}
.tbl th {text-align: right; font-weight: 600; color: var(--sec); padding: 2px 8px; border-bottom: 1px solid #E3E7EB;}
.tbl td {text-align: right; padding: 2px 8px; color: var(--text);}
.tbl th:first-child, .tbl td:first-child {text-align: left;}
[data-testid="stLayoutWrapper"]:has(> .st-key-row), .st-key-row > [data-testid="stLayoutWrapper"], .st-key-row [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] {flex: 1 1 auto; display: flex; flex-direction: column;}
.tbl.res {table-layout: fixed; font-size: 13px;}
.tbl.res th, .tbl.res td {padding: 4px 6px; vertical-align: top;}
.tbl.res td.s {text-align: left;}
.tbl.res th.s {text-align: left;}
.tbl.res .clamp {display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; line-height: 18px; max-height: 36px;}
.st-key-chips {gap: 4px;}
.st-key-chips button {min-height: 32px; padding: 2px 12px; font-size: 13px; width: 100%; justify-content: flex-start; text-align: left;}
.kpi {background: #FFFFFF; border-radius: 20px; box-shadow: var(--shadow); padding: 24px; height: 136px; box-sizing: border-box; margin-bottom: 16px;}
.kpi .v {font-size: 32px; line-height: 40px; font-weight: 700; color: var(--text);}
.kpi .l {font-size: 15px; line-height: 20px; color: var(--text);}
.kpi .s {font-size: 13px; line-height: 20px; color: var(--sec);}
.ct {font-size: 16px; line-height: 24px; font-weight: 700; color: var(--text); margin-bottom: 8px;}
.take {margin: 0 0 8px 0; padding-left: 24px;}
.take li {font-size: 15px; line-height: 24px; color: var(--text); margin-bottom: 8px;}
.k {font-size: 15px; line-height: 24px; font-weight: 700; color: var(--text);}
.banner {font-size: 15px; line-height: 24px; border-radius: 12px; padding: 8px 16px; margin: 8px 0;}
.caution {background: #FFF4D6; color: #7A5200;}
.result {background: #E8EEF3; color: var(--text);}
.note {font-size: 13px; line-height: 20px; color: var(--sec); margin-top: 8px;}
.stitle {font-size: 13px; line-height: 20px; font-weight: 600; color: var(--sec); margin: 8px 0 0 0;}
.foot {font-size: 13px; line-height: 20px; color: var(--sec); margin-top: 8px;}
.badges {font-size: 13px; line-height: 24px; color: var(--sec);}
.bd {display: inline-block; min-width: 20px; height: 20px; line-height: 18px; text-align: center; border-radius: 6px; font-size: 12px; font-weight: 700; margin: 0 4px 0 8px;}
.bd-M {background: transparent; color: #1F2933; border: 1px solid #C5CCD3;}
.bd-E {background: #FFF4D6; color: #7A5200; border: 1px solid #F1DFA6;}
.bd-A {background: transparent; color: #52606D; border: 1px solid #C5CCD3;}
</style>""".replace("FONTSTACK", FONT)


def logo_uri(variant=None):
    """The chosen logo as a data URI (the c2pa metadata block of the file is dropped); (uri, height in px)."""
    name, px = LOGO_FILES[variant or LOGO_VARIANT]
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        svg = re.sub(r"<metadata>.*?</metadata>", "", f.read(), flags=re.S)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii"), px


def brand():
    uri, px = logo_uri()
    st.sidebar.markdown(f'<div class="brand"><img src="{uri}" height="{px}" width="{px}" alt="AI-Washing Radar logo"><div><div class="bn">AI-Washing Radar</div>'
                        f'<div class="bt">Specificity of AI claims</div></div></div>', unsafe_allow_html=True)


def esc(t):
    return html.escape(t, quote=False)


@st.cache_data
def load_all():
    frames = {fig: D.load(fig) for fig in D.CSV_FILES}
    frames["by_year"] = D.main_test_by_year()
    return frames, D.load_findings()


def md(h):
    st.markdown(h, unsafe_allow_html=True)


def header(title, sub):
    md(f'<div class="pt">{esc(title)}</div><div class="ps">{esc(sub)}</div>')


def banner(text, kind):
    md(f'<div class="banner {kind}">{esc(text)}</div>')


def bullets(items):
    md('<ul class="take">' + "".join(f"<li>{esc(t)}</li>" for t in items) + "</ul>")


def badges(page, findings):
    figs = D.HEADLINES[page][1]
    tags = sorted({findings.get(f, ("", "?"))[1] for f in figs})
    parts = "".join(f'<span class="bd bd-{t}">{t}</span>{TAGS.get(t, "")}' for t in tags if t in TAGS)
    label = f"Figure {figs[0]}" if len(figs) == 1 else f"Figures {', '.join(str(f) for f in figs)}"
    with st.container(key="badges"):
        md(f'<div class="badges">{label}{parts}</div>')


def chart(ch):
    st.altair_chart(ch, theme=None)


def row(left, right):
    with st.container(key="row"):
        a, b = st.columns([2, 1], gap="medium")
        with a:
            with st.container(key="card_l"):
                left()
        with b:
            with st.container(key="card_r"):
                right()


def remember(name):
    """Stores the name of the page that is being shown, so that the Ask page can preselect the cards of the page the user came from."""
    st.session_state["last_page_name"] = name


PAGE_OBJS = {}


def link(name):
    if name in PAGE_OBJS:
        st.page_link(PAGE_OBJS[name], label=name)


def page_header(page):
    header(page, D.HEADLINES[page][0])


def home():
    remember("Home")
    fr, findings = load_all()
    m = D.main21(fr[21])
    header("Overview", "How specific are the AI claims in SEC filings, and does a gap to the financials relate to later outcomes?")
    cards = [(f"{int(fr[14]['total_sentences'].sum()):,}", "AI sentences", ""),
             (f"{int(fr[14]['ten_ks_with_ai'].sum()):,}", "10-Ks with AI sentences", ""),
             ("3,622", "Main population", "10-Ks"),
             (f"{m['events']}", "events", "from 54 companies"),
             (f"{m['odds_ratio']:.2f}", "Odds ratio per 0.1 of gap", f"[{m['ci_low']:.2f}, {m['ci_high']:.2f}]")]
    for col, (v, label, sub) in zip(st.columns(5, gap="small"), cards):
        col.markdown(f'<div class="kpi"><div class="v">{esc(v)}</div><div class="l">{esc(label)}</div><div class="s">{esc(sub)}</div></div>', unsafe_allow_html=True)

    def left():
        md('<div class="ct">Key finding</div>')
        chart(C.chart21(D.forest21(fr[21]), height=250))
        banner("No association detected; only large associations could have been detected.", "result")

    def right():
        md('<div class="ct">What this is / what it is not</div>')
        md('<div class="k">What this is</div>')
        bullets(["Measures how specific AI claims in 10-K filings are."])
        md('<div class="k">What it is not</div>')
        bullets(["A fraud detector.", "A sentiment analysis.", "A check of whether a claim is true."])
        badges("Home", findings)
    row(left, right)
    md('<div class="foot">Sources: docs/figures/data (sentence totals, odds ratio), docs/FACTS.md (main population 3,622; 54 companies).</div>')


def page_data():
    remember("Data")
    fr, findings = load_all()
    s = D.stats18(fr[18])
    page_header("Data")

    def left():
        chart(C.chart14(D.long14(fr[14])))

    def right():
        bullets(["Any R&D value: AI 10-Ks 52.8%, no-AI 10-Ks 31.2% (2022); 42.1% and 25.9% (2026).",
                 "10-Ks with AI text: 1,308 (2022), 3,840 (2026)."])
        md('<div class="stitle">10-Ks with any R&amp;D value (figure 17)</div>')
        chart(C.chart17(D.long17(fr[17])))
        with st.expander("R&D over revenue (figure 18)"):
            st.write(f"Median {s['median']:.3f}; {s['share_above_1_pct']:.1f}% of the 10-Ks with a ratio have R&D above revenue; {int(s['ten_ks_with_ratio']):,} 10-Ks with a ratio.")
        banner("2026 is a partial year.", "caution")
        badges("Data", findings)
    row(left, right)


def page_trends():
    remember("Trends")
    fr, findings = load_all()
    page_header("Trends")

    def left():
        chart(C.chart16(D.long16(fr[16])))
        md('<div class="note">The y axis does not start at zero (it runs from 30 to 65 percent). Business and MD&amp;A, after routing; teacher batch 1 is a labeled sample.</div>')

    def right():
        bullets(["2022: all companies 57.0%, fixed panel 59.1%, teacher batch 1 53.1%.",
                 "2026 in Business: 43.3% concrete, 44.6% vague."])
        section = st.radio("Section", ["Business", "MD&A", "Risk Factors"], horizontal=True, label_visibility="collapsed")
        chart(C.chart15(D.long15(fr[15], section)))
        banner("The cause is not separated: real change, student bias or sampling.", "caution")
        badges("Trends", findings)
    row(left, right)


def page_gap():
    remember("Gap and events")
    fr, findings = load_all()
    page_header("Gap and events")

    def left():
        chart(C.chart19(D.long19(fr[19])))

    def right():
        bullets(["Median gap 0.00 to 0.01; the two ranks are barely correlated (Spearman rho 0.049 to 0.143).",
                 "Item 4.02 within 12 months: 2.1% after AI 10-Ks, 2.3% after no-AI 10-Ks."])
        md('<div class="stitle">Share of 10-Ks with the event within 12 months (figure 20)</div>')
        chart(C.chart20(D.long20(fr[20], 12)))
        banner("Groups are not adjusted for year or company type.", "caution")
        badges("Gap and events", findings)
    row(left, right)


def page_the_gap():
    remember("The gap")
    fr, findings = load_all()
    page_header("The gap")
    years = D.years24(fr[24])

    def left():
        chosen = st.multiselect("Filing years", years, default=years, format_func=D.year_label, key="gap_years", label_visibility="collapsed")
        g = D.scatter24(fr[24], chosen)
        if len(g):
            chart(C.chart24(g, height=360))
        else:
            md('<div class="note">Select at least one filing year.</div>')

    def right():
        g = D.scatter24(fr[24], st.session_state.get("gap_years", years))
        stat = D.stats24(g)
        md('<div class="ct">How to read</div>')
        pts = f"{stat['points']:,} points; median {stat['median_n']:.0f} AI sentences per 10-K." if stat["points"] else "No points selected."
        bullets(["A dot is one 10-K: the rank of R&D over revenue (x) against the rank of how specific its AI claims are (y), both within the filing year.",
                 "Above the dashed diagonal the claims rank higher than the R&D intensity; below it the R&D intensity ranks higher.",
                 pts])
        banner("A high gap is not evidence that a claim is false: R&D may be booked elsewhere and many points rest on few AI sentences.", "caution")
        md('<div class="note">No company names appear on this page.</div>')
        badges("The gap", findings)
    row(left, right)


SENT_YEARS = [A.ALL, 2022, 2023, 2024, 2025, 2026]
SENT_SECTIONS = [A.ALL, "Business", "MD&A", "Risk Factors"]
SENT_LABELS = [A.ALL, "concrete", "vague", "risk"]


def results_table(rows):
    body = "".join(f'<tr><td>{esc(str(r["accession"]))}</td><td>{esc(str(r["year"]))}</td><td>{esc(str(r["section"]))}</td><td>{esc(str(r["final_label"]))}</td>'
                   f'<td class="s"><div class="clamp" title="{html.escape(str(r["snippet"]), quote=True)}">{esc(str(r["snippet"]))}</div></td></tr>' for r in rows)
    return ('<table class="tbl res"><colgroup><col style="width:25%"><col style="width:8%"><col style="width:15%"><col style="width:10%"><col style="width:42%"></colgroup>'
            f'<tr><th>Accession</th><th>Year</th><th>Section</th><th>Label</th><th class="s">Sentence</th></tr>{body}</table>')


def page_sentences():
    remember("Sentences")
    header("Sentences", "Search the AI sentences by year, section, label and word; one search, at most 5 results.")
    on = A.enabled()

    def left():
        with st.form("sentences_form", border=False):
            c1, c2, c3 = st.columns(3, gap="small")
            year = c1.selectbox("Year", SENT_YEARS)
            section = c2.selectbox("Section", SENT_SECTIONS)
            label = c3.selectbox("Label", SENT_LABELS)
            c4, c5 = st.columns([3, 1], gap="small", vertical_alignment="bottom")
            word = c4.text_input("Search word", max_chars=A.MAX_WORD)
            go = c5.form_submit_button("Search", disabled=not on)
        if go and on:
            total, rows = A.search_sentences(A.default_client_factory, year, section, label, word)
            st.session_state["sentences_result"] = {"total": total, "rows": rows, "word": bool(A.clean_word(word))}
        res = st.session_state.get("sentences_result") if on else None
        if res is None:
            md('<div class="note">' + ("Choose the filters and press Search." if on else "Search is not enabled.") + "</div>")
        elif res["total"] == "error":
            md(f'<div class="note">The search failed ({esc(str(res["rows"]))}).</div>')
        else:
            md(f'<div class="k">{res["total"]:,} {"matches" if res["word"] else "sentences"}</div>')
            if res["rows"]:
                md(results_table(res["rows"]))

    def right():
        md('<div class="ct">What this page does</div>')
        bullets(["One search on the Atlas Search index text_idx with the chosen filters, at most 5 results, read-only user."])
        md('<div class="note">Sentence text is quoted from public filings and can name companies or products. Labels describe how specific a sentence is, not whether it is true.</div>')
        if not on:
            banner("Not enabled: needs the read-only connection string in the environment. The rest of the dashboard works without it.", "caution")
    row(left, right)


def page_test():
    remember("The test")
    fr, findings = load_all()
    m = D.main21(fr[21])
    page_header("The test")

    def left():
        chart(C.chart21(D.forest21(fr[21]), height=340))
        md('<div class="k">How to read</div>')
        bullets(["The dot is the estimate; the line is the 95 percent interval.", "The dashed line at 1 means no association.",
                 "The interval includes 1, so no association was detected."])

    def right():
        bullets([f"Odds ratio per 0.1 of gap {m['odds_ratio']:.4f}, 95% company-level bootstrap interval [{m['ci_low']:.4f}, {m['ci_high']:.4f}].",
                 f"{m['ten_ks']:,} 10-Ks and {m['events']} events from 54 companies."])
        rows = "".join(f"<tr><td>{int(r.filing_year)}</td><td>{int(r.ten_ks):,}</td><td>{int(r.events)}</td></tr>" for r in fr["by_year"].itertuples())
        md(f'<div class="stitle">10-Ks and events by filing year (docs/results/gap_main_test.md)</div><table class="tbl"><tr><th>Filing year</th><th>10-Ks</th><th>Events</th></tr>{rows}</table>')
        banner("No association detected; only large associations could have been detected.", "result")
        badges("The test", findings)
    row(left, right)


def page_qa():
    remember("Q&A")
    fr, findings = load_all()
    tot = D.qa_totals(fr[22])
    page_header("Q&A")

    def left():
        chart(C.chart22(D.long22(fr[22]), height=440))

    def right():
        bullets([f"Correct answers of {tot['run 1'][1]}: run 1 {tot['run 1'][0]}, run 2 {tot['run 2'][0]}.",
                 "Run 2 by type: count 10/10, search count 4/4, company-year table 4/4, search examples 1/2, refusal 4/5.",
                 "Refusal answers were graded by the assistant first, then agreed by the owner."])
        banner("Different setups; 25 questions written by the assistant; not a controlled comparison.", "caution")
        badges("Q&A", findings)
    row(left, right)


def page_ask():
    AP.render(SimpleNamespace(header=header, md=md, banner=banner, bullets=bullets, row=row, esc=esc, link=link))


# (title, function, material icon, url path); Home is the default page and has an empty url path.
PAGE_DEFS = [("Home", home, ":material/home:", ""), ("Data", page_data, ":material/database:", "data"), ("Trends", page_trends, ":material/trending_up:", "trends"),
             ("Gap and events", page_gap, ":material/compare_arrows:", "gap-and-events"), ("The gap", page_the_gap, ":material/scatter_plot:", "the-gap"), ("Sentences", page_sentences, ":material/search:", "sentences"), ("The test", page_test, ":material/science:", "the-test"),
             ("Q&A", page_qa, ":material/forum:", "qa"), ("Ask", page_ask, ":material/chat:", "ask")]


def main():
    st.markdown(css(), unsafe_allow_html=True)
    brand()
    try:
        load_all()
    except D.DashboardDataError as e:
        st.error(f"Dashboard data problem: {e}")
        st.stop()
    pages = [st.Page(fn, title=t, icon=icon, default=True) if path == "" else st.Page(fn, title=t, icon=icon, url_path=path) for t, fn, icon, path in PAGE_DEFS]
    PAGE_OBJS.update({t: pg for (t, _, _, _), pg in zip(PAGE_DEFS, pages)})
    st.navigation(pages, position="sidebar").run()


main()
