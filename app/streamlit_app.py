"""Dashboard: six pages, one screen each, light theme. Reads only the CSV files in docs/figures/data and docs/results/eda_findings.md;
needs no credentials and no network.

Run from the repository root:  streamlit run app/streamlit_app.py
Pages (sidebar): Home, Data (figures 14, 17, 18), Trends (15, 16), Gap and events (19, 20), The test (21), Q&A (22).
Each page has a headline that states the finding (numbers checked against docs/results/eda_findings.md by the tests), a large chart on the left,
a card with takeaways on the right, an optional caution banner, and a status badge (M measured, E estimate, A assumed).
The dashboard describes how specific AI claims are; it never says that a company is washing or committing fraud.
"""
import html
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charts as C
import data as D

st.set_page_config(page_title="AI-Washing Radar", layout="wide")

CSS = """<style>
.stApp {background: #F7F8FA; color: #1F2933;}
.block-container {padding-top: 2.2rem; padding-bottom: 0.3rem; max-width: 100%;}
header[data-testid="stHeader"] {background: transparent;}
section[data-testid="stSidebar"] {background: #1F2D3D; min-width: 200px !important; width: 200px !important;}
section[data-testid="stSidebar"] * {color: #FFFFFF !important;}
div[data-testid="stVerticalBlockBorderWrapper"] {background: #FFFFFF; border-color: #E3E7EB; border-radius: 10px;}
.headline {font-size: 22px; font-weight: 700; line-height: 1.3; margin-bottom: 0.7rem; color: #1F2933;}
.badge {display: inline-block; font-size: 14px; font-weight: 600; border-radius: 6px; padding: 1px 8px; margin-left: 6px; vertical-align: middle;}
.badge-M {background: #1F2933; color: #FFFFFF; border: 1px solid #1F2933;}
.badge-E {background: #E9C46A; color: #7A5200; border: 1px solid #E9C46A;}
.badge-A {background: transparent; color: #52606D; border: 1px solid #8A8F98;}
.take {margin: 0 0 0.5rem 0; padding-left: 1.2rem;}
.take li {font-size: 15px; line-height: 1.4; margin-bottom: 6px; color: #1F2933;}
.banner {font-size: 15px; line-height: 1.4; border-radius: 8px; padding: 8px 12px; margin: 6px 0;}
.caution {background: #FFF4D6; color: #7A5200;}
.result {background: #E8EEF3; color: #1F2933;}
.small-title {font-size: 14px; font-weight: 600; color: #52606D; margin: 4px 0 0 0;}
.mc {background: #FFFFFF; border: 1px solid #E3E7EB; border-radius: 10px; padding: 12px 14px;}
.mc .v {font-size: 28px; font-weight: 700; color: #1F2933; line-height: 1.2;}
.mc .l {font-size: 14px; color: #1F2933;}
.mc .s {font-size: 14px; color: #52606D;}
</style>"""


def esc(t):
    return html.escape(t, quote=False)


def badge(fig, tag):
    return f'<span class="badge badge-{tag}">Figure {fig}: {tag}</span>'


def banner(text, kind):
    st.markdown(f'<div class="banner {kind}">{esc(text)}</div>', unsafe_allow_html=True)


def bullets(items):
    st.markdown('<ul class="take">' + "".join(f"<li>{esc(t)}</li>" for t in items) + "</ul>", unsafe_allow_html=True)


def chart(ch):
    st.altair_chart(ch, theme=None)


def layout(name, findings, hero, items, caution=None, result=None, small=None, small_title=None):
    text, figs = D.HEADLINES[name]
    badges = "".join(badge(f, findings.get(f, ("", "?"))[1]) for f in figs)
    st.markdown(f'<div class="headline">{esc(text)}{badges}</div>', unsafe_allow_html=True)
    left, right = st.columns([5, 4], gap="medium")
    with left:
        with st.container(border=True):
            hero()
    with right:
        with st.container(border=True):
            bullets(items)
            if small is not None:
                if small_title:
                    st.markdown(f'<div class="small-title">{esc(small_title)}</div>', unsafe_allow_html=True)
                small()
            if caution:
                banner(caution, "caution")
            if result:
                banner(result, "result")
            with st.expander("Finding text (docs/results/eda_findings.md)"):
                for f in figs:
                    st.write(f"Figure {f}: {findings.get(f, ('(no finding text found)', '?'))[0]}")


def home(f14, f21):
    m = D.main21(f21)
    st.markdown('<div class="headline">AI-Washing Radar: how specific are the AI claims in SEC filings, and does a gap to the financials relate to later outcomes?</div>', unsafe_allow_html=True)
    cards = [(f"{int(f14['total_sentences'].sum()):,}", "AI sentences", "source: docs/figures/data"),
             (f"{int(f14['ten_ks_with_ai'].sum()):,}", "10-Ks with AI sentences", "source: docs/figures/data"),
             ("3,622", "Main population (10-Ks)", "source: docs/FACTS.md"),
             (f"{m['events']}", "events from 54 companies", "source: docs/FACTS.md"),
             (f"{m['odds_ratio']:.2f}", f"Odds ratio per 0.1 of gap [{m['ci_low']:.2f}, {m['ci_high']:.2f}]", "source: docs/figures/data")]
    for col, (v, label, src) in zip(st.columns(5), cards):
        col.markdown(f'<div class="mc"><div class="v">{esc(v)}</div><div class="l">{esc(label)}</div><div class="s">{esc(src)}</div></div>', unsafe_allow_html=True)
    st.markdown("&nbsp;", unsafe_allow_html=True)
    with st.container(border=True):
        bullets(["The project does not accuse any company of fraud or of washing; it quantifies a gap between how specific a company's AI claims are and what its financials show.",
                 "It is not sentiment analysis.",
                 "The classifier measures how specific a claim is, not whether it is true.",
                 "The registered main test found no association between the gap and a later Item 4.02 filing, and it has low power."])
        banner("Low power: 61 events from 54 companies; a small effect could not have been detected.", "caution")
        st.markdown('<div class="small-title">Pages: Data (figures 14, 17, 18), Trends (15, 16), Gap and events (19, 20), The test (21), Q&A (22).</div>', unsafe_allow_html=True)


