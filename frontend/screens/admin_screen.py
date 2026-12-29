"""Admin page (address: /admin): create an admin, log in, approve or reject officer requests."""
import streamlit as st

from backend.databases.db import login_admin, register_admin
from backend.databases.grievances import load_departments
from backend.databases.officers import (
    add_directory_record,
    check_officer,
    get_profile,
    list_officers,
    officer_records,
    remove_directory_record,
    set_approval,
)
from frontend.theme import inject_theme, render_gov_ribbon, render_page_banner

CSS = """
<style>
[data-testid="stAppViewContainer"] { background: #F3F6FA; }
[data-testid="stHeader"] { display: none; }
[data-testid="stMainBlockContainer"] { max-width: 1120px; padding-top: 0 !important; padding-bottom: 2rem; }
.gov-strip, .tricolor { width: 100vw; margin-left: calc(50% - 50vw); }
.gov-strip { background: #142C4B; color: #E8EEF7; padding: 7px 22px; font-size: 11px; letter-spacing: .35px; text-align: center; }
.tricolor { height: 4px; background: linear-gradient(to right, #FF9933 0 33.33%, #FFFFFF 33.33% 66.66%, #138808 66.66% 100%); }
.brand { display: flex; align-items: center; gap: 12px; padding: 7px 0; }
.brand-icon { width: 43px; height: 43px; border-radius: 10px; background: #173B65; color: white;
    display: flex; align-items: center; justify-content: center; font-size: 21px; font-weight: 800; }
.brand-name { color: #173B65; font-size: 17px; font-weight: 800; line-height: 1.3; }
.brand-sub { color: #64748B; font-size: 10px; letter-spacing: .8px; font-weight: 600; }
.admin-banner { background: linear-gradient(120deg, #173B65, #24568A); border-radius: 14px; padding: 26px 25px;
    text-align: center; margin: 16px 0 24px 0; border-bottom: 4px solid #E69A35; box-shadow: 0 8px 22px rgba(23,59,101,.15); }
.admin-banner h1 { color: #fff !important; font-size: 28px; font-weight: 800; margin: 0 0 6px 0; }
.admin-banner p { color: #E0EAF5; font-size: 13px; margin: 0; }
[data-testid="stMainBlockContainer"] label p, [data-testid="stMainBlockContainer"] [data-testid="stCaptionContainer"] { color: #334155; }
[data-testid="stMainBlockContainer"] button[role="tab"] p { color: #172B45; font-weight: 650; }
[data-testid="stVerticalBlockBorderWrapper"] { background: #FFFFFF; border-color: #E2E8F0 !important; border-radius: 12px; box-shadow: 0 4px 14px rgba(15,23,42,.055); }
[data-testid="stFormSubmitButton"] button, [data-testid="stMainBlockContainer"] button[kind="secondary"] { border-radius: 7px; min-height: 40px; font-weight: 650; }
[data-testid="stFormSubmitButton"] button { background: #173B65; border: none; }
[data-testid="stFormSubmitButton"] button p { color: #fff; }
[data-testid="stFormSubmitButton"] button:hover { background: #24568A; }
</style>
"""

HEADER = """
<div class="gov-strip">Government of Maharashtra · Citizen Grievance Portal</div>
<div class="tricolor"></div>
<div class="brand"><div class="brand-icon">S</div><div>
<div class="brand-name">Smart SamadhanSathi</div><div class="brand-sub">ADMIN PORTAL</div></div></div>
<div class="admin-banner"><h1>{title}</h1><p>{sub}</p></div>
"""


def logged_in() -> bool:
    if st.session_state.get("admin_user"):
        return True

    login_tab, create_tab = st.tabs(["Admin login", "Create admin"])
    with login_tab:
        with st.form("admin_login", border=False):
            email = st.text_input("Email", key="admin_login_email")
            password = st.text_input("Password", type="password", key="admin_login_password")
            if st.form_submit_button("Log in", width="stretch"):
                result = login_admin(email, password)
                if result["success"]:
                    st.session_state["admin_user"] = result["user"]
                    st.rerun()
                st.error(result["message"])
    with create_tab:
        st.caption("You need the admin setup key from the project's secrets.toml.")
        with st.form("admin_create", border=False):
            name = st.text_input("Full name", key="admin_create_name")
            email = st.text_input("Email", key="admin_create_email")
            password = st.text_input("Password (8+ characters)", type="password", key="admin_create_password")
            key = st.text_input("Admin setup key", type="password", key="admin_create_key")
            if st.form_submit_button("Create admin", width="stretch"):
                result = register_admin(name, email, password, key)
                (st.success if result["success"] else st.error)(result["message"])
    return False


