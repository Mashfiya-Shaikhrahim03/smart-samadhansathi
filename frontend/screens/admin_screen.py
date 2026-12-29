"""Admin Console — Pure Black & Cream Editorial UI (zero leftover old CSS)."""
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
from frontend.theme import inject_theme, render_page_banner, render_section_head, render_topbar


def _auth_card() -> bool:
    if st.session_state.get("admin_user"):
        return True

    # Centered, balanced editorial login card
    _, mid, _ = st.columns([1, 1.8, 1])
    with mid, st.container(border=True):
        login_tab, create_tab = st.tabs(["Admin sign in", "Create admin"])
        with login_tab:
            with st.form("admin_login", border=False):
                email = st.text_input("Email address", key="admin_login_email", placeholder="admin@samadhansathi.gov.in")
                password = st.text_input("Password", type="password", key="admin_login_password", placeholder="••••••••")
                if st.form_submit_button("Sign in", width="stretch"):
                    res = login_admin(email, password)
                    if res["success"]:
                        st.session_state["admin_user"] = res["user"]
                        st.rerun()
                    st.error(res["message"])
        with create_tab:
            st.caption("Requires `ADMIN_SETUP_KEY` configured in `.streamlit/secrets.toml`.")
            with st.form("admin_create", border=False):
                name = st.text_input("Full name", key="admin_create_name", placeholder="Administrator name")
                email = st.text_input("Email address", key="admin_create_email", placeholder="admin@samadhansathi.gov.in")
                password = st.text_input("Password (8+ characters)", type="password", key="admin_create_password", placeholder="At least 8 characters")
                key = st.text_input("Admin setup key", type="password", key="admin_create_key", placeholder="Setup key")
                if st.form_submit_button("Create admin account", width="stretch"):
                    res = register_admin(name, email, password, key)
                    (st.success if res["success"] else st.error)(res["message"])
    return False


def _change(officer_id: str, status: str):
    try:
        set_approval(officer_id, status)
    except Exception as e:
        st.session_state["admin_error"] = f"Could not update approval status: {str(e)[:140]}"


def _officer_row(officer: dict, actions: list, records: dict):
    matches, explanation = check_officer(officer, records)
    with st.container(border=True):
        info, *buttons = st.columns([5] + [1.2] * len(actions), vertical_alignment="center")
        info.markdown(f"**{officer['full_name']}** · `{officer['email']}`")
        info.caption(
            f"Officer ID: {officer.get('officer_id') or 'Not provided'} · "
            f"{officer['department']} · Requested {officer['created_at'][:10]}"
        )
        info.caption(("✓ Verified match — " if matches else "✕ Mismatch — ") + explanation)
        for col, (label, status) in zip(buttons, actions):
            col.button(
                label,
                key=f"{status}_{officer['id']}",
                width="stretch",
                type="primary" if status == "approved" else "secondary",
                disabled=(status == "approved" and not matches),
                on_click=_change,
                args=(officer["id"], status),
            )


def _official_list(records: dict):
    st.caption(
        "Add an officer only after external identity verification. "
        "Approval succeeds only when ID, name, and department match this directory."
    )
    with st.container(border=True):
        with st.form("directory_add", border=False):
            c1, c2, c3 = st.columns(3)
            officer_id = c1.text_input("Officer ID", key="dir_id", placeholder="e.g. MAH-WAT-014")
            name = c2.text_input("Full name (exact match)", key="dir_name", placeholder="Officer full name")
            department = c3.selectbox("Department", list(load_departments()), key="dir_dept")
            if st.form_submit_button("Save to official directory", width="stretch"):
                res = add_directory_record(officer_id, name, department)
                if res["success"]:
                    st.session_state["admin_flash"] = res["message"]
                    st.rerun()
                st.error(res["message"])

    st.write("")
    render_section_head("Verified Directory Records", f"{len(records)} active")
    for record in records.values():
        with st.container(border=True):
            info, btn = st.columns([5, 1.3], vertical_alignment="center")
            info.markdown(f"**`{record['officer_id']}`** · {record['full_name']}")
            info.caption(record["department"])
            if st.session_state.get("confirm_dir_remove") == record["officer_id"]:
                if btn.button("Confirm delete", key=f"dir_conf_{record['officer_id']}", type="primary", width="stretch"):
                    remove_directory_record(record["officer_id"])
                    st.session_state.pop("confirm_dir_remove", None)
                    st.rerun()
            else:
                if btn.button("Remove", key=f"dir_remove_{record['officer_id']}", width="stretch"):
                    st.session_state["confirm_dir_remove"] = record["officer_id"]
                    st.rerun()


def admin_screen():
    inject_theme()
    render_topbar("GOVERNMENT OF MAHARASHTRA · SYSTEM ADMINISTRATION CONSOLE")

    nav1, nav2, nav3 = st.columns([1.1, 1.4, 3.5], vertical_alignment="center")
    if nav1.button("← Home", key="adm_back_home", width="stretch"):
        st.session_state["nav_target"] = "home"
        st.rerun()
    if nav2.button("Extensions Lab", key="adm_ext_btn", width="stretch"):
        st.session_state["nav_target"] = "extensions"
        st.rerun()

    signed_in = bool(st.session_state.get("admin_user"))
    render_page_banner(
        "ADMINISTRATION / RESTRICTED ACCESS",
        "Officer Approvals & Governance" if signed_in else "Administrator Console",
        "Verify officers against the official directory, govern live policies, and review security logs."
        if signed_in
        else "Restricted access — sign in or create an administrator account using ADMIN_SETUP_KEY.",
    )

    if not _auth_card():
        return

    # Re-verify admin account on every run
    admin_profile = get_profile(st.session_state["admin_user"]["id"])
    if not admin_profile or admin_profile["role"] != "admin" or admin_profile.get("approval_status") != "approved":
        st.session_state.pop("admin_user", None)
        st.error("This administrator session is no longer valid. Please sign in again.")
        return

    top_l, top_r = st.columns([3, 1], vertical_alignment="center")
    top_l.caption(f"Signed in as **{admin_profile['full_name']}** (`{admin_profile['email']}`)")
    if top_r.button("Sign out", key="adm_logout_btn", width="stretch"):
        st.session_state.pop("admin_user", None)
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
        ("Approved", "approved", [("Revoke", "rejected")]),
        ("Rejected", "rejected", [("Approve", "approved")]),
    ]
    tabs = st.tabs(
        [f"{name} ({sum(o['approval_status'] == key for o in officers)})" for name, key, _ in groups]
        + [f"Official Directory ({len(records)})"]
    )
    with tabs[-1]:
        _official_list(records)
    for tab, (name, key, actions) in zip(tabs, groups):
        with tab:
            matching = [o for o in officers if o["approval_status"] == key]
            if not matching:
                st.info(f"No {name.lower()} officer requests.")
            for officer in matching:
                _officer_row(officer, actions, records)
