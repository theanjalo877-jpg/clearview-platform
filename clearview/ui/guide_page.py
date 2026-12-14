"""Executive Overview & UAE Implementation Guide (with zoom-parallax hero and pricing calculator)."""
from __future__ import annotations

import streamlit as st

from . import state
from .webgl import hero

COPY = ('<div style="position:absolute;left:6%;top:9%;max-width:600px;z-index:3;pointer-events:none;text-shadow:0 2px 18px #FFFFFF">'
        '<div style="color:#047857;letter-spacing:.18em;text-transform:uppercase;font-weight:700;font-size:12px">Executive overview</div>'
        '<div style="font-size:clamp(24px,3.4vw,42px);line-height:1.05;font-weight:800;letter-spacing:-.03em;margin:10px 0 12px;color:#0F172A">'
        'Scattered spreadsheets → one auditable weekly cash &amp; margin decision desk.</div>'
        '<div style="color:#475569;font-size:15px;line-height:1.6">For UAE SMEs: garages, passenger transport and trading.</div></div>'
        '<div style="position:absolute;right:16px;top:12px;color:#64748B;font-size:11.5px;z-index:3">Scroll the page to assemble and zoom</div>')


def render(signed_in: bool, role: str | None = None):
    hero(height=520, copy=COPY, auto_morph=0.25, look_x=3.0)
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
        "2. **Automated encrypted daily snapshots** — Fernet-encrypted exports of each workspace to a private Supabase "
        "Storage bucket (or local storage) when a backup key is set; "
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
    st.markdown("### Governance & Control Standards")
    st.markdown(
        "- **Advisory Forecast Discipline** — Cash-buffer projections model confirmed ledger entries and scheduled due "
        "dates; final sign-off remains strictly human-controlled.\n"
        "- **Strict Currency Isolation** — Non-AED items are isolated and flagged automatically rather than blended using "
        "unverified FX assumptions.\n"
        "- **Tamper-Evident Audit Ledger** — Every upload verification, balance update, and sign-off is sealed in a "
        "SHA-256 hash-chained audit trail.\n"
        "- **Enterprise Data Protection** — Secured by role-based Maker-Checker controls, optional 2-step authenticator "
        "MFA, PostgreSQL Row-Level Security, and encrypted cloud backups.\n"
        "- **Deterministic Accounting Engine** — All financial figures are computed by strict accounting rules; optional "
        "narrative summaries are disabled by default and number-locked to verified totals.")
    st.caption("ClearView Business Intelligence is an independent portfolio project by Anjalo Theophine Wilson. The sandbox "
               "uses a fictional company and invented figures; it makes no claim about real customers, savings or certification.")
