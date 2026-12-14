"""ClearView — Weekly cash & margin Decision Desk for UAE SMEs."""
import logging
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="ClearView Business Intelligence", page_icon="◈", layout="wide",
                   initial_sidebar_state="collapsed")

from clearview import services  # noqa: E402
from clearview.ui import state, theme  # noqa: E402

theme.inject()
from clearview.ui import motion  # noqa: E402

motion.install()
MASTHEAD = Path(__file__).with_name("masthead.html").read_text(encoding="utf-8")
PERSONAS = {"owner": "Mariam · Owner / CFO", "accountant": "Rahul · Accountant / Maker", "operations": "Yousef · Operations Lead"}


def masthead(scene: str):
    components.html(MASTHEAD.replace("__SCENE__", scene), height=290)


def second_step(pending: dict):
    """After a correct password on an account with 2-step sign-in: the authenticator code."""
    with st.container(border=True):
        st.markdown("#### 2-step verification")
        st.caption(f"Signing in as {pending['email']}. Enter the 6-digit code from your authenticator app, "
                   "or one of your recovery codes.")
        with st.form("mfa_signin"):
            code = st.text_input("Authentication code", max_chars=32, autocomplete="one-time-code")
            go, back = st.columns([1, 4])
            verify = go.form_submit_button("Verify", type="primary")
            cancel = back.form_submit_button("Cancel")
        if cancel:
            state.cancel_mfa()
            st.rerun()
        if verify:
            err = state.verify_mfa(code)
            if err:
                st.error(err)
            else:
                st.rerun()


def landing():
    masthead("finance")
    pending = state.mfa_pending()
    if pending:
        second_step(pending)
    st.markdown('<div class="cv-hero"><h2>What needs my attention this week?</h2><p>ClearView reads the Excel or CSV '
                'exports you already have, asks you to confirm what each column means, and builds one auditable weekly '
                'desk: overdue receipts, supplier payments, a 30-day cash-buffer forecast and job margins — every '
                'number linked to its source rows.</p></div>', unsafe_allow_html=True)
    from clearview.ui.webgl import hero
    hero(height=340, copy='<div style="position:absolute;left:18px;bottom:14px;z-index:3;color:#93A1A8;font-size:12px">'
                          'Six scattered spreadsheets → one 30-day decision desk. Teal: above your cash buffer · copper: below it.</div>')
    c1, c2 = st.columns([1, 2])
    if c1.button("Enter Live Sandbox  →", type="primary", width="stretch",
                 help="Opens a private, pre-loaded fictional UAE garage & transport business. No sign-up. Deleted after 24 hours."):
        with st.spinner(state.OPENING):
            state.enter_sandbox()
        st.rerun()
    c2.markdown('<div class="cv-note">One click, no login: you become <b>Mariam Haddad, Owner / CFO</b> of a fictional '
                'Dubai garage &amp; transport company, and can switch to the Accountant or Operations Lead at any time.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="cv-steps"><div><b>1 · Review</b>Overdue receipts, bills due and the cash low point — open any '
                'card to see the formula and source rows.</div><div><b>2 · Test a decision</b>Collect an overdue invoice or '
                'move a bill and compare with the baseline. The workbook never changes.</div><div><b>3 · Sign off &amp; export</b>'
                'Record the owner sign-off, then download the management PDF, Excel or JSON.</div></div>', unsafe_allow_html=True)
    tab_guide, tab_in, tab_new = st.tabs(["Executive overview & UAE guide", "Sign in", "Create a workspace"])
    with tab_in:
        if pending:
            st.caption("Finish the 2-step verification at the top of the page, or cancel it to start again.")
        with st.form("signin"):
            email = st.text_input("Email")
            pw = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in"):
                err = state.sign_in(email, pw)
                if err:
                    st.error(err)
                else:
                    st.rerun()
    with tab_new:
        with st.form("register"):
            name = st.text_input("Your name")
            company = st.text_input("Business name")
            email = st.text_input("Work email")
            pw = st.text_input("Password (10+ characters)", type="password")
            if st.form_submit_button("Create workspace"):
                err = state.register(name, email, pw, company)
                if err:
                    st.error(err)
                else:
                    st.rerun()
        st.caption("Your workspace starts empty and you are its Owner / CFO.")
    with tab_guide:
        from clearview.ui import guide_page
        guide_page.render(False)


