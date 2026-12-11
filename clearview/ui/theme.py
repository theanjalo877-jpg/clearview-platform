"""Obsidian / emerald-teal / burnished-copper look, and small rendering helpers."""
from __future__ import annotations

import html
from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st

OBSIDIAN, TEAL, COPPER = "#07080A", "#14B8A6", "#C87D4B"
INK, MUTED, PANEL, LINE = "#E8EEF0", "#93A1A8", "#0E1114", "#1C2228"
SEVERITY = {"alert": ("Needs attention", COPPER), "watch": ("Watch", "#E0B062"), "ok": ("On track", TEAL),
            "unknown": ("Not enough data", MUTED)}

CSS = f"""
<style>
:root{{--ob:{OBSIDIAN};--teal:{TEAL};--cu:{COPPER};--ink:{INK};--muted:{MUTED};--panel:{PANEL};--line:{LINE}}}
.stApp{{background:radial-gradient(1200px 600px at 85% -10%,#0f2a28 0%,transparent 60%),var(--ob)}}
.block-container{{padding-top:1.2rem;max-width:1240px}}
h1,h2,h3,h4,h5,.cv-hero h2{{font-family:Sora,Inter,sans-serif!important;letter-spacing:-.025em;font-weight:650}}
html,body,.stApp,.stMarkdown,button,input,textarea,select{{font-feature-settings:"cv11","ss01","ss03";-webkit-font-smoothing:antialiased}}
.cv-kpi .v,.cv-badge .pct,[data-testid="stMetricValue"]{{font-family:Sora,Inter,sans-serif!important;font-variant-numeric:tabular-nums;letter-spacing:-.03em}}
[data-testid="stMetricValue"]{{font-weight:600}}
[data-testid="stMetricLabel"] p,.cv-kpi .t,.cv-steps b{{font-family:Inter,sans-serif;letter-spacing:.08em}}
code,.cv-hash{{font-family:'JetBrains Mono',monospace!important;font-size:.86em}}
[dir="rtl"]{{font-family:'IBM Plex Sans Arabic',Inter,sans-serif!important;line-height:1.9}}
.stTabs [data-baseweb="tab"] p{{font-family:Sora,Inter,sans-serif;font-weight:500;letter-spacing:-.01em}}
.cv-bar{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:10px 14px;margin:6px 0 2px;
  border-radius:14px;background:#0c0f12;border:1px solid var(--line)}}
.cv-bar b{{color:var(--ink)}} .cv-bar span{{color:var(--muted);font-size:13px}}
.cv-tag{{display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em;
  text-transform:uppercase;border:1px solid currentColor}}
.cv-badge{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 14px;border-radius:14px;margin:8px 0 14px;
  background:linear-gradient(90deg,#0f1d1c,#0c0f12);border:1px solid #1f3a37;color:var(--ink);font-size:14px}}
.cv-badge .pct{{font-size:22px;font-weight:800;color:var(--teal);margin-right:4px}}
.cv-badge svg{{margin:-6px 4px -6px -4px}}
.cv-badge .sep{{color:#3a4a50}}
.cv-kpi{{padding:4px 2px 2px}}
.cv-kpi .t{{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase}}
.cv-kpi .v{{color:var(--ink);font-size:30px;font-weight:800;letter-spacing:-.02em;margin:4px 0 2px}}
.cv-kpi .row{{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:64px}}
.cv-kpi svg{{flex:none;overflow:visible}}
div[data-testid="stVerticalBlockBorderWrapper"]{{transition:box-shadow .3s ease,border-color .3s ease}}
div[data-testid="stVerticalBlockBorderWrapper"]:hover{{box-shadow:0 0 0 1px #14B8A633,0 18px 40px -18px #14B8A655}}
.cv-sev-alert{{box-shadow:inset 3px 0 0 #C87D4B}}
.cv-kpi .h{{color:#C3CDD2;font-size:13.5px;line-height:1.5;min-height:3.2em}}
.cv-kpi .p{{color:var(--muted);font-size:11.5px;margin-top:6px}}
.cv-action{{display:flex;gap:12px;align-items:flex-start;padding:10px 12px;border-radius:12px;margin:6px 0;background:#0c1012;
  border-left:3px solid var(--cu)}}
.cv-action .n{{color:var(--cu);font-weight:800;min-width:1.4em}} .cv-action div{{color:var(--ink);font-size:14.5px;line-height:1.5}}
.cv-gap{{color:#C9B49F;font-size:13px;margin:3px 0}}
.cv-note{{color:var(--muted);font-size:12.5px;line-height:1.55}}
.cv-banner{{padding:10px 14px;border-radius:12px;margin:6px 0;font-size:14px;border:1px solid}}
.cv-banner.warn{{background:#1d140c;border-color:#5a3a22;color:#F1C9A8}}
.cv-banner.info{{background:#0b1a19;border-color:#1f4d48;color:#BFEDE6}}
.cv-hero{{padding:26px 4px 8px}}
.cv-hero h2{{font-size:clamp(28px,4vw,46px);line-height:1.05;margin:0 0 10px;color:var(--ink)}}
.cv-hero p{{color:#B7C3C8;font-size:16px;line-height:1.6;max-width:760px}}
.cv-steps{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0 4px}}
.cv-steps div{{background:#0c0f12;border:1px solid var(--line);border-radius:14px;padding:12px;color:#C3CDD2;font-size:13.5px}}
.cv-steps b{{color:var(--teal);display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;margin-bottom:4px}}
@media(max-width:760px){{.cv-steps{{grid-template-columns:1fr}}}}
div[data-testid="stExpander"] details{{border-color:var(--line)!important;background:#0b0e10}}
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def fmt_money(value, currency: str = "AED") -> str:
    if value is None:
        return "Unknown"
    value = Decimal(str(value))
    return f"{'−' if value < 0 else ''}{currency} {abs(value):,.0f}"


def kpi_value(kpi) -> str:
    if kpi.value is None:
        return "Unknown"
    if kpi.unit == "%":
        return f"{kpi.value}%"
    return fmt_money(kpi.value, kpi.unit)


def tag(severity: str) -> str:
    label, color = SEVERITY.get(severity, SEVERITY["unknown"])
    return f'<span class="cv-tag" style="color:{color}">{esc(label)}</span>'


def frame(rows: list[dict], columns: dict[str, str] | None = None) -> pd.DataFrame:
    """Display table. Decimals stay exact (shown as text-free numbers), dates as dates, unknowns as 'Unknown'."""
    if not rows:
        return pd.DataFrame()
    out = []
    for r in rows:
        item = {}
        for key, label in (columns or {k: k for k in r}).items():
            v = r.get(key)
            if isinstance(v, Decimal):
                v = float(v)
            elif isinstance(v, list):
                v = "; ".join(map(str, v))
            item[label] = v
        out.append(item)
    df = pd.DataFrame(out)
    for c in df.columns:
        if df[c].map(lambda x: isinstance(x, date)).any():
            df[c] = df[c].map(lambda x: x.strftime("%d %b %Y") if isinstance(x, date) else x)
    return df


def table(rows, columns=None, height=None):
    df = frame(rows, columns)
    if df.empty:
        st.caption("No rows.")
        return
    kwargs = {"height": height} if height else {}
    st.dataframe(df, hide_index=True, width="stretch", **kwargs)


# ---- inline SVG micro-graphics (no JS; scale with the card) -------------------------------

GLOW = ('<defs><filter id="g{id}" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.2" result="b"/>'
        '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '<linearGradient id="f{id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c}" stop-opacity=".45"/>'
        '<stop offset="1" stop-color="{c}" stop-opacity="0"/></linearGradient></defs>')
_uid = [0]


def _id() -> int:
    _uid[0] += 1
    return _uid[0]


def ring(pct: float, label: str = "", size: int = 58, color: str = TEAL) -> str:
    """Circular gauge with a soft glow (data completeness)."""
    i, r = _id(), 22
    circ = 2 * 3.14159 * r
    on = max(0.0, min(1.0, pct / 100)) * circ
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 56 56" aria-label="{esc(label)}">' + GLOW.format(id=i, c=color) +
            f'<circle cx="28" cy="28" r="{r}" fill="none" stroke="#1a2328" stroke-width="5"/>'
            f'<circle cx="28" cy="28" r="{r}" fill="none" stroke="{color}" stroke-width="5" stroke-linecap="round" '
            f'stroke-dasharray="{on:.1f} {circ:.1f}" transform="rotate(-90 28 28)" filter="url(#g{i})"/>'
            f'<text x="28" y="32" text-anchor="middle" font-size="12.5" font-weight="800" fill="{INK}">{pct:.0f}%</text></svg>')


def spark(values: list[float], buffer: float | None = None, w: int = 120, h: int = 44) -> str:
    """Forecast sparkline: teal area, copper buffer line, glowing low point."""
    if len(values) < 2:
        return ""
    i = _id()
    lo, hi = min(values + ([buffer] if buffer is not None else [])), max(values + ([buffer] if buffer is not None else []))
    span = (hi - lo) or 1
    pts = [(k / (len(values) - 1) * (w - 4) + 2, h - 4 - (v - lo) / span * (h - 10)) for k, v in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    low = min(range(len(values)), key=values.__getitem__)
    lc = COPPER if buffer is not None and values[low] < buffer else TEAL
    out = (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">' + GLOW.format(id=i, c=TEAL) +
           f'<polygon points="2,{h} {line} {w - 2},{h}" fill="url(#f{i})"/>'
           f'<polyline points="{line}" fill="none" stroke="{TEAL}" stroke-width="1.8" filter="url(#g{i})"/>')
    if buffer is not None:
        by = h - 4 - (buffer - lo) / span * (h - 10)
        out += f'<line x1="2" x2="{w - 2}" y1="{by:.1f}" y2="{by:.1f}" stroke="{COPPER}" stroke-dasharray="3 3" stroke-width="1"/>'
    x, y = pts[low]
    return out + f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{lc}" filter="url(#g{i})"/></svg>'


def aging(days_late: list[int], w: int = 120, h: int = 44) -> str:
    """Overdue ageing: 1–7, 8–30, 31+ days late, as glowing bars."""
    buckets = [sum(1 for d in days_late if 0 < d <= 7), sum(1 for d in days_late if 7 < d <= 30), sum(1 for d in days_late if d > 30)]
    if not any(buckets):
        return ""
    i, top = _id(), max(buckets)
    out = f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">' + GLOW.format(id=i, c=COPPER)
    for k, (n, lab) in enumerate(zip(buckets, ("≤7d", "8–30d", "31d+"))):
        bh = 0 if not n else 4 + n / top * (h - 18)
        x = 8 + k * 38
        col = [TEAL, "#E0B062", COPPER][k]
        out += (f'<rect x="{x}" y="{h - 12 - bh:.1f}" width="24" height="{bh:.1f}" rx="3" fill="{col}" filter="url(#g{i})" opacity=".9"/>'
                f'<text x="{x + 12}" y="{h - 2}" text-anchor="middle" font-size="8.5" fill="{MUTED}">{lab}</text>')
    return out + "</svg>"


def arc(value: float | None, threshold: float, worse_below: bool = True, w: int = 120, h: int = 64) -> str:
    """Half-gauge 0–100% with the user's threshold as a copper tick."""
    if value is None:
        return ""
    import math
    i = _id()
    cx, cy, r = w / 2, h - 8, min(w / 2 - 8, h - 14)

    def pt(p):
        a = math.pi * (1 - max(0.0, min(100.0, p)) / 100)
        return cx + r * math.cos(a), cy - r * math.sin(a)
    bad = value < threshold if worse_below else value > threshold
    col = COPPER if bad else TEAL
    x0, y0 = pt(0)
    x1, y1 = pt(100)
    xv, yv = pt(value)
    tx, ty = pt(threshold)
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">' + GLOW.format(id=i, c=col) +
            f'<path d="M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {x1:.1f},{y1:.1f}" fill="none" stroke="#1a2328" stroke-width="6" stroke-linecap="round"/>'
            f'<path d="M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {xv:.1f},{yv:.1f}" fill="none" stroke="{col}" stroke-width="6" stroke-linecap="round" filter="url(#g{i})"/>'
            f'<line x1="{cx + (tx - cx) * .78:.1f}" y1="{cy + (ty - cy) * .78:.1f}" x2="{cx + (tx - cx) * 1.18:.1f}" y2="{cy + (ty - cy) * 1.18:.1f}" '
            f'stroke="{COPPER}" stroke-width="2"/>'
            f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="9" fill="{MUTED}">limit {threshold:g}%</text></svg>')
