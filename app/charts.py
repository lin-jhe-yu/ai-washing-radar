"""Altair charts for the dashboard (app/streamlit_app.py). Pure functions: a DataFrame in, an Altair chart out; no Streamlit, no network.
Fixed colours: AI sentences, concrete and run 2 blue; no-AI sentences and run 1 grey; vague yellow; risk brown. No red or green.
Theme: 14 px labels, light horizontal grid lines, line width 2.5, rounded bar ends. Series that have two or three lines carry direct labels at the
line ends instead of a legend; the labels are nudged apart when they are closer than 16 px (an estimate: the plot height is not known to Python)."""
import math

import altair as alt
import pandas as pd

import radar as R

BLUE, GREY, YELLOW, BROWN = "#2B6F97", "#8A8F98", "#E9C46A", "#B5651D"
TEXT, SECOND, BORDER, GRID = "#1F2933", "#52606D", "#E3E7EB", "#EEF1F4"
FS = 14
LINE_W = 2.5
SPLIT = "split(replace(datum.label, ' (', '\\n('), '\\n')"   # "2026 (partial)" and "2022\nn=5,589" become several lines


def style(ch, orient="bottom", fs=FS):
    return (ch.configure(background="#FFFFFF").configure_view(stroke=None)
            .configure_axis(labelColor=SECOND, titleColor=TEXT, labelFontSize=fs, titleFontSize=fs, gridColor=GRID, domain=False, ticks=False,
                            labelPadding=6, titlePadding=10)
            .configure_axisX(grid=False)
            .configure_legend(labelColor=TEXT, titleColor=TEXT, labelFontSize=fs, titleFontSize=fs, orient=orient, symbolStrokeWidth=3, padding=2))


def _order(df, col):
    return list(dict.fromkeys(df[col]))


def nudge(values, lo, hi, plot_px, min_gap=16):
    """Pixel offsets (positive = down) that keep labels at least min_gap px apart; values are the end values of the series, any order."""
    span = (hi - lo) or 1.0
    pos = {i: (v - lo) / span * plot_px for i, v in enumerate(values)}            # pixels above the baseline
    order = sorted(pos, key=lambda i: -pos[i])                                      # top label first
    shift = {i: 0.0 for i in pos}
    last = None
    for i in order:
        p = pos[i]
        if last is not None and last - p < min_gap:
            shift[i] = p - (last - min_gap)   # move down by this many px
            p = last - min_gap
        last = p
    return [round(shift[i], 1) for i in range(len(values))]


