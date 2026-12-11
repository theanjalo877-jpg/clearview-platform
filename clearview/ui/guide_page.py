"""Executive Overview & UAE Implementation Guide (with zoom-parallax hero and pricing calculator)."""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from . import state

PARALLAX = r"""
<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:#07080A;overflow:hidden;font-family:system-ui,sans-serif;color:#E8EEF0}
.stage{position:relative;height:520px;overflow:hidden;border-radius:22px;background:#07080A}
.layer{position:absolute;inset:-12%;will-change:transform}
.l1{background:radial-gradient(60% 50% at 70% 60%,#14B8A633,transparent 70%),radial-gradient(40% 40% at 20% 30%,#C87D4B26,transparent 70%)}
.l2 svg,.l3 svg{width:100%;height:100%}
.copy{position:absolute;z-index:3;left:6%;top:12%;max-width:620px;will-change:transform,opacity;text-shadow:0 2px 18px #07080A}
.copy small{color:#14B8A6;letter-spacing:.18em;text-transform:uppercase;font-weight:700;font-size:12px}
.copy h2{font-size:clamp(26px,3.6vw,44px);line-height:1.02;margin:10px 0 14px;letter-spacing:-.03em}
.copy p{color:#B7C3C8;font-size:16px;line-height:1.6;margin:0}
.hint{position:absolute;top:16px;right:5%;color:#93A1A8;font-size:12px}
@media(prefers-reduced-motion:reduce){.layer,.copy{transform:none!important}}
</style></head><body><div class="stage">
<div class="layer l1"></div>
<div class="layer l2"><svg viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice">
 <g stroke="#14B8A6" stroke-opacity=".35" fill="none">
  <path d="M0 470 C 160 430 240 300 380 330 S 600 450 720 300 S 900 180 1000 220" stroke-width="2"/>
  <path d="M0 500 C 180 470 260 360 400 380 S 620 480 740 350 S 900 260 1000 280" stroke-width="1" stroke-opacity=".2"/></g>
 <g fill="#14B8A6" fill-opacity=".9">__BARS__</g></svg></div>
<div class="layer l3"><svg viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice">
 <line x1="0" x2="1000" y1="490" y2="490" stroke="#C87D4B" stroke-dasharray="8 6" stroke-width="2"/>
 <text x="980" y="480" fill="#C87D4B" font-size="16" text-anchor="end">minimum cash buffer</text>
 <circle cx="660" cy="547" r="9" fill="#C87D4B"/><circle cx="660" cy="547" r="22" fill="none" stroke="#C87D4B" stroke-opacity=".5"/>
</svg></div>
<div class="copy"><small>Executive overview</small><h2>Scattered spreadsheets → one auditable weekly cash & margin decision desk.</h2>
<p>For UAE SMEs — garages, passenger transport and trading — that need to know, every week, what needs attention before cash runs short.</p></div>
<div class="hint">Scroll the page — the view zooms with you.</div>
</div>
<script>
const bars=[...Array(30)].map((_,i)=>{const h=[150,160,140,175,165,150,180,180,90,90,90,82,72,72,118,100,48,48,48,40,100,130,130,130,130,130,110,110,110,110][i];
 return `<rect x="${40+i*31}" y="${600-h*1.1}" width="18" height="${h*1.1}" rx="3" fill="${h<100?'#C87D4B':'#14B8A6'}" fill-opacity=".85"/>`}).join('');
document.querySelector('.l2 g[fill]').innerHTML=bars;
const L=[...document.querySelectorAll('.layer')], copy=document.querySelector('.copy');
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
function apply(p){ // p: 0 when hero top at viewport top, 1 when scrolled one hero-height past
  p=Math.max(-0.4,Math.min(1.2,p));
  L[0].style.transform=`scale(${1+p*.10})`;
  L[1].style.transform=`translateY(${p*-40}px) scale(${1+p*.35})`;
  L[2].style.transform=`translateY(${p*-80}px) scale(${1+p*.6})`;
  copy.style.transform=`translateY(${p*60}px) scale(${1-p*.08})`; copy.style.opacity=String(1-Math.max(0,p)*.9);
}
if(!reduced){
 let host=null; try{ host=window.frameElement; }catch(e){}
 if(host){
  const pwin=window.parent;
  const tick=()=>{const r=host.getBoundingClientRect(); apply(-r.top/Math.max(1,r.height));};
  pwin.addEventListener('scroll',tick,{passive:true,capture:true}); pwin.addEventListener('resize',tick); tick();
  setInterval(tick,400);
 } else {
  document.addEventListener('wheel',e=>{window.__p=Math.max(0,Math.min(1,(window.__p||0)+e.deltaY/1200));apply(window.__p)},{passive:true});
 }
}
</script></body></html>
"""