def change(officer_id: str, status: str):
    try:
        set_approval(officer_id, status)
    except Exception as e:
        st.session_state["admin_error"] = f"Could not update approval status: {str(e)[:140]}"


def officer_row(officer: dict, actions: list, records: dict):
    matches, explanation = check_officer(officer, records)
    with st.container(border=True):
        info, *buttons = st.columns([5] + [1] * len(actions), vertical_alignment="center")
        info.markdown(f"**{officer['full_name']}** · {officer['email']}")
        info.caption(f"ID: {officer.get('officer_id') or 'not given'} · {officer['department']} · "
                     f"requested {officer['created_at'][:10]}")
        info.caption(("✅ " if matches else "❌ ") + explanation)
        for column, (label, status) in zip(buttons, actions):
            # An officer can only be approved when the official list agrees
            column.button(label, key=f"{status}_{officer['id']}", width="stretch",
                          disabled=status == "approved" and not matches,
                          on_click=change, args=(officer["id"], status))


def official_list(records: dict):
    """The trusted list that officer requests are checked against."""
    st.caption("Add an officer here only after you have verified them outside this app. "
               "Approval works only when Officer ID, name and department match this list.")
    with st.form("directory_add", border=False):
        c1, c2, c3 = st.columns(3)
        officer_id = c1.text_input("Officer ID", key="dir_id")
        name = c2.text_input("Full name (as in the request)", key="dir_name")
        department = c3.selectbox("Department", list(load_departments()), key="dir_dept")
        if st.form_submit_button("Save to official list", width="stretch"):
            result = add_directory_record(officer_id, name, department)
            if result["success"]:
                st.session_state["admin_flash"] = result["message"]
                st.rerun()
            st.error(result["message"])
    for record in records.values():
        with st.container(border=True):
            info, button = st.columns([5, 1], vertical_alignment="center")
            info.markdown(f"**{record['officer_id']}** · {record['full_name']}")
            info.caption(record["department"])
            if st.session_state.get("confirm_dir_remove") == record["officer_id"]:
                if button.button("Confirm Delete", key=f"dir_conf_{record['officer_id']}", width="stretch", type="primary"):
                    remove_directory_record(record["officer_id"])
                    st.session_state.pop("confirm_dir_remove", None)
                    st.rerun()
            else:
                if button.button("Remove", key=f"dir_remove_{record['officer_id']}", width="stretch"):
                    st.session_state["confirm_dir_remove"] = record["officer_id"]
                    st.rerun()


def admin_screen():
    inject_theme()
    render_gov_ribbon("GOVERNMENT OF MAHARASHTRA · SYSTEM ADMINISTRATION CONSOLE")
    signed_in = bool(st.session_state.get("admin_user"))
    render_page_banner(
        "Officer Approvals & Governance" if signed_in else "Administrator Console",
        "Verify officers against the official directory, manage live policies, and audit security events"
        if signed_in
        else "Restricted access — log in or create an admin account using ADMIN_SETUP_KEY",
        variant="burgundy",
    )
    if st.button("← Back to Home", key="adm_back_home"):
        st.session_state["nav_target"] = "home"
        st.rerun()
    if not logged_in():
        return
    # Re-verify admin account on every run so demotion/revocation takes effect immediately
    admin_profile = get_profile(st.session_state["admin_user"]["id"])
    if not admin_profile or admin_profile["role"] != "admin" or admin_profile.get("approval_status") != "approved":
        st.session_state.pop("admin_user", None)
        st.error("This admin session is no longer valid. Please log in again.")
        return
    st.caption(f"Logged in as {admin_profile['full_name']}")
    ac1, ac2 = st.columns([1, 1])
    if ac1.button("Log out of admin"):
        st.session_state.pop("admin_user", None)
        st.rerun()
    if ac2.button("Open Live Policy & Extensions Lab"):
        st.session_state["nav_target"] = "extensions"
        st.rerun()

    flash = st.session_state.pop("admin_flash", None)
    if flash:
        st.success(flash)
    error = st.session_state.pop("admin_error", None)
    if error:
        st.error(error)
    officers = list_officers()
    records = officer_records()
    groups = [
        ("Pending", "pending", [("Approve", "approved"), ("Reject", "rejected")]),
        ("Approved", "approved", [("Remove", "rejected")]),
        ("Rejected", "rejected", [("Approve", "approved")]),
    ]
    tabs = st.tabs([f"{name} ({sum(o['approval_status'] == key for o in officers)})"
                    for name, key, _ in groups] + ["Official officer list"])
    with tabs[-1]:
        official_list(records)
    for tab, (name, key, actions) in zip(tabs, groups):
        with tab:
            matching = [o for o in officers if o["approval_status"] == key]
            if not matching:
                st.info(f"No {name.lower()} officers.")
            for officer in matching:
                officer_row(officer, actions, records)