def lines(long, ytitle, domain, colors, dashes=None, height=380, xtitle="Filing year", ydomain=None, direct=None, orient="bottom", legend_columns=None,
          widths=None, yticks=None, yformat=None, extras=(), labels=None, right_pad=12, fs=FS, fill=False, end_room=False):
    """Line chart. direct: None for a legend, or a format string such as '{s} {v:.1f}%' for labels at the line ends (no legend).
    widths: stroke width per series; yticks: tick values; extras: more layers (for example error bars); labels: {series: format} that replaces
    direct for one series (a newline in the format makes a second line)."""
    years = _order(long, "year")
    yscale = alt.Scale(domain=ydomain, clamp=True, nice=False) if ydomain else alt.Scale(zero=True)
    # end_room: one empty category after the last year holds the direct labels inside the plot, so that the plot fills the width
    # (a text label outside the plot makes Vega shrink the plot by more than the label needs)
    xorder = {"scale": alt.Scale(domain=years + [" "])} if end_room else {"sort": years}
    x = alt.X("year:N", title=xtitle, axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr=SPLIT), **xorder)
    axis_kw = {k: v for k, v in (("values", yticks), ("format", yformat)) if v}
    axis = alt.Axis(**axis_kw)
    y = alt.Y("value:Q", title=ytitle, scale=yscale, axis=axis)
    color = alt.Color("series:N", scale=alt.Scale(domain=domain, range=colors), title=None, legend=None if direct else alt.Legend(title=None, orient=orient, columns=legend_columns or 0))
    enc = dict(x=x, y=y, color=color, tooltip=["year", "series", "value"])
    if dashes:
        enc["strokeDash"] = alt.StrokeDash("series:N", scale=alt.Scale(domain=domain, range=dashes), legend=None)
    if widths:
        enc["strokeWidth"] = alt.StrokeWidth("series:N", scale=alt.Scale(domain=domain, range=widths), sort=domain, legend=None)
    base = alt.Chart(long).mark_line(point=alt.OverlayMarkDef(filled=True, size=55)).encode(**enc)
    base = base.mark_line(point=alt.OverlayMarkDef(filled=True, size=55), strokeWidth=LINE_W) if not widths else base
    props = dict(width="container", height="container" if fill else height)       # fill: the height comes from the wrapper (CSS) and height is only the estimate for the label offsets
    if not direct:
        return style(base.properties(**props), orient, fs)
    last = long[long["year"] == years[-1]].reset_index(drop=True)
    vals = last["value"].tolist()
    lo, hi = (ydomain if ydomain else (0.0, max(vals) * 1.08))
    plot_px = max(height - 70, 60)
    if fill:                                   # the plot height is not known here: the labels keep their true position and are moved apart by a fixed number of pixels
        order = sorted(range(len(vals)), key=lambda i: -vals[i])
        pix = {i: (-8 if rank == 0 else 8) for rank, i in enumerate(order)} if len(vals) == 2 else {i: 0 for i in range(len(vals))}
        last["ypos"] = vals
    else:
        last["ypos"] = [v - dy / plot_px * (hi - lo) for v, dy in zip(vals, nudge(vals, lo, hi, plot_px))]   # moved down in data units
    texts = [(labels or {}).get(s, direct).format(s=s, v=v).split("\n") for s, v in zip(last["series"], last["value"])]
    last["label"] = [t[0] for t in texts]
    last["label2"] = [t[1] if len(t) > 1 else "" for t in texts]
    enc_t = dict(x=alt.X("year:N", **xorder), y=alt.Y("ypos:Q", scale=yscale), color=alt.Color("series:N", scale=alt.Scale(domain=domain, range=colors), legend=None))
    if fill:
        txts = [alt.Chart(last.iloc[[i]]).mark_text(align="left", dx=10, dy=pix[i], fontSize=fs, fontWeight="bold").encode(text="label:N", **enc_t) for i in range(len(last))]
    else:
        txts = [alt.Chart(last).mark_text(align="left", dx=10, fontSize=fs, fontWeight="bold").encode(text="label:N", **enc_t)]
    layers = [base, *extras, *txts]
    if (last["label2"] != "").any():
        layers.append(alt.Chart(last[last["label2"] != ""]).mark_text(align="left", dx=10, dy=18, fontSize=fs, fontWeight="bold").encode(text="label2:N", **enc_t))
    return style(alt.layer(*layers).properties(padding={"left": 8, "right": right_pad, "top": 12, "bottom": 8}, **props), "bottom", fs)


def chart14(long, height=440):
    dom = ["25th percentile", "median", "75th percentile", "95th percentile"]
    return lines(long, "AI sentences per 10-K (count)", dom, ["#8DB8D3", BLUE, "#1B4A66", "#5B9BC0"], [[4, 3], [1, 0], [4, 3], [1, 0]], height, direct="{s}")


def chart15(long, height=215):
    dom = ["concrete", "vague", "risk"]
    ch = alt.Chart(long).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("year:N", sort=_order(long, "year"), title="Filing year", axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr=SPLIT)),
        y=alt.Y("value:Q", title="Share of AI sentences (percent)", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[BLUE, YELLOW, BROWN]), title=None, sort=dom, legend=alt.Legend(orient="top", title=None)),
        order=alt.Order("series:N", sort="descending"), tooltip=["year", "series", "value"]).properties(width="container", height=height)
    return style(ch, "top")


