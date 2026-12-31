"""Admin page (address: /admin): create an admin, log in, approve or reject officer requests."""
import streamlit as st

from src.databases.db import login_admin, register_admin
from src.databases.grievances import all_open_grievances_for_policy, load_departments
from src.databases.officers import (
    add_directory_record, check_officer, list_officers, officer_records, remove_directory_record, set_approval,
)
from src.services.escalation import (
    advance_clock,
    check_sla_escalations,
    clock_offset_hours,
    get_grievance_timeline,
    now_utc as sim_now_utc,
    reset_clock,
)
from src.services.offline_queue import check_silent_citizens
from src.services.root_cause import find_cross_department_hypotheses
from src.services.tasks import (
    can_close_grievance,
    complete_task,
    list_tasks,
    list_transfers,
    seed_burst_pipe_tasks,
    transfer_task,
)
from src.services.policy_engine import (
    activate_version,
    batch_check_policy_cases,
    get_active_snapshot,
    get_version_log,
    list_available_versions,
    list_invalid_v3_files,
    list_work_orders,
    validate_invalid_v3_master,
)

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
    except Exception:
        st.session_state["admin_error"] = "Could not update. This Officer ID may already belong to an approved account."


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
            button.button("Remove", key=f"dir_remove_{record['officer_id']}", width="stretch",
                          on_click=remove_directory_record, args=(record["officer_id"],))


def live_policy_tab(admin_user: dict):
    """HackFusion 4.0 Extension 1: Live Policy & Schema Activation (V1 -> V2 -> V3 -> V4)."""
    snap = get_active_snapshot()
    st.markdown(f"### Active Policy: **{snap['version']}**  ·  Checksum `{snap['checksum']}`")
    st.caption(
        f"{len(snap['categories'])} categories · {len(snap['departments'])} departments · "
        f"{len(snap['local_rules'])} local taluka rules · {len(snap['fields'])} schema fields"
    )
    st.info("Changes take effect live while the app runs — zero code edits, zero restart, zero Supabase schema changes. "
            "Original grievance IDs, timestamps, attachments, and history stay preserved in Supabase; effective routing "
            "and idempotent work orders live in `data/policy_runtime.db`.")

    flash_msg = st.session_state.pop("policy_flash", None)
    if flash_msg:
        kind, text = flash_msg
        (st.success if kind == "ok" else st.error)(text)

    actor = admin_user.get("email") or admin_user.get("full_name") or "admin"
    st.markdown("#### 1. Activate Policy Snapshot (in order: V2 → V3 → V4)")
    cols = st.columns(len(list_available_versions()))
    for col, ver in zip(cols, list_available_versions()):
        label = f"{'✅ ' if ver == snap['version'] else ''}Activate {ver}"
        if col.button(label, key=f"act_pol_{ver}", width="stretch"):
            open_rows = all_open_grievances_for_policy()
            res = activate_version(ver, actor=actor, open_cases=open_rows)
            if res["success"]:
                re_info = res.get("reevaluation") or {}
                st.session_state["policy_flash"] = (
                    "ok",
                    f"{res['message']} Open cases evaluated: {re_info.get('evaluated', 0)}, "
                    f"closed skipped: {re_info.get('skipped_closed', 0)}, "
                    f"new work orders: {re_info.get('work_orders_created', 0)}.",
                )
            else:
                st.session_state["policy_flash"] = ("err", res["message"])
            st.rerun()

    st.markdown("#### 2. Test Invalid V3 Master Rejections (supplied folders untouched)")
    inv_files = list_invalid_v3_files()
    if inv_files:
        icols = st.columns(len(inv_files))
        for col, fn in zip(icols, inv_files):
            if col.button(f"Test {fn}", key=f"inv_{fn}", width="stretch"):
                res = validate_invalid_v3_master(fn, actor=actor)
                st.session_state["policy_invalid_result"] = res
                st.rerun()
    last_inv = st.session_state.get("policy_invalid_result")
    if last_inv:
        st.error(last_inv["message"])

    st.markdown("#### 3. Evaluation Dataset Check (24,000 organizer rows, zero LLM calls)")
    bcols = st.columns(3)
    for col, ver in zip(bcols, ("V2", "V3", "V4")):
        if col.button(f"Check {ver} (8,000 rows)", key=f"batch_{ver}", width="stretch"):
            with st.spinner(f"Checking all 8,000 {ver} policy_cases.csv rows..."):
                st.session_state["policy_batch_result"] = batch_check_policy_cases(ver)
    batch = st.session_state.get("policy_batch_result")
    if batch and batch.get("success"):
        st.success(f"{batch['version']} checked ({batch['stats']['total']} rows, 0 errors, demo date {batch['demo_date']})")
        st.json(batch["stats"])
        if batch.get("samples"):
            st.dataframe(batch["samples"], hide_index=True, width="stretch")

    st.markdown("#### 4. Activation History & Idempotent Work Orders")
    st.dataframe(get_version_log(25), hide_index=True, width="stretch")
    wos = list_work_orders()
    if wos:
        st.caption(f"Idempotent work orders stored: {len(wos)}")
        st.dataframe(wos[:50], hide_index=True, width="stretch")


