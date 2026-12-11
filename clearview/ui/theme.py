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
h1,h2,h3{{letter-spacing:-.02em}}
.cv-bar{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:10px 14px;margin:6px 0 2px;
  border-radius:14px;background:#0c0f12;border:1px solid var(--line)}}
.cv-bar b{{color:var(--ink)}} .cv-bar span{{color:var(--muted);font-size:13px}}
.cv-tag{{display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em;
  text-transform:uppercase;border:1px solid currentColor}}
.cv-badge{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 14px;border-radius:14px;margin:8px 0 14px;
  background:linear-gradient(90deg,#0f1d1c,#0c0f12);border:1px solid #1f3a37;color:var(--ink);font-size:14px}}
.cv-badge .pct{{font-size:22px;font-weight:800;color:var(--teal);margin-right:4px}}
.cv-badge .sep{{color:#3a4a50}}
.cv-kpi{{padding:4px 2px 2px}}
.cv-kpi .t{{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase}}
.cv-kpi .v{{color:var(--ink);font-size:30px;font-weight:800;letter-spacing:-.02em;margin:4px 0 2px}}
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