def chart16(long, height=440):
    """Concrete share by year; the y axis runs from 30 to 65, not from zero (the page says so). Teacher batch 1 carries Wilson 95% bars."""
    dom = ["All companies", "Fixed panel", "Teacher batch 1"]
    yscale = alt.Scale(domain=(30, 65), clamp=True, nice=False)
    ci = long.dropna(subset=["ci_low"])
    bars = alt.Chart(ci).mark_errorbar(ticks=True, color="#4A5568", thickness=1.5, size=8).encode(
        x=alt.X("year:N", sort=_order(long, "year")), y=alt.Y("ci_low:Q", scale=yscale, title="Concrete share (percent)"), y2="ci_high:Q")
    return lines(long, "Concrete share (percent)", dom, [BLUE, "#7FB0CE", "#4A5568"], [[1, 0], [5, 4], [2, 4]], height, ydomain=(30, 65), direct="{s} {v:.1f}%",
                 widths=[2.5, 2.5, 2], yticks=list(range(30, 70, 5)), extras=[bars], labels={"Teacher batch 1": "Teacher batch 1\n(about 200 sentences a year)"}, right_pad=12)


def chart17(long, height=200):
    return lines(long, "10-Ks (percent)", ["AI sentences", "No AI sentences"], [BLUE, GREY], None, height, orient="top", legend_columns=1)  # a legend: the card is too narrow for end labels


def chart19(long, height=440):
    dom = ["25th percentile", "median", "75th percentile"]
    ticks = [round(-0.3 + 0.1 * i, 1) for i in range(7)]
    return lines(long, "Gap score (rank difference)", dom, ["#8DB8D3", BLUE, "#1B4A66"], [[4, 3], [1, 0], [4, 3]], height, "Filing year (n = 10-Ks)", ydomain=(-0.3, 0.3),
                 direct="{s}", yticks=ticks, yformat=".1f")


def chart20(long, height=200):
    dom = ["AI sentences", "No AI sentences"]
    ch = alt.Chart(long).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("event:N", sort=_order(long, "event"), title=None, axis=alt.Axis(labelAngle=0, labelLimit=200, labelExpr=SPLIT)),
        xOffset=alt.XOffset("series:N", sort=dom), y=alt.Y("value:Q", title="10-Ks with the event (percent)", scale=alt.Scale(zero=True)),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[BLUE, GREY]), title=None, sort=dom, legend=alt.Legend(orient="top", title=None)),
        tooltip=["event", "series", "value"]).properties(width="container", height=height)
    return style(ch, "top")


XS = alt.Scale(domain=[0.8, 1.3], zero=False)


def chart21(f, height=300, compact=False, fs=FS, fill=False):
    """Forest plot of the main test. compact: no y label, no axis titles, ticks 0.90 to 1.20 (the Overview page)."""
    if compact:
        x = alt.X("low:Q", title=None, scale=XS, axis=alt.Axis(values=[0.9, 1.0, 1.1, 1.2], format=".2f", grid=True))
        yenc = alt.Y("label:N", title=None, axis=None)
    else:
        x = alt.X("low:Q", title="Odds ratio per 0.1 of gap (line: 95% interval)", scale=XS, axis=alt.Axis(tickCount=6, format=".2f", grid=True))
        yenc = alt.Y("label:N", title=None)
    rule = alt.Chart(f).mark_rule(strokeWidth=4, color=BLUE, strokeCap="round").encode(x=x, x2="high:Q", y=yenc)
    point = alt.Chart(f).mark_point(size=260, filled=True, color=BLUE, opacity=1).encode(x=alt.X("odds_ratio:Q", scale=XS), y=yenc)
    ref = pd.DataFrame({"x": [1.0], "t": ["1 = no association"]})
    line = alt.Chart(ref).mark_rule(strokeDash=[6, 4], color=SECOND, strokeWidth=2).encode(x=alt.X("x:Q", scale=XS))
    txt = alt.Chart(ref).mark_text(align="right", baseline="top", dx=-6, color=SECOND, fontSize=fs).encode(x=alt.X("x:Q", scale=XS), y=alt.value(2), text="t:N")
    return style(alt.layer(line, txt, rule, point).properties(width="container", height="container" if fill else height), "bottom", fs)


def chart22(long, height=440):
    dom = ["Run 1", "Run 2"]
    ch = alt.Chart(long).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("type:N", sort=_order(long, "type"), title="Question type (n = questions)", axis=alt.Axis(labelLimit=400)),
        yOffset=alt.YOffset("series:N", sort=dom),
        x=alt.X("value:Q", title="Correct answers (count)", axis=alt.Axis(tickMinStep=1, format="d", grid=True), scale=alt.Scale(zero=True)),
        color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=[GREY, BLUE]), title=None, sort=dom),
        tooltip=["type", "series", "value"]).properties(width="container", height=height)
    return style(ch)


