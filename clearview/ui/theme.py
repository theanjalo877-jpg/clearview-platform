"""Boardroom light look (alabaster, obsidian navy, emerald / cobalt / amber), and small rendering helpers."""
from __future__ import annotations

import html
from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st

# Swiss-editorial fintech: a #EEF2F6 stone canvas, navy hero surfaces with borderless white planes, obsidian-navy text. Meaning is carried by
# colour, always the same: cobalt = bank cash today · emerald = confirmed inflows and operating profit ·
# violet = delayed insurance / credit receivables (31-90 days) · amber = bills, loans and payroll ·
# crimson = a cash dip below zero.
NAVY, WHITE, ALABASTER = "#0F172A", "#FFFFFF", "#EEF2F6"   # warm stone-slate page canvas
EMERALD, COBALT, AMBER = "#047857", "#1D4ED8", "#D97706"
VIOLET, CRIMSON = "#6D28D9", "#DC2626"
SEMANTIC = {"bank": COBALT, "inflow": EMERALD, "receivable": VIOLET, "commitment": AMBER, "deficit": CRIMSON}
OBSIDIAN, TEAL, COPPER = ALABASTER, EMERALD, AMBER          # older names, kept for existing callers
INK, MUTED, PANEL, LINE = NAVY, "#64748B", WHITE, "#E2E8F0"
SEVERITY = {"alert": ("Needs attention", AMBER), "watch": ("Watch", "#B45309"), "ok": ("On track", EMERALD),
            "unknown": ("Not enough data", MUTED)}

