"""Operations, Reports and Governance pages."""
from __future__ import annotations

import streamlit as st

from .. import audit, backup, briefing, mfa, reports, services
from ..db import backend_name
from ..kpi import settings_with_defaults
from . import state
from .desk_page import ROW_COLUMNS, load_desk
from .theme import kpi_value, table
from .visuals import CONFIG, margin_by_category, margin_sculpture
import re

from .webgl import audit_helix, delivery_run, margin_crown, report_stack


def operations(user, ws, role):
    st.markdown("### Operations — job & trip margins")
    st.caption("Margins are recomputed from revenue and cost (cost = unit cost × quantity when a unit cost is mapped). "
               "A 'margin %' typed in the sheet is shown beside it, never used as profit.")
    with state.engine().begin() as conn:
        desk, data, _ = load_desk(conn, ws, False)
    jobs = data.get("jobs")
    if jobs is None:
        st.info("No verified job-card sheet yet. Map one in Data & Mapping.")
        return
    s = desk.settings
    m, d = desk.kpis["job_margin"], desk.kpis["discount"]
    a, b, c = st.columns(3)
    a.metric("Computed margin", kpi_value(m), help=m.formula)
    b.metric("Jobs below floor", f"{len(m.rows)} of {m.extra.get('jobs', 0)}", help=f"Floor {s['margin_floor_pct']}% (Governance › Thresholds)")
    c.metric("Discount share", kpi_value(d), help=d.formula)
    rows = []
    for r in jobs.records:
        if r.currency != s["base_currency"]:
            continue
        v = r.values
        rows.append({"source": jobs.source(), "row": r.row, "reference": v.get("reference"), "category": v.get("category"),
                     "date": v["date"], "revenue": v["revenue"], "cost": v["cost"], "margin_pct": v["margin_pct_computed"],
                     "sheet_margin_pct": v.get("margin_pct")})
    delivery_run(rows, float(s["margin_floor_pct"]), s["base_currency"])
    st.caption("Scroll to drive the period: the truck loads at the depot, then passes one gate per job in date order. "
               "Gate height is the computed margin; copper gates are below your floor. Hover a gate for its source row.")
    t0, t1, t2 = st.tabs(["Margin crown (3D)", "Revenue × cost × margin", "By service line"])
    with t0:
        margin_crown(rows, float(s["margin_floor_pct"]), None if m.value is None else float(m.value))
        st.caption("Each crystal shard is one job: height = computed margin, width = revenue. The copper ring is your margin "
                   "floor; the glass core fills to the overall margin.")
    with t1:
        st.plotly_chart(margin_sculpture(rows, float(s["margin_floor_pct"])), width="stretch", config=CONFIG, theme=None)
        st.caption("Each stem is one job: revenue × cost × computed margin. The copper plane is your margin floor.")
    with t2:
        st.plotly_chart(margin_by_category(rows), width="stretch", config=CONFIG, theme=None)
    st.markdown("**Every job used, with its source row**")
    table(rows, ROW_COLUMNS["job_margin"])
    if m.excluded:
        st.markdown(f"**Jobs left out ({len(m.excluded)}) — unknown, not zero**")
        table(m.excluded, {"source": "Source", "row": "Sheet row", "reason": "Why"})
    mismatch = [r for r in rows if r["sheet_margin_pct"] is not None and abs(float(r["sheet_margin_pct"]) - float(r["margin_pct"])) > 1]
    if mismatch:
        st.warning(f"{len(mismatch)} jobs have a typed margin % that differs from the computed one by more than 1 point "
                   "(e.g. row " + ", ".join(str(r["row"]) for r in mismatch[:5]) + "). The computed value is used.")