def render(signed_in: bool, role: str | None = None):
    components.html(PARALLAX, height=530)
    st.markdown("## 1 · What ClearView is, and why")
    st.markdown(
        "ClearView turns the spreadsheets a small business already exports — customer invoices, supplier bills, planned "
        "payments and job cards — into **one weekly decision desk** that answers *“What needs my attention this week?”* "
        "Every number shows its formula and the exact file, sheet and rows behind it. It is built for UAE SMEs such as "
        "**garages, passenger-transport operators and trading companies**, where cash timing matters more than "
        "month-end reports.")
    st.markdown("## 2 · The difference it is designed to make")
    a, b, c = st.columns(3)
    a.markdown("**No surprise shortfalls**  \nA 30-day day-by-day cash forecast flags the first day the balance is "
               "expected to fall below *your* buffer, and lets you test a decision (chase an invoice, move a bill, "
               "take a short loan) before acting.")
    b.markdown("**No silent zeros**  \nBlank, 'TBC' or unreadable values are never counted as 0. They are excluded, "
               "listed with the reason, and counted in the Data Completeness badge.")
    c.markdown("**Every action traceable**  \nEach card links to its source rows, period, formula and assumptions; "
               "uploads, sign-offs and scenarios go into a hash-chained audit log.")
    st.caption("These are design goals, not measured results. ClearView has not yet been validated in a paid pilot.")

    st.markdown("## 3 · How it is implemented")
    st.markdown(
        "- **A secure web portal on your own sub-domain** (for example `bi.yourcompany.ae`) — not a browser extension and "
        "not installed on staff PCs.\n"
        "- **Inputs:** Excel/CSV exports from Tally, Zoho Books, QuickBooks, SAP or custom sheets. Each upload is mapped "
        "once (sheet + column meanings), and the mapping is reused and recorded.\n"
        "- **Roles:** Owner / CFO (verifies data, sets thresholds, signs off), Accountant / Maker (uploads and maps), "
        "Operations Lead (job cards, scenarios, view).\n"
        "- **Storage:** PostgreSQL (e.g. Supabase) in production via `DATABASE_URL`; SQLite for a local trial.\n"
        "- **Outputs:** management PDF, Excel and JSON with dates in Asia/Dubai time, AED totals, source references and "
        "data-limitation disclosures. An advisory English/Arabic briefing summarises only verified figures.")

    st.markdown("## 4 · AED pricing (proposal)")
    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        core = st.slider("Core deployment (one-time, AED)", 18000, 25000, 21500, 500,
                         help="Custom .ae sub-domain, schema templates for your exports, setup and training.")
        amc = st.slider("Annual maintenance contract (% of core per year)", 18, 22, 20,
                        help="Hosting, automated backups, schema updates when your exports change, priority support.")
        years = st.radio("Show cost over", [1, 3, 5], index=1, horizontal=True, format_func=lambda y: f"{y} year{'s' * (y > 1)}")
    with c2:
        advance = core * 0.5
        yearly = core * amc / 100
        st.metric("Advance on signing (50%)", f"AED {advance:,.0f}")
        st.metric("Balance on go-live", f"AED {core - advance:,.0f}")
        st.metric("Annual maintenance", f"AED {yearly:,.0f} / year")
        st.metric(f"Total over {years} year{'s' * (years > 1)}", f"AED {core + yearly * years:,.0f}",
                  help="Core deployment + maintenance from year 1. Excludes VAT.")
    st.caption("Indicative proposal pricing, excluding 5% UAE VAT. Final scope is agreed in writing before any advance.")

    st.markdown("## 5 · Data Governance & Fail-Safe Protocol")
    g1, g2 = st.columns(2, gap="large")
    g1.markdown(
        "1. **Read-only workbook handling** — client originals are never modified; each upload is stored as received with "
        "a SHA-256 fingerprint.\n"
        "2. **Automated encrypted daily snapshots** — Fernet-encrypted exports of each workspace when a backup key is set; "
        "verified snapshots let you **revert** at any time.\n"
        "3. **Fallback CSV export** — if cloud connectivity drops, the data already loaded can be downloaded as plain CSV "
        "that opens in Excel.\n"
        "4. **Explicit human sign-off** — forecasts and briefings are advisory. The Owner / CFO reviews sources, excluded "
        "rows and assumptions, and signs off before anyone acts. Nothing is actioned automatically.")
    with g2:
        st.markdown("**Controls**")
        st.markdown("- *Revert to Last Verified Snapshot* — restores the verified data, thresholds and opening balance.\n"
                    "- *Freeze Forecast* — keeps today's forecast as the reference while new uploads come in.")
        if signed_in:
            st.button("Open Governance controls", on_click=state.go, args=("Governance",), type="primary")
        else:
            st.caption("Enter the live sandbox to try both controls as Owner / CFO.")
    st.markdown("### Honest limits")
    st.markdown(
        "- The forecast is an estimate from due dates and planned movements; customers pay late and plans change.\n"
        "- Amounts in other currencies are shown but **not converted**.\n"
        "- The audit log is tamper-evident (hash-chained), not tamper-proof against someone with database access.\n"
        "- There is no MFA yet, and no independent security test has been done. Before a pilot: MFA, backups to durable "
        "storage, and a security review.\n"
        "- The optional AI wording is off by default; when on, it may only restate verified numbers (anything else is discarded).")
    st.caption("ClearView Business Intelligence is an independent portfolio project by Anjalo Theophine Wilson. The sandbox "
               "uses a fictional company and invented figures; it makes no claim about real customers, savings or certification.")
