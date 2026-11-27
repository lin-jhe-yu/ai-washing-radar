"""Altair charts for the dashboard (app/streamlit_app.py). Pure functions: a DataFrame in, an Altair chart out; no Streamlit, no network.
Fixed colours: AI sentences, concrete and run 2 blue; no-AI sentences and run 1 grey; vague yellow; risk brown. No red or green."""
import altair as alt
import pandas as pd

BLUE, GREY, YELLOW, BROWN = "#2B6F97", "#8A8F98", "#E9C46A", "#B5651D"
TEXT, SECOND, BORDER = "#1F2933", "#52606D", "#E3E7EB"


def style(ch, orient="bottom", legend_fs=14):
    return (ch.configure(background="#FFFFFF").configure_view(stroke=None)
            .configure_axis(labelColor=SECOND, titleColor=TEXT, labelFontSize=14, titleFontSize=14, gridColor=BORDER, domainColor=BORDER, tickColor=BORDER)
            .configure_legend(labelColor=TEXT, titleColor=TEXT, labelFontSize=legend_fs, titleFontSize=14, orient=orient, symbolStrokeWidth=3, padding=2))


def _order(df, col):
    return list(dict.fromkeys(df[col]))


def lines(long, ytitle, domain, colors, dashes=None, height=360, xtitle="Filing year", styled=True, orient="bottom"):
    x = alt.X("year:N", sort=_order(long, "year"), title=xtitle, axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr="split(datum.label, '\\n')"))
    color = alt.Color("series:N", scale=alt.Scale(domain=domain, range=colors), title=None)
    enc = dict(x=x, y=alt.Y("value:Q", title=ytitle), color=color, tooltip=["year", "series", "value"])
    if dashes:
        enc["strokeDash"] = alt.StrokeDash("series:N", scale=alt.Scale(domain=domain, range=dashes), title=None)
    ch = alt.Chart(long).mark_line(point=True, strokeWidth=2.5).encode(**enc).properties(width="container", height=height)
    return style(ch, orient) if styled else ch


def chart14(long, height=360):
    dom = ["25th percentile", "median", "75th percentile", "95th percentile"]
    return lines(long, "AI sentences per 10-K (count)", dom, ["#9CC1D6", BLUE, "#1B4A66", "#6FA3C0"], [[4, 3], [1, 0], [4, 3], [1, 0]], height)


def chart15(long, height=360):
    dom = ["concrete", "vague", "risk"]
    ch = alt.Chart(long).mark_bar().encode(
        x=alt.X("year:N", sort=_order(long, "year"), title="Filing year (n = AI sentences)", axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr="split(datum.label, '\\n')")),
        y=alt.Y("value:Q", title="Share of AI sentences (percent)", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[BLUE, YELLOW, BROWN]), title=None, sort=dom),
        order=alt.Order("series:N", sort="descending"), tooltip=["year", "series", "value"]).properties(width="container", height=height)
    return style(ch)


def chart16(long, height=200):
    dom = ["All companies", "Fixed panel", "Teacher batch 1"]
    base = lines(long, "Concrete share (pct)", dom, [BLUE, "#7FB0CE", TEXT], [[1, 0], [5, 4], [1, 0]], height, styled=False)
    bars = alt.Chart(long.dropna(subset=["ci_low"])).mark_rule(color=TEXT, strokeWidth=1.5).encode(
        x=alt.X("year:N", sort=_order(long, "year")), y="ci_low:Q", y2="ci_high:Q")
    return style(alt.layer(base, bars), "top", legend_fs=13)  # 13 pt: with 14 the third legend entry is clipped


def chart17(long, height=200):
    return lines(long, "10-Ks with R&D (percent)", ["AI sentences", "No AI sentences"], [BLUE, GREY], None, height, orient="top")


def chart19(long, height=360):
    dom = ["25th percentile", "median", "75th percentile"]
    return lines(long, "Gap score (rank difference)", dom, ["#9CC1D6", BLUE, "#1B4A66"], [[4, 3], [1, 0], [4, 3]], height, "Filing year (n = 10-Ks)")


def chart20(long, height=200):
    dom = ["AI sentences", "No AI sentences"]
    ch = alt.Chart(long).mark_bar().encode(
        x=alt.X("event:N", sort=_order(long, "event"), title=None, axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr="split(datum.label, '\\n')")),
        xOffset=alt.XOffset("series:N", sort=dom), y=alt.Y("value:Q", title="10-Ks with event (pct)"),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[BLUE, GREY]), title=None, sort=dom),
        tooltip=["event", "series", "value"]).properties(width="container", height=height)
    return style(ch, "top")


XS = alt.Scale(domain=[0.8, 1.3], zero=False)


def chart21(f, height=220):
    x = alt.X("low:Q", title="Odds ratio per 0.1 of gap (line: 95% interval)", scale=XS, axis=alt.Axis(tickCount=6, format=".2f"))
    rule = alt.Chart(f).mark_rule(strokeWidth=4, color=BLUE).encode(x=x, x2="high:Q", y=alt.Y("label:N", title=None))
    point = alt.Chart(f).mark_point(size=220, filled=True, color=BLUE, opacity=1).encode(x=alt.X("odds_ratio:Q", scale=XS), y="label:N")
    ref = pd.DataFrame({"x": [1.0], "t": ["1 = no association"]})
    line = alt.Chart(ref).mark_rule(strokeDash=[6, 4], color=SECOND, strokeWidth=2).encode(x=alt.X("x:Q", scale=XS))
    txt = alt.Chart(ref).mark_text(align="right", dx=-6, dy=-70, color=SECOND, fontSize=13).encode(x=alt.X("x:Q", scale=XS), text="t:N")
    return style(alt.layer(line, txt, rule, point).properties(width="container", height=height))


def chart22(long, height=360):
    dom = ["Run 1", "Run 2"]
    ch = alt.Chart(long).mark_bar().encode(
        y=alt.Y("type:N", sort=_order(long, "type"), title="Question type (n = questions)", axis=alt.Axis(labelLimit=400)),
        yOffset=alt.YOffset("series:N", sort=dom),
        x=alt.X("value:Q", title="Correct answers (count)", axis=alt.Axis(tickMinStep=1, format="d")),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[GREY, BLUE]), title=None, sort=dom),
        tooltip=["type", "series", "value"]).properties(width="container", height=height)
    return style(ch)
