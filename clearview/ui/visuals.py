"""Plotly charts and the Three.js cash-flow sculpture."""
from __future__ import annotations

import plotly.graph_objects as go

from .theme import COPPER, INK, MUTED, TEAL

FONT = "Inter, 'IBM Plex Sans Arabic', system-ui, sans-serif"
DISPLAY = "Sora, Inter, sans-serif"
LAYOUT = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
              font=dict(family=FONT, color=INK, size=12.5),
              margin=dict(l=8, r=12, t=40, b=8),
              hoverlabel=dict(bgcolor="rgba(255,255,255,.97)", bordercolor="#E2E8F0", align="left",
                              font=dict(family=FONT, color=INK, size=12.5)),
              legend=dict(orientation="h", y=1.1, x=0, font=dict(color=MUTED, size=12), bgcolor="rgba(0,0,0,0)",
                          itemsizing="constant"),
              colorway=[TEAL, COPPER, "#2563EB", "#F59E0B", "#94A3B8"],
              separators=".,", transition=dict(duration=450, easing="cubic-in-out"))
AXIS = dict(showline=False, ticks="", color=MUTED, tickfont=dict(family=FONT, size=11.5, color=MUTED),
            title_font=dict(family=FONT, size=12, color=MUTED))
CONFIG = {"displaylogo": False, "displayModeBar": "hover",
          "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines"],
          "toImageButtonOptions": {"format": "png", "scale": 2}}


def _hover(day) -> str:
    lines = [f"{e.label}: {'+' if e.amount > 0 else '−'}{abs(e.amount):,.0f} <span style='color:{MUTED}'>[{e.source} r{e.row}]</span>"
             for e in day.events[:6]]
    if len(day.events) > 6:
        lines.append(f"… {len(day.events) - 6} more")
    return "<br>".join(lines) or "No dated movements"