CSS = f"""
<style>
:root{{--navy:{NAVY};--em:{EMERALD};--co:{COBALT};--am:{AMBER};--ink:{INK};--muted:{MUTED};--panel:{PANEL};--line:{LINE};
  --alab:{ALABASTER};--teal:{EMERALD};--cu:{AMBER};--vi:{VIOLET};--cr:{CRIMSON};
  --plane:0 1px 2px rgba(15,23,42,.04),0 8px 28px -12px rgba(15,23,42,.14);
  --plane-hi:0 1px 2px rgba(15,23,42,.05),0 22px 48px -20px rgba(15,23,42,.24)}}
.stApp{{background:var(--alab);color:var(--ink)}}
.block-container{{padding-top:1.2rem;max-width:1240px}}
h1,h2,h3,h4,h5,.cv-hero h2{{font-family:Sora,Inter,sans-serif!important;letter-spacing:-.025em;font-weight:650;color:var(--navy)}}
html,body,.stApp,.stMarkdown,button,input,textarea,select{{font-feature-settings:"cv11","ss01","ss03";-webkit-font-smoothing:antialiased}}
.cv-kpi .v,.cv-badge .pct,[data-testid="stMetricValue"],.cv-num{{font-family:Sora,Inter,sans-serif!important;
  font-variant-numeric:tabular-nums;letter-spacing:-.03em}}
[data-testid="stMetricValue"]{{font-weight:600}}
[data-testid="stMetricLabel"] p,.cv-kpi .t,.cv-steps b{{font-family:Inter,sans-serif;letter-spacing:.08em}}
code,.cv-hash{{font-family:'JetBrains Mono',monospace!important;font-size:.86em}}
[dir="rtl"]{{font-family:'IBM Plex Sans Arabic',Inter,sans-serif!important;line-height:1.9}}
.stTabs [data-baseweb="tab"] p{{font-family:Sora,Inter,sans-serif;font-weight:500;letter-spacing:-.01em}}
.cv-bar{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:10px 14px;margin:6px 0 2px;
  border-radius:14px;background:var(--panel);border:1px solid var(--line);box-shadow:0 1px 2px #0F172A0D}}
.cv-bar b{{color:var(--ink)}} .cv-bar span{{color:var(--muted);font-size:13px}}
.cv-tag{{display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em;
  text-transform:uppercase;border:1px solid currentColor;background:#fff}}
.cv-badge{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 14px;border-radius:14px;margin:8px 0 14px;
  background:var(--panel);border:1px solid var(--line);color:var(--ink);font-size:14px;box-shadow:0 1px 2px #0F172A0D}}
.cv-badge .pct{{font-size:22px;font-weight:800;color:var(--em);margin-right:4px}}
.cv-badge svg{{margin:-6px 4px -6px -4px}}
.cv-badge .sep{{color:#CBD5E1}}
.cv-kpi{{padding:4px 2px 2px}}
.cv-kpi .t{{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase}}
.cv-kpi .v{{color:var(--ink);font-size:30px;font-weight:800;letter-spacing:-.02em;margin:4px 0 2px}}
.cv-kpi .row{{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:64px}}
.cv-kpi svg{{flex:none;overflow:visible}}
div[data-testid="stVerticalBlockBorderWrapper"]{{transition:box-shadow .3s ease,border-color .3s ease;background:var(--panel)}}
div[data-testid="stVerticalBlockBorderWrapper"]:hover{{box-shadow:0 0 0 1px #1D4ED822,0 18px 40px -22px #0F172A40}}
.cv-kpi .h{{color:#334155;font-size:13.5px;line-height:1.5;min-height:3.2em}}
.cv-kpi .p{{color:var(--muted);font-size:11.5px;margin-top:6px}}
.cv-action{{display:flex;gap:12px;align-items:flex-start;padding:10px 12px;border-radius:12px;margin:6px 0;background:#FFFBF2;
  border:1px solid #FDE7C2;border-left:3px solid var(--am)}}
.cv-action .n{{color:var(--am);font-weight:800;min-width:1.4em}} .cv-action div{{color:var(--ink);font-size:14.5px;line-height:1.5}}
.cv-gap{{color:#7C5A1E;font-size:13px;margin:3px 0}}
.cv-bd{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:14px 16px;margin:10px 0 6px}}
.cv-bd .h{{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}} .cv-bd .h b{{font-size:16px;color:var(--ink)}}
.cv-bd .src{{color:var(--muted);font-size:12px}}
.cv-bd .chips{{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 2px}}
.cv-bd .chips span{{font-size:12px;padding:3px 9px;border-radius:99px}}
.cv-bd .chips .ok{{background:#ECFDF5;color:#065F46}} .cv-bd .chips .bad{{background:#FEF2F2;color:#991B1B}}
.cv-bd .hl{{margin:8px 0;color:#1E293B;font-size:14.5px;line-height:1.5}}
.cv-bd .tots{{display:flex;flex-wrap:wrap;gap:10px;margin:6px 0 10px}}
.cv-bd .tots .t{{background:var(--alab);border-radius:12px;padding:8px 12px;min-width:120px}}
.cv-bd .tots .l{{font-size:11.5px;color:var(--muted);font-weight:600}}
.cv-bd .tots .n{{font-family:Sora,Inter,sans-serif;font-size:19px;font-weight:700;color:var(--navy)}}
.cv-bd .by{{font-size:12px;color:var(--muted);font-weight:600;margin:4px 0}}
.cv-bars .b{{display:grid;grid-template-columns:minmax(90px,1.3fr) 3fr 6.5em 3.2em;gap:10px;align-items:center;font-size:13px;margin:4px 0}}
.cv-bars .nm{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#334155}}
.cv-bars .tr{{height:9px;border-radius:9px;background:#EEF2F7;overflow:hidden}}
.cv-bars .tr i{{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,#1D4ED8,#0EA5E9)}}
.cv-bars .v{{font-variant-numeric:tabular-nums;color:var(--ink);text-align:right}} .cv-bars .p{{color:var(--muted);text-align:right}}
.cv-month{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:12px 0 4px}}
.cv-month .m{{border-radius:14px;padding:10px 14px;border:1px solid var(--line);background:var(--alab)}}
.cv-month .m.alert{{background:#FFF7ED;border-color:#FCD9A8}}
.cv-month .l{{font-size:11.5px;color:var(--muted);font-weight:700;letter-spacing:.06em;text-transform:uppercase}}
.cv-month .n{{font-family:Sora,Inter,sans-serif;font-size:22px;font-weight:700;letter-spacing:-.02em;color:#0F172A}}
.cv-month .m.alert .n{{color:#B45309}} .cv-month .d{{font-size:12.5px;color:#475569;line-height:1.45}}
@media (max-width:640px){{.cv-bars .b{{grid-template-columns:1fr 2fr 6em}} .cv-bars .p{{display:none}}}}
.cv-note{{color:var(--muted);font-size:12.5px;line-height:1.55}}
.cv-banner{{padding:10px 14px;border-radius:12px;margin:6px 0;font-size:14px;border:1px solid}}
.cv-banner.warn{{background:#FFF7ED;border-color:#FCD9A8;color:#92400E}}
.cv-banner.info{{background:#EFF6FF;border-color:#BFDBFE;color:#1E3A8A}}
.cv-banner.ok{{background:#ECFDF5;border-color:#A7F3D0;color:#065F46}}
.cv-hero{{padding:18px 4px 6px}}
.cv-hero h2{{font-size:clamp(28px,4vw,44px);line-height:1.06;margin:0 0 10px;color:var(--navy)}}
.cv-hero p{{color:#475569;font-size:16px;line-height:1.6;max-width:780px}}
.cv-steps{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0 4px}}
.cv-steps div{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px;color:#334155;font-size:13.5px}}
.cv-steps b{{color:var(--em);display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;margin-bottom:4px}}
/* 3-step guided progress bar */
.cv-progress{{display:grid;grid-template-columns:repeat(3,1fr);gap:0;margin:10px 0 16px;background:var(--panel);
  border:1px solid var(--line);border-radius:16px;overflow:hidden;box-shadow:0 1px 2px #0F172A0D}}
.cv-progress .s{{position:relative;padding:12px 16px 14px;display:flex;gap:10px;align-items:center;color:var(--muted);font-size:14px}}
.cv-progress .s + .s{{border-left:1px solid var(--line)}}
.cv-progress .dot{{flex:none;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:13px;
  border:2px solid #CBD5E1;color:#64748B;background:#fff}}
.cv-progress .s b{{display:block;color:var(--ink);font-weight:600;font-size:14px}}
.cv-progress .s small{{display:block;font-size:12px;color:var(--muted)}}
.cv-progress .s.done .dot{{background:var(--em);border-color:var(--em);color:#fff}}
.cv-progress .s.now{{background:linear-gradient(180deg,#EFF6FF,#fff)}}
.cv-progress .s.now .dot{{border-color:var(--co);color:var(--co);box-shadow:0 0 0 4px #1D4ED81F}}
.cv-progress .s.now::after{{content:"";position:absolute;left:0;right:0;bottom:0;height:3px;background:var(--co)}}
.cv-progress .s.done::after{{content:"";position:absolute;left:0;right:0;bottom:0;height:3px;background:var(--em)}}
/* Executive verdict card */
.cv-verdict{{border-radius:18px;padding:18px 20px;margin:6px 0 14px;background:#fff;border:1px solid var(--line);
  box-shadow:0 12px 36px -24px #0F172A55;position:relative;overflow:hidden}}
.cv-verdict::before{{content:"";position:absolute;inset:0 auto 0 0;width:5px;background:var(--em)}}
.cv-verdict.timing::before{{background:linear-gradient(180deg,var(--em),var(--co))}}
.cv-verdict.act::before{{background:var(--am)}} .cv-verdict.unknown::before{{background:#94A3B8}}
.cv-verdict .k{{font-size:11.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);font-weight:700}}
.cv-verdict h3{{margin:4px 0 10px;font-size:clamp(19px,2.2vw,24px);line-height:1.3}}
.cv-verdict .pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.cv-verdict .cell{{border-radius:14px;padding:12px 14px;border:1px solid var(--line);background:var(--alab)}}
.cv-verdict .cell .l{{font-size:12px;color:var(--muted);font-weight:600;letter-spacing:.04em;text-transform:uppercase}}
.cv-verdict .cell .n{{font-family:Sora,Inter,sans-serif;font-size:26px;font-weight:700;letter-spacing:-.03em;margin-top:2px}}
.cv-verdict .cell .d{{font-size:13.5px;color:#334155;margin-top:4px;line-height:1.5}}
.cv-verdict .em{{color:var(--em)}} .cv-verdict .co{{color:var(--co)}} .cv-verdict .am{{color:var(--am)}} .cv-verdict .vi{{color:var(--vi)}} .cv-verdict .cr{{color:var(--cr)}}
.cv-verdict .line{{margin-top:12px;font-size:14px;color:var(--navy);background:#F1F5F9;border-radius:10px;padding:9px 12px}}
.cv-trust{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:10px 0 0}}
.cv-trust .g{{border:1px solid var(--line);border-radius:14px;padding:10px 12px;background:#fff}}
.cv-trust .g h5{{margin:0 0 6px;font-size:12px!important;letter-spacing:.1em;text-transform:uppercase}}
.cv-trust .g.f h5{{color:var(--em)}} .cv-trust .g.i h5{{color:var(--navy)}} .cv-trust .g.a h5{{color:var(--co)}}
.cv-trust .g.a{{border-style:dashed;border-color:#93C5FD;background:#F8FBFF}}
.cv-trust .r{{display:flex;justify-content:space-between;gap:10px;font-size:13px;padding:4px 0;border-top:1px solid #F1F5F9}}
.cv-trust .r:first-of-type{{border-top:0}}
.cv-trust .r span{{color:#334155}} .cv-trust .r b{{font-variant-numeric:tabular-nums;white-space:nowrap}}
.cv-trust .r small{{display:block;color:var(--muted);font-size:11.5px}}
.cv-trust .t{{font-size:12.5px;color:#334155;line-height:1.5;padding:4px 0}}
.cv-section{{border:1px solid var(--line);border-radius:14px;padding:10px 14px;margin:6px 0;background:#fff}}
.cv-section .h{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}
.cv-section .h b{{color:var(--navy)}} .cv-section p{{margin:4px 0 0;color:#475569;font-size:13.5px}}
.cv-pill{{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600}}
.cv-pill.ok{{background:#ECFDF5;color:#047857}} .cv-pill.ref{{background:#F1F5F9;color:#475569}} .cv-pill.co{{background:#EFF6FF;color:#1D4ED8}}
@media(max-width:760px){{.cv-steps,.cv-trust{{grid-template-columns:1fr}} .cv-verdict .pair{{grid-template-columns:1fr}}
  .cv-progress{{grid-template-columns:1fr}} .cv-progress .s + .s{{border-left:0;border-top:1px solid var(--line)}}}}
div[data-testid="stExpander"] details{{border-color:var(--line)!important;background:#fff;border-radius:14px}}
[data-testid="stFileUploaderDropzone"]{{background:#fff;border:2px dashed #93C5FD;border-radius:18px;padding:26px 18px}}
[data-testid="stFileUploaderDropzone"]:hover{{border-color:var(--co);background:#F8FBFF}}
/* Borderless floating planes: no visible borders, soft ambient elevation. */
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
div[data-testid="stVerticalBlockBorderWrapper"][data-test-border="true"]{{border:0!important;box-shadow:var(--plane);border-radius:18px}}
div[data-testid="stVerticalBlockBorderWrapper"]{{border-color:transparent!important}}
div[data-testid="stVerticalBlockBorderWrapper"]:hover{{box-shadow:var(--plane-hi)}}
div[data-testid="stExpander"] details{{border:0!important;box-shadow:var(--plane);border-radius:18px!important}}
div[data-testid="stForm"]{{border:0!important;background:#fff;box-shadow:var(--plane);border-radius:18px}}
.cv-bar,.cv-badge,.cv-steps div,.cv-progress,.cv-verdict,.cv-trust .g,.cv-section{{border:0!important;box-shadow:var(--plane)}}
.cv-verdict .cell{{border:0!important;background:var(--alab)}}
.cv-trust .g.a{{box-shadow:var(--plane),inset 0 0 0 1.5px rgba(109,40,217,.28);background:#FBFAFF}}
.cv-progress .s + .s{{border-left:0!important;border-top:0!important}}
.cv-banner{{border:0!important;box-shadow:var(--plane)}}
.cv-action{{border:0!important;box-shadow:var(--plane),inset 3px 0 0 var(--am)}}
[data-testid="stFileUploaderDropzone"]{{border:0!important;box-shadow:var(--plane),inset 0 0 0 2px rgba(29,78,216,.18)}}
[data-testid="stFileUploaderDropzone"]:hover{{box-shadow:var(--plane-hi),inset 0 0 0 2px rgba(29,78,216,.45)}}
[data-testid="stMetric"]{{background:#fff;border-radius:16px;padding:12px 14px;box-shadow:var(--plane)}}
[data-testid="stMetricValue"]{{font-variant-numeric:tabular-nums}}
.cv-legend{{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:13px;color:#334155;margin:4px 0 10px}}
.cv-legend i{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
/* Swiss-editorial layer: stone canvas, deep-navy hero verdict, white cards with semantic accent bars. */
.stApp{{background:#EEF2F6!important}}
.stMarkdown h3{{font-size:clamp(22px,2.2vw,28px)!important;font-weight:720!important;color:#0B1120!important;letter-spacing:-.03em}}
.cv-verdict.hero{{background:radial-gradient(80% 140% at 100% 0%,rgba(30,58,138,.55),transparent 60%),
  radial-gradient(60% 120% at 0% 100%,rgba(6,78,59,.45),transparent 60%),linear-gradient(135deg,#0B1120,#0F172A 55%,#131C31)!important;
  color:#E2E8F0;box-shadow:0 26px 54px -26px rgba(2,6,23,.75)!important;padding:24px 26px;border-radius:22px}}
.cv-verdict.hero::before{{display:none}}
.cv-verdict.hero .k{{color:#FBBF24;letter-spacing:.2em}}
.cv-verdict.hero h3{{color:#FFFFFF!important;font-size:clamp(21px,2.4vw,28px)!important}}
.cv-verdict.hero .cell{{background:rgba(255,255,255,.06)!important;box-shadow:inset 0 0 0 1px rgba(148,163,184,.18)!important;padding:14px 16px}}
.cv-verdict.hero .cell .l{{color:#94A3B8}}
.cv-verdict.hero .cell .n{{font-size:clamp(26px,2.6vw,34px);font-variant-numeric:tabular-nums}}
.cv-verdict.hero .cell .d{{color:#CBD5E1}}
.cv-verdict.hero .em{{color:#34D399}} .cv-verdict.hero .co{{color:#60A5FA}} .cv-verdict.hero .vi{{color:#C4B5FD}}
.cv-verdict.hero .am{{color:#FBBF24}} .cv-verdict.hero .cr{{color:#F87171}}
.cv-verdict.hero .line{{background:rgba(251,191,36,.10);color:#FEF3C7;box-shadow:inset 3px 0 0 #FBBF24}}
.cv-verdict.hero .cv-trust .g{{background:rgba(255,255,255,.05)!important;box-shadow:inset 0 0 0 1px rgba(148,163,184,.16)!important}}
.cv-verdict.hero .cv-trust .g.a{{background:rgba(109,40,217,.14)!important;box-shadow:inset 0 0 0 1.5px rgba(196,181,253,.45)!important}}
.cv-verdict.hero .cv-trust .g.f h5{{color:#34D399}} .cv-verdict.hero .cv-trust .g.i h5{{color:#E2E8F0}} .cv-verdict.hero .cv-trust .g.a h5{{color:#C4B5FD}}
.cv-verdict.hero .cv-trust .r{{border-top-color:rgba(148,163,184,.14)}} .cv-verdict.hero .cv-trust .r span,.cv-verdict.hero .cv-trust .t{{color:#CBD5E1}}
.cv-verdict.hero .cv-trust .r b{{color:#FFFFFF}} .cv-verdict.hero .cv-trust .r small{{color:#94A3B8}}
.cv-card{{position:relative;background:#fff;border-radius:16px;padding:14px 16px 14px 22px;margin:0 0 12px;box-shadow:var(--plane);overflow:hidden}}
.cv-card::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--acc)}}
.cv-card .k{{font:700 11.5px/1.2 Inter,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:#64748B}}
.cv-card .row{{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:4px 0 2px}}
.cv-card .n{{font-family:Sora,Inter,sans-serif;font-size:clamp(24px,2.2vw,30px);font-weight:720;letter-spacing:-.03em;
  font-variant-numeric:tabular-nums;color:var(--acc);white-space:nowrap}}
.cv-card .d{{font-size:12.5px;color:#64748B;line-height:1.45}}
.cv-card svg{{flex:none}}
.cv-kpi .v{{font-size:32px!important;font-variant-numeric:tabular-nums}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.cv-kpi.sev-ok){{box-shadow:var(--plane),inset 0 4px 0 #10B981!important}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.cv-kpi.sev-watch){{box-shadow:var(--plane),inset 0 4px 0 #F59E0B!important}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.cv-kpi.sev-alert){{box-shadow:var(--plane),inset 0 4px 0 #EF4444!important}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.cv-kpi.sev-unknown){{box-shadow:var(--plane),inset 0 4px 0 #2563EB!important}}
.cv-count{{font-variant-numeric:tabular-nums}}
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


def count(value, cur: str = "AED", sign: bool = False) -> str:
    """A money figure that counts up once when it first appears (the final text is in the HTML, so nothing
    depends on the animation)."""
    from ..verdict import aed
    if value is None:
        return esc(aed(None, cur))
    return (f'<span class="cv-count" data-v="{float(value):.0f}" data-c="{esc(cur)}" data-s="{1 if sign else 0}">'
            f'{esc(aed(value, cur, sign=sign))}</span>')


def gauge(pct: float, color: str, w: int = 92, h: int = 10) -> str:
    """Thin horizontal progress gauge (0–100%)."""
    on = max(0.0, min(100.0, pct)) / 100 * w
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true"><rect width="{w}" height="{h}" rx="{h/2}" fill="#E2E8F0"/>'
            f'<rect width="{on:.1f}" height="{h}" rx="{h/2}" fill="{color}"/></svg>')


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
            f'<circle cx="28" cy="28" r="{r}" fill="none" stroke="#E2E8F0" stroke-width="5"/>'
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
        col = [TEAL, "#F59E0B", COPPER][k]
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
            f'<path d="M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {x1:.1f},{y1:.1f}" fill="none" stroke="#E2E8F0" stroke-width="6" stroke-linecap="round"/>'
            f'<path d="M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {xv:.1f},{yv:.1f}" fill="none" stroke="{col}" stroke-width="6" stroke-linecap="round" filter="url(#g{i})"/>'
            f'<line x1="{cx + (tx - cx) * .78:.1f}" y1="{cy + (ty - cy) * .78:.1f}" x2="{cx + (tx - cx) * 1.18:.1f}" y2="{cy + (ty - cy) * 1.18:.1f}" '
            f'stroke="{COPPER}" stroke-width="2"/>'
            f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="9" fill="{MUTED}">limit {threshold:g}%</text></svg>')