def page_data(fr, findings):
    s = D.stats18(fr[18])

    def hero():
        chart(C.chart14(D.long14(fr[14])))

    def small():
        chart(C.chart17(D.long17(fr[17])))
    layout("Data", findings, hero, [
        "AI sentences per 10-K with at least one: median 2 (2022) to 9 (2026).",
        "Any R&D value, AI against no-AI 10-Ks: 52.8% against 31.2% (2022), 42.1% against 25.9% (2026).",
        f"R&D over revenue: median {s['median']:.3f}; {s['share_above_1_pct']:.1f}% of 10-Ks with positive revenue have R&D above revenue."],
        caution="2026 is a partial year.", small=small, small_title="10-Ks with any R&D value, by filing year (figure 17)")


def page_trends(fr, findings):
    def hero():
        section = st.radio("Section", ["Business", "MD&A", "Risk Factors"], horizontal=True)
        chart(C.chart15(D.long15(fr[15], section), height=320))

    def small():
        chart(C.chart16(D.long16(fr[16])))
    layout("Trends", findings, hero, [
        "Concrete share (concrete among concrete plus vague, Business and MD&A, after routing): all companies 57.0% (2022) to 48.4% (2026); fixed panel 59.1% to 52.5%.",
        "Teacher batch 1: 53.1% to 40.1% (n = 196 and 177 sentences, bars are Wilson 95% intervals).",
        "2026 in Business: 43.3% concrete and 44.6% vague; Risk Factors: 84.9% risk."],
        caution="The cause of the decline is not separated: real change, student bias or sampling.", small=small, small_title="Concrete share, Business and MD&A, after routing (figure 16)")


def page_gap(fr, findings):
    def hero():
        chart(C.chart19(D.long19(fr[19])))

    def small():
        chart(C.chart20(D.long20(fr[20], 12)))
    layout("Gap and events", findings, hero, [
        "The gap is centred on zero by construction (ranks within the year): median 0.00 to 0.01.",
        "The two ranks are barely correlated: Spearman rho 0.049 to 0.143.",
        "Item 4.02 within 12 months: 2.1% after AI 10-Ks against 2.3% after no-AI 10-Ks (174 of 8342 against 372 of 15979)."],
        caution="Groups are not adjusted for year or company type.", small=small, small_title="Share of 10-Ks with the event within 12 months (figure 20)")


def page_test(fr, findings):
    m = D.main21(fr[21])

    def hero():
        chart(C.chart21(D.forest21(fr[21]), height=300))
    layout("The test", findings, hero, [
        f"Odds ratio per 0.1 of gap {m['odds_ratio']:.4f}, 95% company-level bootstrap interval [{m['ci_low']:.4f}, {m['ci_high']:.4f}].",
        f"{m['ten_ks']:,} 10-Ks and {m['events']} events from 54 companies; the interval includes 1.",
        "A null result is reported as it is: the test could only have detected large associations."],
        result="No association detected; only large associations could have been detected.")


def page_qa(fr, findings):
    tot = D.qa_totals(fr[22])

    def hero():
        chart(C.chart22(D.long22(fr[22])))
    layout("Q&A", findings, hero, [
        f"Correct answers of {tot['run 1'][1]}: run 1 {tot['run 1'][0]}, run 2 {tot['run 2'][0]}.",
        "Run 2 by type: count 10/10, search count 4/4, company-year table 4/4, search examples 1/2, refusal 4/5.",
        "Refusal answers were graded by the assistant first, then agreed by the owner."],
        caution="Different setups; 25 questions written by the assistant; not a controlled comparison.")


def main():
    st.markdown(CSS, unsafe_allow_html=True)
    try:
        fr = {fig: D.load(fig) for fig in D.CSV_FILES}
        findings = D.load_findings()
    except D.DashboardDataError as e:
        st.error(f"Dashboard data problem: {e}")
        st.stop()
    with st.sidebar:
        st.markdown("**AI-Washing Radar**")
        name = st.radio("Page", D.PAGES, label_visibility="collapsed")
        st.caption("Measures how specific AI claims are; it does not judge whether a claim is true.")
    if name == "Home":
        home(fr[14], fr[21])
    elif name == "Data":
        page_data(fr, findings)
    elif name == "Trends":
        page_trends(fr, findings)
    elif name == "Gap and events":
        page_gap(fr, findings)
    elif name == "The test":
        page_test(fr, findings)
    else:
        page_qa(fr, findings)


main()