def forecast_chart(fc, compare=None, frozen: dict | None = None, title: str = "") -> go.Figure:
    """Glowing step-line with gradient fill, shortfall zone, and money-in / money-out markers."""
    fig = go.Figure()
    x = [d.day for d in fc.days]
    y = [float(d.balance) for d in fc.days]
    lo = min(y + [0.0] + ([float(fc.buffer)] if fc.buffer is not None else []))
    if fc.buffer is not None:
        fig.add_hrect(y0=min(lo, 0) * 1.1 - 1, y1=float(fc.buffer), fillcolor=COPPER, opacity=.06, line_width=0, layer="below")
    for width, alpha in ((14, .06), (8, .12)):  # soft glow under the line
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(color=f"rgba(5,150,105,{alpha})", width=width, shape="hv"),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=y, name="Forecast balance", mode="lines", line=dict(color=TEAL, width=2.6, shape="hv"),
                             fill="tozeroy", fillgradient=dict(type="vertical", colorscale=[[0, "rgba(5,150,105,0)"],
                                                                                            [1, "rgba(5,150,105,0.28)"]]),
                             customdata=[_hover(d) for d in fc.days],
                             hovertemplate="%{x|%a %d %b}<br><b>%{y:,.0f} " + fc.currency + "</b><br>%{customdata}<extra></extra>"))
    for sign, name, color, symbol in ((1, "Money in", TEAL, "triangle-up"), (-1, "Money out", COPPER, "triangle-down")):
        pts = [(d.day, float(d.balance), sum(abs(float(e.amount)) for e in d.events if (e.amount > 0) == (sign > 0)))
               for d in fc.days if any((e.amount > 0) == (sign > 0) for e in d.events)]
        if pts:
            biggest = max(p[2] for p in pts)
            fig.add_trace(go.Scatter(x=[p[0] for p in pts], y=[p[1] for p in pts], mode="markers", name=name, hoverinfo="skip",
                                     marker=dict(symbol=symbol, color=color, size=[8 + 14 * p[2] / biggest for p in pts],
                                                 line=dict(color="#FFFFFF", width=1.5), opacity=.95)))
    if compare is not None:
        cy = [float(d.balance) for d in compare.days]
        fig.add_trace(go.Scatter(x=x, y=cy, mode="lines", line=dict(color="rgba(217,119,6,.18)", width=10, shape="hv"),
                                 hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=[d.day for d in compare.days], y=cy, name="With tested decision", mode="lines",
                                 line=dict(color=COPPER, width=2.4, dash="dot", shape="hv"),
                                 customdata=[_hover(d) for d in compare.days],
                                 hovertemplate="%{x|%a %d %b}<br><b>%{y:,.0f}</b> (scenario)<br>%{customdata}<extra></extra>"))
    if frozen:
        fig.add_trace(go.Scatter(x=[d["date"] for d in frozen["days"]], y=[float(d["balance"]) for d in frozen["days"]],
                                 name=f"Frozen {frozen.get('frozen_at', '')[:10]}", mode="lines",
                                 line=dict(color="#9AA7AD", width=1.5, dash="dash", shape="hv")))
    if fc.buffer is not None:
        fig.add_hline(y=float(fc.buffer), line=dict(color=COPPER, width=1.4, dash="dash"),
                      annotation_text=f"Your minimum buffer {fc.buffer:,.0f}", annotation_font=dict(family=DISPLAY, color=COPPER, size=12),
                      annotation_position="top left")
    low = fc.low
    fig.add_trace(go.Scatter(x=[low.day], y=[float(low.balance)], mode="markers", hoverinfo="skip", showlegend=False,
                             marker=dict(size=22, color="rgba(217,119,6,.25)", line=dict(color=COPPER, width=1.5))))
    fig.add_annotation(x=low.day, y=float(low.balance), text=f"Lowest {low.balance:,.0f}", showarrow=True, arrowcolor=COPPER,
                       font=dict(family=DISPLAY, color="#92400E", size=12.5), ay=44, bgcolor="rgba(255,247,237,.96)", bordercolor=COPPER,
                       borderpad=6, borderwidth=1, arrowwidth=1.2, arrowhead=0)
    fig.update_layout(**LAYOUT, height=420, title=dict(text=title, font=dict(family=DISPLAY, size=15, color=INK)),
                      hovermode="x unified")
    fig.update_xaxes(**AXIS, showgrid=False, showspikes=True, spikecolor="#94A3B8", spikethickness=1, spikedash="dot",
                     tickformat="%d %b", dtick=86400000 * 5)
    fig.update_yaxes(**AXIS, gridcolor="rgba(100,116,139,.14)", griddash="dot", tickformat=",.0f", tickprefix=f"{fc.currency} ",
                     zeroline=True, zerolinecolor="#CBD5E1")
    return fig