YEAR_BLUES = ["#9ECAE1", "#6BAED6", "#3182BD", "#08519C", "#08306B"]   # light to dark, 2022 to 2026
YEAR_DOMAIN = ["2022", "2023", "2024", "2025", "2026 (partial)"]


def chart24(g, height=330):
    """Figure 24: one dot per 10-K, x rank of R&D over revenue, y rank of specificity, ranks within the filing year; dashed diagonal where the ranks are equal."""
    rank = alt.Scale(domain=[0, 1], nice=False)
    ax = alt.Axis(values=[0, 0.25, 0.5, 0.75, 1], format=".2f", grid=True)
    pts = alt.Chart(g).mark_circle(size=16, opacity=0.35).encode(
        x=alt.X("rank_rd_over_revenue:Q", scale=rank, axis=ax, title="Rank of R&D over revenue within the filing year (0 = lowest, 1 = highest)"),
        y=alt.Y("rank_specificity:Q", scale=rank, axis=ax, title="Rank of specificity of AI claims (0 to 1)"),
        color=alt.Color("year:N", scale=alt.Scale(domain=YEAR_DOMAIN, range=YEAR_BLUES), title=None, sort=YEAR_DOMAIN,
                        legend=alt.Legend(orient="top", title=None, symbolOpacity=1, symbolSize=90)),
        tooltip=[alt.Tooltip("year:N", title="Filing year"), alt.Tooltip("n:Q", title="AI sentences (n)"), alt.Tooltip("gap:Q", title="Gap", format=".2f")])
    diag = alt.Chart(pd.DataFrame({"a": [0.0, 1.0], "b": [0.0, 1.0]})).mark_line(strokeDash=[6, 4], color=SECOND, strokeWidth=1.5).encode(
        x=alt.X("a:Q", scale=rank), y=alt.Y("b:Q", scale=rank))
    return style(alt.layer(pts, diag).properties(width="container", height=height), "top")


RADAR_DOMAIN = 1.32
RADAR_MOCKUP = 472.0                      # px: the size of the mock-up the dot sizes come from
HILITE_PATH = "M-1,0A1,0.625 0 1,0 1,0A1,0.625 0 1,0 -1,0Z"      # a flat ellipse for the small white highlight of a dot


def _glass(light, dark):
    """A radial gradient fill for a dot: centre at 35 percent x and 30 percent y of the dot, radius 75 percent."""
    return alt.Gradient(gradient="radial", stops=[alt.GradientStop(color=light, offset=0), alt.GradientStop(color=dark, offset=1)],
                        x1=0.35, y1=0.3, x2=0.35, y2=0.3, r1=0, r2=0.75)