def demo_tools_tab():
    """Extension 7: Simulated clock, SLA escalation runner, and unified grievance timeline."""
    cur_now = sim_now_utc()
    offset = clock_offset_hours()
    st.markdown("### Simulated Clock & Escalation Controls")
    st.info(f"**Simulated UTC time:** `{cur_now.strftime('%Y-%m-%d %H:%M:%S')}`  ·  Offset: **`+{offset}h`**")
    c1, c2, c3, c4, c5 = st.columns(5)
    for col, label, hrs in ((c1, "+1h", 1), (c2, "+12h", 12), (c3, "+24h", 24), (c4, "+72h", 72)):
        if col.button(label, key=f"clk_{label}", width="stretch"):
            advance_clock(hrs)
            st.rerun()
    if c5.button("Reset", key="clk_reset", width="stretch"):
        reset_clock()
        st.rerun()

    if st.button("Run SLA Escalation Check Now", type="primary", width="stretch"):
        open_rows = all_open_grievances_for_policy()
        acts = check_sla_escalations(open_rows)
        if acts:
            st.success(f"Processed {len(acts)} escalation(s).")
            st.json([{k: v for k, v in a.items() if k != "state"} for a in acts])
        else:
            st.info("No open cases crossed an escalation deadline at the current simulated time.")

    if st.button("Check Silent Citizens (48h / 12h urgent, max 3)", width="stretch"):
        open_rows = all_open_grievances_for_policy()
        rems = check_silent_citizens(open_rows)
        if rems:
            st.success(f"Sent {len(rems)} reminder(s). No case was closed by silence.")
            st.dataframe(rems, hide_index=True, width="stretch")
        else:
            st.info("No silent citizens due for a reminder right now.")

    st.markdown("#### Unified Grievance Timeline Viewer")
    tid = st.text_input("Grievance ID (e.g., 12 or GRV-000012)", key="demo_timeline_id").strip()
    if tid:
        events = get_grievance_timeline(tid)
        if not events:
            st.caption("No timeline events recorded yet for this ID.")
        else:
            st.dataframe(events, hide_index=True, width="stretch")

    st.markdown("#### Extension 3 Demo: Burst-Pipe Dependencies & Hand-Off Loop")
    demo_cid = "GRV-HF-003"
    if st.button("Load / Reset Burst-Pipe Demo Tasks (GRV-HF-003)", width="stretch"):
        seed_burst_pipe_tasks(demo_cid)
        st.rerun()
    tks = list_tasks(demo_cid)
    if tks:
        for t in tks:
            tag = "✅ DONE" if t["readiness"] == "done" else ("🟢 CAN START" if t["readiness"] == "ready" else f"⏳ WAITING ON {', '.join(t['waiting_on'])}")
            with st.container(border=True):
                st.write(f"**{t['task_id']}** · {t['title']} · `{tag}`")
                st.caption(f"Owner: {t['owner_dept_name']} · Due: {t['deadline']}" + (f" · 🚨 Escalated: {t['escalated_to']}" if t.get("escalated_to") else ""))
                c_a, c_b, c_c = st.columns(3)
                if t["readiness"] == "ready" and c_a.button("Complete", key=f"adm_done_{t['task_id']}"):
                    complete_task(t["task_id"])
                    st.rerun()
                if c_b.button("Transfer → PWD (no progress)", key=f"adm_x1_{t['task_id']}"):
                    r = transfer_task(t["task_id"], "D001", "Public Works Department", progress_made=False)
                    (st.error if r.get("blocked_loop") else st.info)(r["message"])
                    st.rerun()
                if c_c.button("Transfer → Electricity (no progress)", key=f"adm_x2_{t['task_id']}"):
                    r = transfer_task(t["task_id"], "D005", "Electricity Distribution Department", progress_made=False)
                    (st.error if r.get("blocked_loop") else st.info)(r["message"])
                    st.rerun()
        ok_close, rem = can_close_grievance(demo_cid)
        st.caption("Closure gate: **Allowed**" if ok_close else f"Closure gate: **BLOCKED** — waiting on {', '.join(rem)}")
        xfers = list_transfers(demo_cid)
        if xfers:
            st.dataframe(xfers, hide_index=True, width="stretch")

    st.markdown("#### Extension 6: Cross-Department Root-Cause Hypotheses")
    try:
        from src.databases.history import history_rows
        cats = get_active_snapshot()["categories"]
        hyps = find_cross_department_hypotheses(history_rows(), cats)
        if not hyps:
            st.caption("No cross-department recurring hypotheses detected.")
        for h in hyps[:5]:
            with st.container(border=True):
                st.write(f"**{h['locality']}** — {', '.join(h['sectors'])} ({h['case_count']} cases, {h['span_days']}d)")
                st.write(h["hypothesis"])
                st.caption("Cases: " + ", ".join(f"{c['id']} ({c['date']})" for c in h["cited_cases"][:6]))
                st.caption(h["uncertainty"])
                st.info(f"Preventive inspection (officer review only): {h['recommended_action']}")
    except Exception as e:
        st.caption(f"Root-cause check unavailable: {e}")


