"""Plotly charts and the Three.js cash-flow sculpture."""
from __future__ import annotations

import plotly.graph_objects as go

from .theme import COPPER, INK, MUTED, OBSIDIAN, TEAL

LAYOUT = dict(paper_bgcolor=OBSIDIAN, plot_bgcolor=OBSIDIAN, font=dict(color=INK, size=12),
              margin=dict(l=10, r=10, t=36, b=10), hoverlabel=dict(bgcolor="#111518", font_color=INK),
              legend=dict(orientation="h", y=1.08, x=0, font=dict(color=MUTED)))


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
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(color=f"rgba(20,184,166,{alpha})", width=width, shape="hv"),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=y, name="Forecast balance", mode="lines", line=dict(color=TEAL, width=2.6, shape="hv"),
                             fill="tozeroy", fillgradient=dict(type="vertical", colorscale=[[0, "rgba(20,184,166,0)"],
                                                                                            [1, "rgba(20,184,166,0.28)"]]),
                             customdata=[_hover(d) for d in fc.days],
                             hovertemplate="%{x|%a %d %b}<br><b>%{y:,.0f} " + fc.currency + "</b><br>%{customdata}<extra></extra>"))
    for sign, name, color, symbol in ((1, "Money in", TEAL, "triangle-up"), (-1, "Money out", COPPER, "triangle-down")):
        pts = [(d.day, float(d.balance), sum(abs(float(e.amount)) for e in d.events if (e.amount > 0) == (sign > 0)))
               for d in fc.days if any((e.amount > 0) == (sign > 0) for e in d.events)]
        if pts:
            biggest = max(p[2] for p in pts)
            fig.add_trace(go.Scatter(x=[p[0] for p in pts], y=[p[1] for p in pts], mode="markers", name=name, hoverinfo="skip",
                                     marker=dict(symbol=symbol, color=color, size=[8 + 14 * p[2] / biggest for p in pts],
                                                 line=dict(color="#07080A", width=1.5), opacity=.95)))
    if compare is not None:
        cy = [float(d.balance) for d in compare.days]
        fig.add_trace(go.Scatter(x=x, y=cy, mode="lines", line=dict(color="rgba(200,125,75,.18)", width=10, shape="hv"),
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
                      annotation_text=f"Your minimum buffer {fc.buffer:,.0f}", annotation_font_color=COPPER,
                      annotation_position="top left")
    low = fc.low
    fig.add_trace(go.Scatter(x=[low.day], y=[float(low.balance)], mode="markers", hoverinfo="skip", showlegend=False,
                             marker=dict(size=22, color="rgba(200,125,75,.25)", line=dict(color=COPPER, width=1.5))))
    fig.add_annotation(x=low.day, y=float(low.balance), text=f"Lowest {low.balance:,.0f}", showarrow=True, arrowcolor=COPPER,
                       font=dict(color=COPPER), ay=40, bgcolor="rgba(20,13,8,.85)", bordercolor=COPPER, borderpad=4)
    fig.update_layout(**LAYOUT, height=400, title=dict(text=title, font=dict(size=14, color=MUTED)), hovermode="x unified")
    fig.update_xaxes(showgrid=False, color=MUTED, showspikes=True, spikecolor="#2a3a3a", spikethickness=1)
    fig.update_yaxes(gridcolor="#13181c", color=MUTED, tickformat=",.0f", zeroline=True, zerolinecolor="#2a3138")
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
                        line=dict(color="#0b0d0f", width=1)),
            text=[f"{r['reference']} · {r.get('category') or ''}<br>{r['source']} row {r['row']}" for r in pts],
            hovertemplate="%{text}<br>Revenue %{x:,.0f} · Cost %{y:,.0f}<br><b>Margin %{z:.1f}%</b><extra></extra>"))
    xs = [float(r["revenue"]) for r in rows] or [0, 1]
    ys = [float(r["cost"]) for r in rows] or [0, 1]
    fig.add_trace(go.Mesh3d(x=[0, max(xs), max(xs), 0], y=[0, 0, max(ys), max(ys)], z=[floor] * 4, i=[0, 0], j=[1, 2], k=[2, 3],
                            color=COPPER, opacity=.13, hoverinfo="skip", showlegend=False))
    axis = dict(backgroundcolor=OBSIDIAN, gridcolor="#1a2026", color=MUTED, showspikes=False)
    fig.update_layout(**LAYOUT, height=460, scene=dict(xaxis=dict(title="Revenue", **axis), yaxis=dict(title="Cost", **axis),
                                                       zaxis=dict(title="Margin %", **axis), bgcolor=OBSIDIAN,
                                                       camera=dict(eye=dict(x=1.6, y=-1.5, z=.9))))
    return fig


def margin_by_category(rows: list[dict]) -> go.Figure:
    agg: dict[str, list[float]] = {}
    for r in rows:
        a = agg.setdefault(r.get("category") or "Uncategorised", [0.0, 0.0])
        a[0] += float(r["revenue"])
        a[1] += float(r["cost"])
    cats = sorted(agg, key=lambda c: -(agg[c][0] - agg[c][1]))
    fig = go.Figure()
    fig.add_bar(x=cats, y=[agg[c][0] for c in cats], name="Revenue", marker_color=TEAL)
    fig.add_bar(x=cats, y=[agg[c][1] for c in cats], name="Cost (unit × qty)", marker_color=COPPER)
    fig.update_layout(**LAYOUT, height=340, barmode="group")
    fig.update_yaxes(gridcolor="#161b20", tickformat=",.0f")
    return fig
