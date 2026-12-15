"""Weekly Decision Desk page."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import streamlit as st

from .. import briefing, services
from ..cashdesk import SCENARIO_KINDS, Scenario, run_scenario
from ..desk import build
from . import state
from .theme import aging, arc, count, esc, fmt_money, gauge, kpi_value, ring, spark, table, tag
from .visuals import CONFIG, forecast_chart
from . import sculpture
from ..kpi import CYCLES
from ..verdict import aed

ROW_COLUMNS = {
    "overdue_receivables": {"party": "Customer", "reference": "Invoice", "due_date": "Due", "days_overdue": "Days late",
                            "amount": "Open amount", "currency": "Cur.", "source": "Source", "row": "Sheet row"},
    "receivables_week": {"party": "Customer", "reference": "Invoice", "due_date": "Due", "amount": "Open amount",
                         "currency": "Cur.", "source": "Source", "row": "Sheet row"},
    "payables_week": {"party": "Supplier", "reference": "Bill", "due_date": "Due", "days_overdue": "Days late",
                      "amount": "Open amount", "currency": "Cur.", "source": "Source", "row": "Sheet row"},
    "cash_low": {"date": "Date", "label": "Movement", "amount": "Amount", "note": "Note", "source": "Source", "row": "Sheet row"},
    "job_margin": {"reference": "Job", "category": "Service", "date": "Date", "revenue": "Revenue", "cost": "Cost",
                   "margin_pct": "Margin % (computed)", "sheet_margin_pct": "Margin % typed in sheet", "source": "Source", "row": "Sheet row"},
    "discount": {"reference": "Job", "date": "Date", "list_price": "List price", "discount": "Discount",
                 "discount_pct": "Discount %", "source": "Source", "row": "Sheet row"},
}


MAX_BALANCE = 999_999_999_999.0


def load_desk(conn, ws: dict, preview: bool):
    data, meta = state.load_data(conn, ws["id"], include_pending=preview)
    opening = Decimal(ws["opening_balance"]) if ws["opening_balance"] is not None else None
    try:
        opening_on = date.fromisoformat(ws["opening_balance_on"]) if ws.get("opening_balance_on") else None
    except ValueError:
        opening_on = None
    return build(data, ws["settings_json"], opening, state.today(), ws["frozen_json"], opening_on), data, meta


def tested(ws: dict, fc):
    """The decision test for this workspace and exactly these forecast inputs, else None.

    A test run on other data (another workspace, a newer upload, a changed balance or setting) is never shown.
    """
    saved = st.session_state.get("scenario_result")
    if not isinstance(saved, dict) or fc is None:
        return None
    if saved.get("wid") != ws["id"] or saved.get("forecast") != fc.fingerprint():
        return None
    return saved["result"]


def micro(k, desk) -> str:
    """A small graphic for each card, drawn from the same rows the card counts."""
    s = desk.settings
    if k.key == "cash_low" and desk.forecast is not None:
        return spark([float(d.balance) for d in desk.forecast.days],
                     None if desk.forecast.buffer is None else float(desk.forecast.buffer))
    if k.key in ("overdue_receivables", "payables_week"):
        return aging([r.get("days_overdue", 0) for r in k.rows])
    if k.key == "receivables_week" and k.rows:
        return spark([float(sum(r["amount"] for r in k.rows if (r["due_date"] - desk.as_of).days <= i))
                      for i in range(s["week_days"])])
    if k.key == "job_margin":
        return arc(None if k.value is None else float(k.value), float(s["margin_floor_pct"]), worse_below=True)
    if k.key == "discount":
        return arc(None if k.value is None else float(k.value), float(s["discount_ceiling_pct"]), worse_below=False)
    return ""


def kpi_card(k, desk=None):
    with st.container(border=True):
        graphic = micro(k, desk) if desk is not None else ""
        st.markdown(f'<div class="cv-kpi sev-{esc(k.severity)}">{tag(k.severity)}<div class="t" style="margin-top:8px">{esc(k.title)}</div>'
                    f'<div class="row"><div class="v">{esc(kpi_value(k))}</div>{graphic}</div><div class="h">{esc(k.headline)}</div>'
                    f'<div class="p">{esc(k.period)}</div></div>', unsafe_allow_html=True)
        with st.expander("Show calculation & source rows"):
            st.markdown(f"**Formula** — {k.formula or '—'}")
            st.markdown(f"**Sources** — {', '.join(k.sources) or 'none yet'}  \n**Period** — {k.period or '—'}")
            if k.rows:
                st.markdown(f"**Rows counted ({len(k.rows)})**")
                table(k.rows, ROW_COLUMNS.get(k.key))
            if k.excluded:
                st.markdown(f"**Rows left out ({len(k.excluded)}) — unknown, not zero**")
                table(k.excluded, {"source": "Source", "row": "Sheet row", "reason": "Why", "kind": "Kind"})
            if k.assumptions:
                st.markdown("**Assumptions**")
                for a in k.assumptions:
                    st.markdown(f"- {a}")


def render(user: dict, ws: dict, role: str):
    cur = ws["base_currency"]
    with state.engine().begin() as conn:
        pending = services.pending_count(conn, ws["id"])
        signoff = services.last_signoff(conn, ws["id"])
    preview = False
    from . import guided
    st.markdown("### What needs my attention this week?")
    if pending:
        preview = st.toggle(f"Preview {pending} upload(s) waiting for sign-off (unverified)", value=False,
                            help="The desk normally uses verified data only.")
    with state.engine().begin() as conn:
        desk, data, meta = load_desk(conn, ws, preview)
    has = any(v is not None for v in data.values())
    done = guided.steps_done(ws, has)
    guided.progress(3 if {1, 2} <= done else (2 if 1 in done else 1), done)
    step_two(user, ws, role, desk)
    guided.verdict_card(desk.verdict)
    executive_split(ws, desk, data)
    c = desk.completeness
    st.markdown(f'<div class="cv-badge">{ring(c.pct, "Data completeness")}<b>Data completeness & excluded rows</b>'
                f'<span class="sep">|</span>{c.used} rows used<span class="sep">·</span>'
                f'<span style="color:#B45309">{c.problems} excluded (unknown ≠ 0)</span><span class="sep">·</span>'
                f'{c.other_currency} in other currencies<span class="sep">·</span>{c.by_rule} paid/closed left out</div>',
                unsafe_allow_html=True)
    if preview:
        st.markdown('<div class="cv-banner warn">PREVIEW — includes uploads nobody has verified yet. Do not act on these figures.</div>',
                    unsafe_allow_html=True)
    elif pending:
        st.markdown(f'<div class="cv-banner info">{pending} upload(s) are waiting for an Owner / CFO to verify them in '
                    'Data &amp; Mapping. The desk below uses the last verified data.</div>', unsafe_allow_html=True)
    if ws["frozen_json"]:
        st.markdown(f'<div class="cv-banner warn">Forecast frozen by {esc(ws["frozen_json"].get("frozen_by"))} on '
                    f'{esc(ws["frozen_json"].get("frozen_at", "")[:16])} UTC. The frozen line is shown for comparison; unfreeze in Governance.</div>',
                    unsafe_allow_html=True)

    left, right = st.columns([3, 2], gap="large")
    with left:
        if desk.actions:
            for i, a in enumerate(desk.actions, 1):
                st.markdown(f'<div class="cv-action"><span class="n">{i}</span><div>{esc(a.text)}</div></div>', unsafe_allow_html=True)
        else:
            st.success("Nothing flagged from the confirmed data.")
    with right:
        st.markdown("**Data gaps & limits**")
        for g in desk.gaps or ["None found in the confirmed sheets."]:
            st.markdown(f'<div class="cv-gap">• {esc(g)}</div>', unsafe_allow_html=True)
    keys = list(desk.kpis)
    for row in (keys[:3], keys[3:]):
        cols = st.columns(3, gap="medium")
        for col, key in zip(cols, row):
            with col:
                kpi_card(desk.kpis[key], desk)

    fc = desk.forecast
    st.markdown(f"### {desk.settings['horizon_days']}-day cash buffer forecast")
    if fc is None:
        st.info(desk.kpis["cash_low"].headline)
    else:
        compare = tested(ws, fc)
        compare_fc = compare.test if compare is not None else None
        tab_3d, tab_chart = st.tabs(["3D cash sculpture", "Chart"])
        with tab_3d:
            sculpture.render(fc, compare_fc)
            st.caption("Each bar is one day's closing balance: emerald at or above your buffer, cyan on a big money-in day, "
                       "amber below the buffer, crimson below zero. The dashed amber line is your buffer floor. "
                       + ("White outlines show the tested decision. " if compare_fc else "")
                       + "Drag to orbit, scroll to zoom. Same numbers as the chart.")
        with tab_chart:
            st.plotly_chart(forecast_chart(fc, compare_fc, ws["frozen_json"]), width="stretch",
                            config={**CONFIG, "scrollZoom": True}, theme=None)
        with st.expander("Forecast assumptions and rows left out"):
            for a in fc.assumptions:
                st.markdown(f"- {a}")
            table(fc.left_out, {"source": "Source", "row": "Sheet row", "reason": "Why it is not in the forecast"})
        test_decision(user, ws, role, fc)

    from . import breakdowns
    breakdowns.render(data)

    st.markdown("### Weekly briefing")
    lang = st.segmented_control("Language", ["English", "العربية"], default="English", key="brief_lang")
    code = "ar" if lang == "العربية" else "en"
    text = briefing.template(desk, code)
    note = "Template briefing: every number comes straight from the cards above."
    if briefing.ai_enabled() and st.button("Reword with AI (advisory)"):
        ai_text, note = briefing.ai_briefing(desk, code)
        if ai_text:
            st.session_state["briefing_ai"] = {"key": [desk.digest(), code], "text": ai_text, "note": note}
    saved_ai = st.session_state.get("briefing_ai")
    if isinstance(saved_ai, dict) and saved_ai.get("key") == [desk.digest(), code]:
        text, note = saved_ai["text"], saved_ai["note"]   # only for exactly these figures and this language
    st.markdown(f'<div dir="{"rtl" if code == "ar" else "ltr"}" style="white-space:pre-line;background:#FFFFFF;border:1px solid #E2E8F0;'
                f'border-radius:14px;padding:14px 16px;color:#0F172A;line-height:1.7">{esc(text)}</div>', unsafe_allow_html=True)
    st.caption(note + " The assistant cannot change formulas or add numbers.")

    st.markdown("### Sign-off")
    digest = desk.digest()
    if signoff:
        same = signoff["payload_json"].get("desk_sha256") == digest
        st.markdown(f"Last signed off by **{signoff['name']}** at {str(signoff['created_at'])[:16]} UTC — "
                    + ("the figures have not changed since." if same else "**the figures have changed since; review again.**"))
    if services.can(role, "signoff") and not preview:
        ok = st.checkbox("I have reviewed the figures, their source rows, the excluded rows and the assumptions.",
                         key=f"review_{ws['id']}_{user['id']}_{digest}")
        if st.button("Sign off this week's desk", disabled=not ok, type="primary"):
            def sign():
                with state.engine().begin() as conn:
                    return services.sign_off(conn, ws["id"], user, digest, desk.facts(), reviewed=ws)
            if signoff and signoff["payload_json"].get("desk_sha256") == digest:
                st.info("These exact figures are already signed off; nothing was recorded twice.")
            elif state.act("signoff", sign, fingerprint=[user["id"], digest, signoff["id"] if signoff else None],
                           repeat="These figures are already signed off; nothing was recorded twice.") is not None:
                st.toast("Signed off and recorded in the audit log.")
                st.rerun()
    elif not services.can(role, "signoff"):
        st.caption("Only the Owner / CFO can sign off. Nothing is acted on automatically.")


def step_two(user: dict, ws: dict, role: str, desk) -> None:
    """Step 2 · Set Cash & Payment Cycle: today's bank balance, the safety buffer and how customers pay."""
    cur = ws["base_currency"]
    s = desk.settings
    ready = ws["opening_balance"] is not None and s.get("collection_cycle")
    with st.expander("Step 2 · Set Cash & Payment Cycle" + ("  ✓" if ready else ""), expanded=not ready):
        left, right = st.columns(2, gap="large")
        with left:
            if services.can(role, "opening"):
                with st.form("opening"):
                    start = min(max(float(ws["opening_balance"] or 0), -MAX_BALANCE), MAX_BALANCE)
                    val = st.number_input(f"Today's bank balance ({cur})", value=start, step=500.0,
                                          min_value=-MAX_BALANCE, max_value=MAX_BALANCE,
                                          help="Required for the forecast. ClearView never assumes one.")
                    if st.form_submit_button("Save balance"):
                        def save():
                            with state.engine().begin() as conn:
                                services.set_opening_balance(conn, ws["id"], user, val, state.today())
                            return True
                        if state.act("opening", save):
                            st.rerun()
            if ws["opening_balance"] is not None:
                st.caption(f"Opening balance {fmt_money(ws['opening_balance'], cur)} entered for {ws['opening_balance_on']}.")
            else:
                st.caption("No bank balance entered yet — ClearView never assumes one.")
        with right:
            keys = list(CYCLES)
            current = s.get("collection_cycle")
            if services.can(role, "settings"):
                with st.form("cycle"):
                    pick = st.selectbox("Industry & Collection Cycle", keys, format_func=lambda k: CYCLES[k]["label"],
                                        index=keys.index(current) if current in keys else None,
                                        placeholder="How do your customers pay?",
                                        help="Sets how long money takes to arrive and extends the forecast to 60 or 90 days.")
                    buf = st.number_input(f"Safety buffer floor ({cur})", min_value=0.0, max_value=1e13, step=5000.0,
                                          value=None if s["min_cash_buffer"] is None else float(s["min_cash_buffer"]),
                                          placeholder="e.g. one month of payroll")
                    if st.form_submit_button("Save cycle & buffer"):
                        changes = {}
                        if pick:
                            changes["collection_cycle"] = pick
                        if buf is not None:
                            changes["min_cash_buffer"] = buf

                        def save_cycle():
                            with state.engine().begin() as conn:
                                services.update_settings(conn, ws["id"], user, changes)
                            return True
                        if changes and state.act("cycle", save_cycle):
                            st.rerun()
            else:
                st.caption("Collection cycle: " + (CYCLES[current]["label"] if current in CYCLES else "not chosen yet")
                           + " · set by the Owner / CFO.")


