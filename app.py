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

motion.install(f"{st.session_state.get('wid', '')}:{st.session_state.get('cv_data_rev', 0)}" if st.session_state.get("wid") else "")

# Preserve bookmarked workspaces and deep links. The branded page launches this app.
st.html("""
<style>
a.aw-product, a.aw-product:visited {
  display:flex; justify-content:center; align-items:center; gap:8px;
  min-height:40px; padding:0 4px; background:#110e0c; color:#ffda97;
  text-decoration:none; font:500 clamp(12px,3.6vw,15px)/1.3 system-ui,sans-serif;
  border-bottom:1px solid #805f39;
}
a.aw-product:is(:hover,:focus-visible) {color:#fff3d9; background:#30231b}
a.aw-product:focus-visible {outline:2px solid #ffda97; outline-offset:-3px}
@media (prefers-reduced-motion:no-preference) {
  .aw-product span {animation:aw-unfold .65s ease-out}
  .aw-product b {transition:transform .25s ease}
  .aw-product:is(:hover,:focus-visible) b {transform:translate(2px,-2px)}
}
@keyframes aw-unfold {from{opacity:0; transform:translateY(5px)}}
</style>
<a class="aw-product" href="https://clearview.anjalowilson.com/" target="_blank" rel="noopener noreferrer">
  <span>clearview.anjalowilson.com</span><b aria-hidden="true">↗</b>
</a>
""")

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
    st.markdown('<div class="cv-hero"><h2>Is my business profitable — and when does the cash arrive?</h2><p>Drop the Excel '
                'report you already export from Zoho, QuickBooks, Sage or Tally. ClearView recognises every sheet, keeps the '
                'figures your file states apart from anything that depends on timing, and answers in plain words — in under '
                'a minute.</p></div>', unsafe_allow_html=True)
    from clearview.ui import guided
    guided.progress(1)
    c1, c2 = st.columns([1, 2])
    if c1.button("Open Live Demo (1 Click)", type="primary", width="stretch",
                 help="Opens a private, pre-loaded fictional UAE business. No sign-up. Deleted after 24 hours."):
        with st.spinner(state.OPENING):
            state.enter_sandbox()
        st.rerun()
    c2.markdown('<div class="cv-note">One click, no login: you become <b>Mariam Haddad, Owner / CFO</b> of a fictional '
                'Dubai garage &amp; transport company. Drop the sample clinic report on the Data page to see the '
                'insurance-cycle verdict.</div>', unsafe_allow_html=True)
    with st.expander("Client Sign In / Create Account", expanded=bool(pending)):
        if pending:
            st.caption("Finish the 2-step verification at the top of the page, or cancel it to start again.")
        sign, new = st.columns(2, gap="large")
        with sign:
            st.markdown("**Sign in**")
            with st.form("signin"):
                email = st.text_input("Email")
                pw = st.text_input("Password", type="password")
                if st.form_submit_button("Sign in"):
                    err = state.sign_in(email, pw)
                    if err:
                        st.error(err)
                    else:
                        st.rerun()
        with new:
            st.markdown("**Create account**")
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
    with st.expander("Executive overview & UAE guide"):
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
    masthead("finance")
    session_bar(user, ws, role)
    if st.session_state.pop("flash", None) == "sandbox":
        st.toast("Sandbox ready — fictional data, private to you.")
    choice = st.segmented_control("Go to", state.PAGES, default=page, key=f"nav_{page}", label_visibility="collapsed")
    if choice and choice != page:
        state.go(choice)
        st.rerun()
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