def session_bar(user, ws, role):
    left, right = st.columns([6, 1])
    with left:
        st.markdown(f'<div class="cv-bar"><div><span>Signed in as</span> <b>{theme.esc(user["name"])}</b> · '
                    f'<span class="cv-tag" style="color:{theme.TEAL}">{theme.esc(services.ROLES[role])}</span> '
                    f'<span>· {theme.esc(ws["name"])}{" · private sandbox, deleted after 24 h" if ws["is_sandbox"] else ""}'
                    f'</span></div></div>', unsafe_allow_html=True)
    with right:
        st.button("Sign out", on_click=state.sign_out, width="stretch")
    if ws["is_sandbox"]:
        key = f"persona_{role}"

        def switch():
            if st.session_state.get(key):
                state.switch_persona(st.session_state[key])
        st.segmented_control("Switch role (sandbox)", list(PERSONAS), format_func=PERSONAS.get, default=role, key=key,
                             on_change=switch)


def main():
    state.startup()
    if st.query_params.get("sandbox") == "1" and not state.signed_in():
        state.enter_sandbox()
        st.query_params.clear()
    st.badge("DB: " + state.badge_label(), color="gray")
    problem = st.session_state.pop("flash_error", None)
    if problem:
        st.warning(problem)
    if not state.signed_in():
        landing()
        return
    user, ws, role = state.current()
    page = state.page()
    masthead("operations" if page == "Operations" else "finance")
    session_bar(user, ws, role)
    if st.session_state.pop("flash", None) == "sandbox":
        st.toast("Sandbox ready — fictional data, private to you.")
    choice = st.segmented_control("Go to", state.PAGES, default=page, key=f"nav_{page}", label_visibility="collapsed")
    if choice and choice != page:
        state.go(choice)
        st.rerun()
    if ws["is_sandbox"] and page == "Decision Desk":
        st.markdown('<div class="cv-steps"><div><b>Step 1 · Review</b>Open “Show calculation &amp; source rows” on any card.</div>'
                    '<div><b>Step 2 · Test</b>In “Test a decision”, try collecting the overdue Desert Line invoice.</div>'
                    '<div><b>Step 3 · Sign off &amp; export</b>Sign off at the bottom, then Reports › Management PDF.</div></div>',
                    unsafe_allow_html=True)
    if page == "Decision Desk":
        from clearview.ui import desk_page
        desk_page.render(user, ws, role)
    elif page == "Data & Mapping":
        from clearview.ui import data_page
        data_page.render(user, ws, role)
    elif page == "Guide":
        from clearview.ui import guide_page
        guide_page.render(True, role)
    else:
        from clearview.ui import other_pages
        {"Operations": other_pages.operations, "Reports": other_pages.reports_page,
         "Governance": other_pages.governance}[page](user, ws, role)


def run():
    """Page-level safety net: no traceback ever reaches a visitor; saved data stays as it was."""
    try:
        main()
    except state.DB_ERRORS as exc:  # Streamlit's rerun/stop signals are BaseException and pass through
        logging.warning("ClearView page stopped: database unavailable (%s)", type(exc).__name__)
        st.error(state.UNREACHABLE)
        st.button("Try again", type="primary")
    except Exception:
        logging.exception("ClearView page error")
        st.error("Something went wrong while drawing this page. Your saved data is safe. "
                 "Please try again; if it keeps happening, sign out and back in.")
        st.button("Try again", type="primary")
    footer()


def footer():
    """One quiet line: which commit is live, to check a deployment at a glance."""
    from clearview import build
    st.caption(f"ClearView · {build.tag()}", help="The code version serving this page.")


run()