def executive_split(ws: dict, desk, data: dict) -> None:
    """The 3D Liquidity Bridge beside the live executive cards (same figures, two views)."""
    from . import bridge
    v = desk.verdict
    cur = ws["base_currency"]
    scenario = tested(ws, desk.forecast)
    left, right = st.columns([7, 3], gap="medium")
    with left:
        bridge.render(desk, data, scenario)
    with right:
        fc = desk.forecast
        buf = float(v.buffer) if v is not None and v.buffer else None
        bank_svg = gauge(min(100, float(desk.opening) / buf * 100), "#1D4ED8") if desk.opening is not None and buf else ""
        wait_svg = (gauge(float(v.awaiting) / float(v.awaiting + desk.opening) * 100, "#6D28D9")
                    if v and v.awaiting and desk.opening is not None and v.awaiting + desk.opening > 0 else "")
        low_svg = spark([float(d.balance) for d in fc.days], buf, w=96, h=36) if fc is not None else ""
        pay_svg = (gauge(min(100, float(v.payroll) / float(desk.opening) * 100), "#D97706")
                   if v and v.payroll and desk.opening is not None and desk.opening > 0 else "")
        low_acc = ("#DC2626" if v and v.low is not None and v.low < 0 else "#D97706" if v and v.below_buffer else "#047857")
        cards = [
            ("Bank balance today", count(desk.opening, cur) if desk.opening is not None else "Not entered", "#1D4ED8",
             "Entered by you" + (" · vs buffer" if bank_svg else "") if desk.opening is not None else "ClearView never assumes one",
             bank_svg),
            ("Awaiting settlement", count(v.awaiting, cur) if v and v.awaiting else "—", "#6D28D9",
             (v.awaiting_note if v and v.awaiting else "No pending amounts confirmed"), wait_svg),
            ("Lowest forecast balance", count(v.low, cur) if v and v.low is not None else "—", low_acc,
             (f"{v.low_day:%a %d %b} · {desk.forecast.horizon}-day window" if v and v.low_day else "Needs a bank balance and dated rows"),
             low_svg),
            ("Upcoming payroll", count(v.payroll, cur) if v and v.payroll else "—", "#D97706",
             (v.payroll_source if v and v.payroll else "No payroll rows yet") + (" · share of bank balance" if pay_svg else ""), pay_svg),
        ]
        html = "".join(f'<div class="cv-card" style="--acc:{c}"><div class="k">{esc(t)}</div>'
                       f'<div class="row"><div class="n">{n}</div>{g}</div><div class="d">{esc(d)}</div></div>'
                       for t, n, c, d, g in cards)
        st.markdown(f'<div class="cv-exec">{html}</div>', unsafe_allow_html=True)