@st.cache_data(ttl=600, max_entries=16, show_spinner=False)
def _exports(key, _desk, name, _runs, _signoff, _data):
    """The four export files, rebuilt only when their inputs change (key = desk SHA-256, runs, sign-off, sources)."""
    return (reports.to_pdf(_desk, name, _runs, _signoff, briefing.template(_desk, "en")),
            reports.to_excel(_desk, name, _runs), reports.to_json(_desk, name, _runs, _signoff),
            backup.csv_fallback(_data))


def reports_page(user, ws, role):
    st.markdown("### Reports & exports")
    with state.engine().begin() as conn:
        desk, data, _ = load_desk(conn, ws, False)
        runs = services.scenarios(conn, ws["id"])
        signoff = services.last_signoff(conn, ws["id"])
        if signoff and signoff["payload_json"].get("desk_sha256") != desk.digest():
            signoff = None
    st.caption(f"Report date uses Asia/Dubai time. Currency {ws['base_currency']}. Each export lists its source file, sheet "
               "and rows, the assumptions and the data limitations.")
    if not services.can(role, "export"):
        st.info("Your role cannot export.")
        return
    slabs = [{"title": "Source data", "value": f"desk {desk.digest()[:12]}…", "tone": "muted", "fill": 1,
              "note": "SHA-256 of the numbers in this pack", "source": ", ".join(sorted({s for k in desk.kpis.values() for s in k.sources}))[:160]}]
    for k in desk.kpis.values():
        slabs.append({"title": k.title, "value": kpi_value(k), "note": k.headline[:96], "fill": 1, "source": ", ".join(k.sources)[:160],
                      "tone": "alert" if k.severity == "alert" else "muted" if k.severity == "unknown" else "ok"})
    slabs.append({"title": "Actions this week", "value": str(len(desk.actions)), "fill": 1, "tone": "alert" if desk.actions else "ok",
                  "note": desk.actions[0].text[:96] if desk.actions else "Nothing needs action"})
    slabs.append({"title": "Decision tests", "value": f"{len(runs)} saved", "fill": 1, "tone": "ok" if runs else "muted",
                  "note": "Hypothetical; the workbook never changes"})
    slabs.append({"title": "Owner sign-off", "fill": 1, "tone": "ok" if signoff else "alert",
                  "value": f"{signoff['name']} · {str(signoff['created_at'])[:10]}" if signoff else "Not signed off",
                  "note": "Recorded with the desk SHA-256" if signoff else "Sign off on the Decision Desk before sharing"})
    report_stack(f"Management pack · {ws['name']}", slabs)
    st.caption("The management pack in layers, bottom to top: source data, each KPI, actions, decision tests and the owner "
               "sign-off. Every layer carries the same figure the PDF, Excel and JSON exports contain.")
    st.caption("The PDF carries the English briefing (built-in fonts); the Arabic briefing is on the Decision Desk.")
    a, b, c, d = st.columns(4)
    name = ws["name"]
    stamp = state.today().isoformat()
    key = [state.backend_key(state.engine()), ws["id"], desk.digest(), name, [r["id"] for r in runs], signoff["id"] if signoff else None,
           sorted(n.source() for n in data.values() if n is not None)]
    pdf, xlsx, js, csvzip = _exports(key, desk, name, runs, signoff, data)
    a.download_button("Management PDF", pdf,
                      f"ClearView_{stamp}.pdf", "application/pdf", type="primary", on_click="ignore")
    b.download_button("Excel workbook", xlsx, f"ClearView_{stamp}.xlsx",
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore")
    c.download_button("JSON (full detail)", js, f"ClearView_{stamp}.json",
                      "application/json", on_click="ignore")
    d.download_button("Fallback CSV (offline)", csvzip, f"ClearView_{stamp}_csv.zip", "application/zip",
                      on_click="ignore", help="Plain CSVs that open in Excel without any connection.")
    st.markdown("#### Saved decision tests")
    table([{"when": str(r["created_at"])[:16], "by": r["name"], "label": r["result_json"].get("label"),
            "change": r["result_json"].get("low_change"), "low": r["result_json"].get("test_low")} for r in runs],
          {"when": "When (UTC)", "by": "By", "label": "Scenario (hypothetical)", "change": "Change to lowest balance",
           "low": "New lowest balance"})


def governance(user, ws, role):
    st.markdown("### Governance, audit & fail-safes")
    with state.engine().begin() as conn:
        snaps = services.snapshot_list(conn, ws["id"])
        last = services.last_verified(conn, ws["id"])
        ok, msg = audit.verify_chain(conn, ws["id"])
        log = audit.entries(conn, ws["id"], 60)
        mem = services.members(conn, ws["id"])
        eng = conn.engine
    m = re.search(r"Entry #(\d+)", msg)
    audit_helix(log, ok, ("✓ " if ok else "⚠ ") + msg, int(m.group(1)) if m else None)
    st.caption("The audit log as a chain: each block is one recorded action and stores the hash of the block before it, "
               "so any edit to history breaks the chain from that point on. The light pulse re-walks the verified links.")
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("#### Data Governance & Fail-Safe Protocol")
        st.markdown(
            "- **Read-only originals** — uploads are stored byte-for-byte with a SHA-256 fingerprint and never edited.\n"
            "- **Maker-checker** — an upload reaches the desk only after an Owner / CFO other than the uploader verifies it.\n"
            "- **Snapshots** — every verification records a snapshot of the data in use, settings and opening balance.\n"
            "- **Encrypted daily backups** — Fernet-encrypted, to the private `clearview-backups` Supabase Storage bucket "
            "when configured, otherwise local (status below).\n"
            "- **2-step sign-in** — authenticator-app codes for registered accounts (Account security below).\n"
            "- **Offline fallback** — Reports › Fallback CSV works from data already loaded.\n"
            "- **Human sign-off** — the forecast is advisory; the owner signs off before anyone acts on it.")
        st.markdown(f"Storage: **{backend_name(eng)}**. Audit chain: {'✅' if ok else '⚠️'} {msg}")
    with right:
        st.markdown("#### Controls")
        can_revert = services.can(role, "revert")
        if last:
            st.caption(f"Last verified snapshot #{last['id']} · {str(last['created_at'])[:16]} UTC · `{last['sha256'][:12]}…`")
        confirm = st.checkbox("I understand reverting discards unverified uploads and later setting changes.", disabled=not can_revert)
        if st.button("Revert to last verified snapshot", disabled=not (can_revert and confirm and last)):
            def revert():
                with state.engine().begin() as conn:
                    return services.revert_to_last_verified(conn, ws["id"], user)
            if state.act("revert", revert) is not None:
                st.session_state.pop("scenario_result", None)
                st.toast("Reverted. Recorded in the audit log.")
                st.rerun()
        if ws["frozen_json"]:
            st.caption(f"Forecast frozen at {ws['frozen_json'].get('frozen_at')} by {ws['frozen_json'].get('frozen_by')}.")
            if st.button("Unfreeze forecast", disabled=not services.can(role, "freeze")):
                def unfreeze():
                    with state.engine().begin() as conn:
                        services.unfreeze_forecast(conn, ws["id"], user)
                    return True
                if state.act("unfreeze", unfreeze):
                    st.rerun()
        else:
            if st.button("Freeze forecast", disabled=not services.can(role, "freeze"),
                         help="Keeps today's forecast as the reference line while new data comes in."):
                def freeze():
                    with state.engine().begin() as conn:
                        desk, _, _ = load_desk(conn, ws, False)
                        if desk.forecast is None:
                            raise ValueError("There is no forecast to freeze yet.")
                        services.freeze_forecast(conn, ws["id"], user, {
                            "as_of": desk.as_of.isoformat(), "desk_sha256": desk.digest(),
                            "low": str(desk.forecast.low.balance), "low_date": desk.forecast.low.day.isoformat(),
                            "days": [{"date": d.day.isoformat(), "balance": str(d.balance)} for d in desk.forecast.days]})
                    return True
                if state.act("freeze", freeze):
                    st.rerun()
        try:
            with state.engine().begin() as conn:
                path, note = backup.daily_backup(conn, ws["id"])
        except state.DB_ERRORS:
            note = "Backup skipped: the database could not be read just now."
        st.caption("Backups: " + note)
        if not role or not services.can(role, "revert"):
            st.caption("Revert and freeze are Owner / CFO controls.")

    account_security(user)

    st.markdown("#### Thresholds & settings")
    s = settings_with_defaults(ws["settings_json"])
    editable = services.can(role, "settings")
    with st.form("settings"):
        a, b, c = st.columns(3)
        buffer = a.number_input(f"Minimum cash buffer ({ws['base_currency']})", min_value=0.0, max_value=999_999_999_999.0,
                                value=min(float(s["min_cash_buffer"] or 0), 999_999_999_999.0), step=1000.0,
                                disabled=not editable, help="0 means no buffer is set, so shortfalls are not flagged.")
        floor = b.number_input("Margin floor %", 0.0, 100.0, float(s["margin_floor_pct"]), 1.0, disabled=not editable)
        ceiling = c.number_input("Discount ceiling %", 0.0, 100.0, float(s["discount_ceiling_pct"]), 1.0, disabled=not editable)
        d, e, f = st.columns(3)
        week = d.number_input("'This week' = days", 1, 14, int(s["week_days"]), disabled=not editable)
        horizon = e.number_input("Forecast days", 7, 90, int(s["horizon_days"]), disabled=not editable)
        overdue = f.checkbox("Assume overdue supplier bills are paid today", bool(s["overdue_payables_today"]), disabled=not editable)
        review = st.toggle("Maker-Checker review: in a team, someone other than the uploader verifies each upload",
                           bool(s["maker_checker"]), disabled=not editable,
                           help="Leave on for multi-user teams. Owners who run the books alone can turn it off so "
                                "“Apply to Decision Desk” promotes data instantly. Every change is in the audit trail.")
        if st.form_submit_button("Save settings", disabled=not editable):
            def save():
                with state.engine().begin() as conn:
                    services.update_settings(conn, ws["id"], user, {
                        "min_cash_buffer": buffer or None, "margin_floor_pct": floor, "discount_ceiling_pct": ceiling,
                        "week_days": week, "horizon_days": horizon, "overdue_payables_today": overdue,
                        "maker_checker": review})
                return True
            if state.act("settings", save):
                st.rerun()
    if not editable:
        st.caption("Only the Owner / CFO can change thresholds.")

    st.markdown("#### People & roles")
    table(mem, {"name": "Name", "email": "Email", "role": "Role"})
    if services.can(role, "members") and not ws["is_sandbox"]:
        with st.form("member"):
            em = st.text_input("Email of an existing ClearView account")
            rl = st.selectbox("Role", list(services.ROLES), format_func=services.ROLES.get)
            if st.form_submit_button("Add or change"):
                def add():
                    with state.engine().begin() as conn:
                        services.add_member(conn, ws["id"], user, em, rl)
                    return True
                if state.act("member", add):
                    st.rerun()

    st.markdown("#### Snapshots")
    table(snaps, {"id": "#", "kind": "Kind", "name": "By", "created_at": "At (UTC)", "sha256": "SHA-256"})
    st.markdown("#### Audit log (newest first)")
    table([{"at": r["at"], "actor": r["actor"], "action": r["action"],
            "detail": ", ".join(f"{k}={v}" for k, v in r["detail_json"].items() if k != "mapping")[:160],
            "hash": r["hash"][:12]} for r in log], {"at": "At (UTC)", "actor": "Who", "action": "Action", "detail": "Detail", "hash": "Hash"})


def account_security(user):
    """Governance › Account security: authenticator-app 2-step sign-in for the signed-in registered user."""
    st.markdown("#### Account security")
    if user.get("is_sandbox") or not user.get("password_hash"):
        st.caption("2-step authenticator sign-in protects registered accounts. Sandbox personas have no password, "
                   "so the demo stays one click.")
        return
    with state.engine().begin() as conn:
        info = mfa.status(conn, user["id"])
    codes = st.session_state.get("mfa_codes")
    if codes and codes.get("uid") == user["id"]:
        st.success("Save these recovery codes now. Each works once if you lose your phone; they are not shown again.")
        st.code("\n".join(codes["codes"]), language=None)
        st.download_button("Download recovery codes", "\n".join(codes["codes"]) + "\n",
                           file_name="clearview-recovery-codes.txt", mime="text/plain")
        if st.button("I have saved them"):
            st.session_state.pop("mfa_codes", None)
            st.rerun()
    if info["enabled"]:
        st.markdown(f"2-step sign-in: **on** since {str(info['enabled_at'])[:16]} UTC · "
                    f"{info['recovery_left']} recovery code{'s' if info['recovery_left'] != 1 else ''} left.")
        with st.form("mfa_manage"):
            code = st.text_input("Current code from your app (or a recovery code to turn it off)", max_chars=32,
                                 autocomplete="one-time-code")
            a, b = st.columns(2)
            regen = a.form_submit_button("New recovery codes")
            off = b.form_submit_button("Turn off 2-step sign-in")
        if regen:
            def run():
                with state.engine().begin() as conn:
                    return mfa.regenerate(conn, user, code)
            new = state.act("mfa.regenerate", run)
            if new:
                st.session_state["mfa_codes"] = {"uid": user["id"], "codes": new}
                st.rerun()
        if off:
            def run_off():
                with state.engine().begin() as conn:
                    mfa.disable(conn, user, code)
                return True
            if state.act("mfa.disable", run_off):
                st.toast("2-step sign-in is off. Recorded in the audit log.")
                st.rerun()
        return
    st.markdown("2-step sign-in: **off**. Add an authenticator app (Google Authenticator, Microsoft Authenticator, "
                "1Password, Authy …) so a password alone cannot open this workspace.")
    setup = st.session_state.get("mfa_setup")
    if not (setup and setup.get("uid") == user["id"] and info["pending"]):
        if st.button("Set up authenticator app", type="primary"):
            def start():
                with state.engine().begin() as conn:
                    return mfa.begin(conn, user)
            started = state.act("mfa.begin", start)
            if started:
                secret, uri = started
                st.session_state["mfa_setup"] = {"uid": user["id"], "secret": secret, "uri": uri}
                st.rerun()
        return
    qr, steps = st.columns([1, 2], gap="large")
    qr.image(mfa.qr_png(setup["uri"]), caption="Scan with your authenticator app", width=200)
    with steps:
        st.markdown("1. Scan the code, or enter this setup key by hand (time-based, 6 digits):")
        st.code(" ".join(setup["secret"][i:i + 4] for i in range(0, len(setup["secret"]), 4)), language=None)
        with st.expander("Setup link (otpauth URI)"):
            st.code(setup["uri"], language=None)
        st.markdown("2. Enter the 6-digit code the app shows to switch 2-step sign-in on.")
        with st.form("mfa_activate"):
            code = st.text_input("6-digit code", max_chars=8, autocomplete="one-time-code")
            a, b = st.columns(2)
            confirm = a.form_submit_button("Verify & turn on", type="primary")
            cancel = b.form_submit_button("Cancel setup")
        if cancel:
            st.session_state.pop("mfa_setup", None)
            st.rerun()
        if confirm:
            def finish():
                with state.engine().begin() as conn:
                    return mfa.activate(conn, user, code)
            new = state.act("mfa.activate", finish)
            if new:
                st.session_state.pop("mfa_setup", None)
                st.session_state["mfa_codes"] = {"uid": user["id"], "codes": new}
                st.toast("2-step sign-in is on. Recorded in the audit log.")
                st.rerun()