def margin_sculpture(rows: list[dict], floor: float) -> go.Figure:
    """3D: revenue × cost × computed margin %, one point per job, stems to the floor plane."""
    fig = go.Figure()
    for above in (True, False):
        pts = [r for r in rows if (float(r["margin_pct"]) >= floor) == above]
        if not pts:
            continue
        color = TEAL if above else COPPER
        for r in pts:
            fig.add_trace(go.Scatter3d(x=[float(r["revenue"])] * 2, y=[float(r["cost"])] * 2, z=[floor, float(r["margin_pct"])],
                                       mode="lines", line=dict(color=color, width=4), showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter3d(
            x=[float(r["revenue"]) for r in pts], y=[float(r["cost"]) for r in pts], z=[float(r["margin_pct"]) for r in pts],
            mode="markers", name=f"{'At or above' if above else 'Below'} {floor:g}% floor",
            marker=dict(size=[6 + min(14, float(r['revenue']) / 600) for r in pts], color=color, opacity=.92,
                        line=dict(color="#FFFFFF", width=1)),
            text=[f"{r['reference']} · {r.get('category') or ''}<br>{r['source']} row {r['row']}" for r in pts],
            hovertemplate="%{text}<br>Revenue %{x:,.0f} · Cost %{y:,.0f}<br><b>Margin %{z:.1f}%</b><extra></extra>"))
    xs = [float(r["revenue"]) for r in rows] or [0, 1]
    ys = [float(r["cost"]) for r in rows] or [0, 1]
    fig.add_trace(go.Mesh3d(x=[0, max(xs), max(xs), 0], y=[0, 0, max(ys), max(ys)], z=[floor] * 4, i=[0, 0], j=[1, 2], k=[2, 3],
                            color=COPPER, opacity=.13, hoverinfo="skip", showlegend=False))
    axis = dict(backgroundcolor="rgba(241,245,249,.7)", gridcolor="#E2E8F0", color=MUTED, showspikes=False, zeroline=False,
                tickfont=dict(family=FONT, size=10.5, color=MUTED), title_font=dict(family=DISPLAY, size=12, color=INK))
    fig.update_layout(**LAYOUT, height=480, scene=dict(xaxis=dict(title="Revenue", **axis), yaxis=dict(title="Cost", **axis),
                                                       zaxis=dict(title="Margin %", ticksuffix="%", **axis), bgcolor="rgba(0,0,0,0)",
                                                       camera=dict(eye=dict(x=1.6, y=-1.5, z=.9))))
    return fig


def margin_by_category(rows: list[dict]) -> go.Figure:
    """Per service line: a translucent revenue capsule with the cost capsule inside it; the gap is gross profit,
    labelled with the computed margin."""
    agg: dict[str, list[float]] = {}
    for r in rows:
        a = agg.setdefault(r.get("category") or "Uncategorised", [0.0, 0.0, 0])
        a[0] += float(r["revenue"])
        a[1] += float(r["cost"])
        a[2] += 1
    cats = sorted(agg, key=lambda c: agg[c][0] - agg[c][1])
    rev = [agg[c][0] for c in cats]
    cost = [agg[c][1] for c in cats]
    pct = [(r - c) / r * 100 if r else 0 for r, c in zip(rev, cost)]
    fig = go.Figure()
    fig.add_bar(y=cats, x=rev, orientation="h", name="Revenue", width=.62,
                marker=dict(color="rgba(5,150,105,.16)", line=dict(color=TEAL, width=1.4), cornerradius=10),
                customdata=[[agg[c][2], p] for c, p in zip(cats, pct)],
                hovertemplate="<b>%{y}</b><br>Revenue %{x:,.0f}<br>%{customdata[0]} jobs · margin %{customdata[1]:.1f}%<extra></extra>")
    fig.add_bar(y=cats, x=cost, orientation="h", name="Cost (unit × qty)", width=.3,
                marker=dict(color=COPPER, line=dict(width=0), cornerradius=6, opacity=.92),
                hovertemplate="<b>%{y}</b><br>Cost %{x:,.0f}<extra></extra>")
    top = max(rev or [1])
    for c, r, p in zip(cats, rev, pct):
        fig.add_annotation(y=c, x=r, xanchor="left", xshift=10, showarrow=False, text=f"<b>{p:.1f}%</b> margin",
                           font=dict(family=DISPLAY, size=12.5, color="#047857" if p >= 0 else "#B45309"))
    fig.update_layout(**{**LAYOUT, "margin": dict(l=min(220, 12 + 8 * max([len(c) for c in cats] or [8])), r=12, t=40, b=8)},
                      height=max(260, 70 * len(cats) + 90), barmode="overlay", bargap=.35)
    fig.update_xaxes(**AXIS, gridcolor="rgba(100,116,139,.14)", griddash="dot", tickformat=",.0f", range=[0, top * 1.22])
    fig.update_yaxes(**{**AXIS, "tickfont": dict(family=DISPLAY, size=12.5, color=INK)}, automargin=True, ticklabelstandoff=8)
    return fig