def radar_chart(selected_ids, badges=None, size=440, doc=None):
    """The context radar of the Ask page: a fixed square (show it with width="content"; the axes must stay equal). Layers: base circle, three rings
    (the inner two dashed), six sector separators, page names (field page_id, a selection named "name"), beams to the selected dots, glass-sphere dots
    (a radial gradient: unselected white to light blue with a #4F8CB0 outline, selected light to dark blue with a #17476A outline) with a small white
    highlight, value labels, one invisible layer on top that carries the click selection named "dot" (field card_id) and the tooltip, and badges. The
    selected look comes from the data, not from the Vega selection. No card names (they touch). Dot sizes scale with size / 472."""
    blue, outline, outline_sel = "#1F5F86", "#4F8CB0", "#17476A"
    rpx = size / 2 / RADAR_DOMAIN
    k = size / RADAR_MOCKUP
    area_u, area_s = (2 * 8.5 * k) ** 2, (2 * 10.5 * k) ** 2          # a Vega circle has the diameter sqrt(size)
    ax = dict(axis=None, scale=alt.Scale(domain=[-RADAR_DOMAIN, RADAR_DOMAIN]))
    X, Y = alt.X("x:Q", **ax), alt.Y("y:Q", **ax)
    sel = set(selected_ids)
    pos = R.positions(doc)
    dots = pd.DataFrame([{"x": p["x"], "y": p["y"], "card_id": p["id"], "short": p["v"], "title": p["title"], "value": p["value"],
                          "kind": "can be recomputed" if p["has_recipe"] else "recorded result", "selected": p["id"] in sel,
                          "label_color": blue if p["id"] in sel else TEXT} for p in pos])
    on, off = dots[dots["selected"]], dots[~dots["selected"]]
    layers = [alt.Chart(pd.DataFrame([{"x": 0.0, "y": 0.0}])).mark_circle(size=(2 * rpx) ** 2, color="#EAF1F6", opacity=0.55).encode(X, Y)]
    for ring in R.RINGS:
        layers.append(alt.Chart(pd.DataFrame(R.ring_points(ring))).mark_line(color="#9DB5C6", strokeWidth=1, strokeDash=[] if ring == 1.0 else [4, 4])
                      .encode(X, Y, order=alt.Order("i:Q")))
    layers.append(alt.Chart(pd.DataFrame(R.sector_lines())).mark_rule(color="#C5D3DD", strokeWidth=1).encode(X, Y, x2="x2:Q", y2="y2:Q"))
    beams = pd.DataFrame(R.beam_rows(selected_ids, doc))
    if len(beams):
        layers.append(alt.Chart(beams).mark_rule(color="rgba(31,95,134,0.40)", strokeWidth=1.5, strokeDash=[5, 4])
                      .encode(x=alt.X("x0:Q", **ax), y=alt.Y("y0:Q", **ax), x2="x:Q", y2="y:Q"))
    name_sel = alt.selection_point(name="name", fields=["page_id"], on="click", clear=False)
    layers.append(alt.Chart(pd.DataFrame(R.page_label_positions(doc))).mark_text(fontSize=12, fontWeight="bold", color="#35566B", cursor="pointer")
                  .encode(X, Y, text="name:N", tooltip=alt.value(None)).add_params(name_sel))
    for frame, area, light, dark, edge, hi_opacity in ((off, area_u, "#FFFFFF", "#D3E5F1", outline, 0.8), (on, area_s, "#6AA6CC", blue, outline_sel, 0.35)):
        if len(frame):
            layers.append(alt.Chart(frame).mark_circle(size=area, fill=_glass(light, dark), stroke=edge, strokeWidth=1.6, opacity=1).encode(X, Y, tooltip=alt.value(None)))
    for frame, area, hi_opacity in ((off, area_u, 0.8), (on, area_s, 0.35)):
        if len(frame):
            r = math.sqrt(area) / 2
            layers.append(alt.Chart(frame).mark_point(shape=HILITE_PATH, filled=True, size=max(8.0, 40.0 * r / 8.5), color="#FFFFFF", opacity=hi_opacity, strokeWidth=0,
                                                       xOffset=-2.6 * r / 8.5, yOffset=-3.2 * r / 8.5).encode(X, Y, tooltip=alt.value(None)))
    layers.append(alt.Chart(dots).mark_text(fontSize=11, fontWeight="bold", dy=19).encode(X, Y, text="short:N", color=alt.Color("label_color:N", scale=None), tooltip=alt.value(None)))
    dot_sel = alt.selection_point(name="dot", fields=["card_id"], on="click", clear=False)
    layers.append(alt.Chart(dots).mark_circle(size=area_s, color="#FFFFFF", opacity=0.01, cursor="pointer")
                  .encode(X, Y, tooltip=["title:N", "value:N", "kind:N"]).add_params(dot_sel))
    rows = R.badge_rows(badges, doc)
    if rows:
        b = pd.DataFrame(rows)
        layers.append(alt.Chart(b).mark_circle(size=170, stroke="#FFFFFF", strokeWidth=1).encode(X, Y, fill=alt.Fill("fill:N", scale=None), tooltip=alt.value(None)))
        layers.append(alt.Chart(b).mark_text(fontSize=11, fontWeight="bold").encode(X, Y, text="symbol:N", color=alt.Color("mark:N", scale=None), tooltip=alt.value(None)))
    return alt.layer(*layers).properties(width=size, height=size).configure_view(stroke=None).configure(background="transparent")
