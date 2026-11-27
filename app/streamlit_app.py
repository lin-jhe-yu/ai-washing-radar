"""Minimal dashboard: native Streamlit charts from the CSV files in docs/figures/data. Needs no credentials and no network.

Run from the repository root:  streamlit run app/streamlit_app.py
Tabs: Overview, Trends (figures 14 to 16), Coverage and R&D (17, 18), Gap, events and the main test (19 to 21), Q&A evaluation (22).
Each tab shows the finding text of its figure from docs/results/eda_findings.md and the status tag (M = measured, E = estimate, A = assumed).
The dashboard describes how specific AI claims are; it never says that a company is washing or committing fraud.
"""
import os
import sys

import altair as alt
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data as D

st.set_page_config(page_title="AI-Washing Radar", layout="wide")


def finding(fig, findings):
    text, tag = findings.get(fig, ("(no finding text found)", "?"))
    st.caption(f"Figure {fig} finding (docs/results/eda_findings.md): {text}")
    st.caption(f"Status tag: {tag} (M measured, E estimate, A assumed)")


def overview(main, f14):
    st.header("AI-Washing Radar")
    st.write("The project does not accuse any company of fraud or of washing; it quantifies a gap between how specific a company's AI claims are and what its financials show. "
             "It is not sentiment analysis. The classifier measures how specific a claim is, not whether it is true. "
             f"The registered main test found no association between the gap and a later Item 4.02 filing and has low power: {main['events']} events and 54 companies. "
             "Numbers in the charts come from the CSV files in docs/figures/data; these two counts come from docs/results/gap_main_test.md.")
    a, b, c = st.columns(3)
    a.metric("AI sentences", f"{int(f14['total_sentences'].sum()):,}")
    b.metric("10-Ks with AI sentences", f"{int(f14['ten_ks_with_ai'].sum()):,}")
    c.metric("Main population (10-Ks)", "3,622")
    c.caption("source: docs/FACTS.md")
    st.subheader("What each tab shows")
    st.markdown("- **Trends**: AI sentences per 10-K, the mix of labels by section and year, and the share of concrete sentences (figures 14 to 16).\n"
                "- **Coverage and R&D**: how often XBRL values exist, and the distribution summary of R&D over revenue (figures 17 and 18).\n"
                "- **Gap, events and the main test**: the gap by year, event rates after AI and non-AI 10-Ks, and the registered main test (figures 19 to 21).\n"
                "- **Q&A evaluation**: correct answers of the question layer in two runs (figure 22).")


def trends(f14, f15, f16, findings):
    st.subheader("AI sentences per 10-K (figure 14)")
    finding(14, findings)
    st.line_chart(D.trend14(f14), x_label="Filing year", y_label="AI sentences (count)", height=480)
    st.caption("Lines: 25th percentile, median, 75th percentile and 95th percentile among 10-Ks with at least one AI sentence. 2026 is a partial year.")
    st.subheader("Labels by section and year (figure 15)")
    finding(15, findings)
    section = st.selectbox("Section", ["Business", "MD&A", "Risk Factors"])
    st.bar_chart(D.labels15(f15, section), x_label="Filing year", y_label="Share (percent)", height=480)
    st.subheader("Concrete share by year (figure 16)")
    finding(16, findings)
    st.line_chart(D.concrete16(f16), x_label="Filing year", y_label="Share (percent)", height=480)
    st.dataframe(D.teacher_ci16(f16), hide_index=True)
    st.caption("Concrete / (concrete + vague) in Business and MD&A, after routing; the table gives the teacher batch with Wilson 95% bounds. The cause of the decline is not separated.")


def coverage(f17, f18, findings):
    st.subheader("XBRL coverage (figure 17)")
    finding(17, findings)
    col = st.selectbox("Value", ["any_rd_pct", "any_capex_pct", "any_revenue_pct", "assets_pct"])
    st.line_chart(D.coverage17(f17, col), x_label="Filing year", y_label="10-Ks (percent)", height=480)
    st.subheader("R&D over revenue (figure 18)")
    finding(18, findings)
    s = D.stats18(f18)
    a, b, c, d = st.columns(4)
    a.metric("10-Ks with a ratio", f"{int(s['ten_ks_with_ratio']):,}")
    b.metric("Median ratio", f"{s['median']:.3f}")
    c.metric("Share above 1", f"{s['share_above_1_pct']:.1f}%")
    d.metric("Exactly zero", f"{int(s['ratio_zero']):,}")


def gap_tab(f19, f20, f21, findings):
    st.subheader("The gap by year (figure 19)")
    finding(19, findings)
    st.line_chart(D.gap19(f19), x_label="Filing year", y_label="Gap score", height=480)
    st.dataframe(D.rho19(f19), hide_index=True)
    st.subheader("Events after the 10-K (figure 20)")
    finding(20, findings)
    months = st.radio("Window after the 10-K filing date (months)", [12, 24], horizontal=True)
    st.bar_chart(D.events20(f20, months), x_label="Event", y_label="10-Ks (percent)", stack=False, height=480)
    st.dataframe(D.counts20(f20, months), hide_index=True)
    st.caption("Groups are not adjusted for year or company type.")
    st.subheader("Main test (figure 21)")
    finding(21, findings)
    m = D.main21(f21)
    st.metric("Odds ratio per 0.1 of gap", f"{m['odds_ratio']:.4f}")
    st.write(f"95% company-level bootstrap interval [{m['ci_low']:.4f}, {m['ci_high']:.4f}]; {m['ten_ks']:,} 10-Ks, {m['events']} events.")
    st.write("No association detected; only large associations could have been detected.")


def qa_tab(f22, findings):
    st.subheader("Q&A evaluation (figure 22)")
    finding(22, findings)
    tot = D.qa_totals(f22)
    a, b = st.columns(2)
    a.metric("Run 1", f"{tot['run 1'][0]} of {tot['run 1'][1]}")
    b.metric("Run 2", f"{tot['run 2'][0]} of {tot['run 2'][1]}")
    t = D.qa22(f22)
    g = t[["run 1", "run 2"]].copy()
    g.index = [f"{k} (n={int(q)})" for k, q in zip(t.index, t["questions"])]
    long = g.reset_index(names="type").melt(id_vars="type", var_name="run", value_name="correct")
    chart = alt.Chart(long).mark_bar().encode(
        y=alt.Y("type:N", title="Question type (n = questions)", sort=list(g.index), axis=alt.Axis(labelLimit=400)),
        yOffset="run:N", x=alt.X("correct:Q", title="Correct answers (count)", axis=alt.Axis(tickMinStep=1, format="d")), color=alt.Color("run:N", title="Run")).properties(height=300)
    st.altair_chart(chart)
    st.dataframe(t)
    st.write("Different setups; 25 questions written by the assistant; not a controlled comparison.")


def main():
    try:
        frames = {fig: D.load(fig) for fig in D.CSV_FILES}
        findings = D.load_findings()
    except D.DashboardDataError as e:
        st.error(f"Dashboard data problem: {e}")
        st.stop()
    t_over, t_trend, t_cov, t_gap, t_qa = st.tabs(["Overview", "Trends", "Coverage and R&D", "Gap, events and the main test", "Q&A evaluation"])
    with t_over:
        overview(D.main21(frames[21]), frames[14])
    with t_trend:
        trends(frames[14], frames[15], frames[16], findings)
    with t_cov:
        coverage(frames[17], frames[18], findings)
    with t_gap:
        gap_tab(frames[19], frames[20], frames[21], findings)
    with t_qa:
        qa_tab(frames[22], findings)


main()