def admin_screen():
    st.html(CSS)
    signed_in = bool(st.session_state.get("admin_user"))
    st.markdown(HEADER.format(
        title="Officer approvals" if signed_in else "Admin",
        sub="Check each officer against the official list, then approve or reject" if signed_in
        else "Log in, or create an admin account with the setup key").replace("\n", ""),
        unsafe_allow_html=True)
    if not logged_in():
        return
    st.caption(f"Logged in as {st.session_state['admin_user']['full_name']}")
    if st.button("Log out of admin"):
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
        ("Approved", "approved", [("Remove", "rejected")]),
        ("Rejected", "rejected", [("Approve", "approved")]),
    ]
    tabs = st.tabs([f"{name} ({sum(o['approval_status'] == key for o in officers)})"
                    for name, key, _ in groups] + ["Official officer list", "Live policy updates", "Demo tools"])
    with tabs[-3]:
        official_list(records)
    with tabs[-2]:
        live_policy_tab(st.session_state["admin_user"])
    with tabs[-1]:
        demo_tools_tab()
    for tab, (name, key, actions) in zip(tabs[:len(groups)], groups):
        with tab:
            matching = [o for o in officers if o["approval_status"] == key]
            if not matching:
                st.info(f"No {name.lower()} officers.")
            for officer in matching:
                officer_row(officer, actions, records)