def test_decision(user, ws, role, fc):
    st.markdown("#### Test a decision before acting")
    st.caption("Hypothetical only: the uploaded workbook and the verified data are never changed.")
    kind = st.selectbox("Decision", ["collect_overdue", "delay_receipt", "reschedule_bill", "short_term_loan"], format_func=SCENARIO_KINDS.get, key="sc_kind")
    cur = fc.currency
    scenario = None
    if kind == "delay_receipt":
        opts = [e for e in fc.events if e.dataset == "receivables"]
        if not opts:
            st.caption("No customer receipts fall inside the forecast window.")
        else:
            e = st.selectbox("Receipt", opts, format_func=lambda e: f"{e.label} · {fmt_money(e.amount, cur)} due {e.day:%d %b}")
            days = st.slider("Days late", 1, 45, 14)
            scenario = Scenario(kind, e.key, days=days)
    elif kind == "collect_overdue":
        if not fc.candidates:
            st.caption("No overdue customer invoices.")
        else:
            e = st.selectbox("Overdue invoice", fc.candidates, format_func=lambda e: f"{e.label} · {fmt_money(e.amount, cur)} ({e.note})")
            on = st.date_input("Collected on", fc.as_of + timedelta(days=3), min_value=fc.as_of, max_value=fc.end.day)
            scenario = Scenario(kind, e.key, on=on)
    elif kind == "reschedule_bill":
        opts = [e for e in fc.events if e.dataset == "payables"]
        if not opts:
            st.caption("No supplier bills fall inside the forecast window.")
        else:
            e = st.selectbox("Supplier bill", opts, format_func=lambda e: f"{e.label} · {fmt_money(-e.amount, cur)} on {e.day:%d %b}")
            on = st.date_input("Pay on", e.day + timedelta(days=14), min_value=fc.as_of)
            scenario = Scenario(kind, e.key, on=on)
    else:
        a, b, c = st.columns(3)
        amount = a.number_input(f"Amount ({cur})", min_value=1000.0, value=20000.0, step=1000.0)
        rate = b.number_input("Annual rate %", min_value=0.0, max_value=40.0, value=9.0, step=0.5)
        months = c.number_input("Term (months)", min_value=1, max_value=60, value=6)
        on = st.date_input("Received on", fc.as_of + timedelta(days=2), min_value=fc.as_of, max_value=fc.end.day)
        scenario = Scenario(kind, "loan", on=on, amount=Decimal(str(amount)), rate=float(rate), months=int(months))
    if scenario is None:
        return
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("Run test"):
        try:
            st.session_state["scenario_result"] = {"wid": ws["id"], "forecast": fc.fingerprint(),
                                                   "result": run_scenario(fc, scenario)}
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.rerun()   # redraw the mind map above with the What-If streams
    if b2.button("Clear test"):
        st.session_state.pop("scenario_result", None)
        st.rerun()
    result = tested(ws, fc)
    if result is not None:
        st.markdown(f"**Scenario (not real):** {result.label}")
        for w in result.warnings:
            st.warning(w)
        m1, m2, m3 = st.columns(3)
        m1.metric("Lowest balance", fmt_money(result.test.low.balance, cur), f"{result.low_change:+,.0f} vs baseline")
        m2.metric(f"Balance on day {fc.horizon}", fmt_money(result.test.end.balance, cur), f"{result.end_change:+,.0f}")
        first = result.test.first_shortfall
        m3.metric("First day below buffer", first.day.strftime("%a %d %b") if first else "None",
                  ("was " + result.base.first_shortfall.day.strftime("%d %b")) if result.base.first_shortfall else None,
                  delta_color="off")
        if services.can(role, "scenario") and st.button("Save this test to the audit trail"):
            def save():
                with state.engine().begin() as conn:
                    return services.save_scenario(conn, ws["id"], user, result.scenario.to_json(), {
                        "label": result.label, "low_change": str(result.low_change),
                        "test_low": str(result.test.low.balance), "base_low": str(result.base.low.balance),
                        "as_of": result.base.as_of.isoformat()})
            if state.act("scenario", save, fingerprint=[user["id"], result.scenario.to_json(), fc.fingerprint()],
                         repeat="This test is already saved; nothing was recorded twice.") is not None:
                st.toast("Scenario saved. The workbook was not changed.")
