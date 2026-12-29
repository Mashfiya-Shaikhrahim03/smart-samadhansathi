"""Officer Command Dashboard — Pure Black & Cream Editorial UI (zero leftover old CSS)."""
import hashlib
import re
from datetime import datetime, timezone

import streamlit as st

from backend.databases.grievances import (
    attachment_link,
    load_categories,
    load_departments,
    names_of,
    officer_complaints,
    tracking,
    update_grievance,
)
from backend.databases.officers import get_profile
from backend.services.alerts import alert_clusters, alert_sla
from backend.services.briefing import fact_lines, facts, summarise
from backend.services.duplicates import find_duplicates
from backend.services.memory import find_similar_cached, hide_contact
from backend.services.performance import by_officer, deadline, is_overdue, summary
from backend.services.policy_engine import get_active_snapshot
from backend.services.security_guard import guard_retrieved_cases
from backend.services.sla import nice, state as sla_state
from frontend.theme import inject_theme, render_html, render_page_banner, render_topbar

PRIORITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
DOT = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢"}
OPEN = ("Submitted", "In Progress")
STATUSES = ["Submitted", "In Progress", "Resolved", "Closed"]


def sla_text(row: dict, categories: dict) -> str:
    end = deadline(row, categories)
    if row["status"] in OPEN:
        found = sla_state(row, categories)
        if found and found[0] == "at_risk":
            return f"Due in {nice(found[1])}"
        left = end - datetime.now(timezone.utc)
        hours = int(abs(left.total_seconds()) // 3600)
        if left.total_seconds() < 0:
            return f"Overdue {max(hours // 24, 1)}d" if hours >= 24 else f"Overdue {max(hours, 1)}h"
        return f"{hours // 24}d left" if hours >= 24 else f"{hours}h left"
    return "Late" if is_overdue(row, categories) else "On time"


def side_bar(user: dict, active_version: str) -> str:
    with st.sidebar:
        st.markdown(f"### {user['full_name']}")
        st.caption(f"OFFICER · POLICY {active_version}")
        show = st.radio("Queue View", ["Open", "Resolved", "All"], key="officer_filter")
        st.divider()
        if st.button("Extensions Lab", width="stretch"):
            st.session_state["nav_target"] = "extensions"
            st.rerun()
        if st.button("Sign out", width="stretch"):
            for name in ("user", "access_token", "refresh_token", "summary"):
                st.session_state.pop(name, None)
            st.rerun()
    return show


def similar_cases(row: dict, category: dict, department_id: str, protected: bool):
    with st.expander("Similar past cases (RAG evidence only)"):
        if protected:
            st.caption("Protected case: text is excluded from external embedding search.")
            return
        cases = find_similar_cached(category.get("subcategory") or "", row["complaint_text"], department_id, sensitive=False)
        cases = guard_retrieved_cases(cases, case_id=f"GRV-{row['id']:06d}")
        if not cases:
            st.caption("No similar past cases found.")
        for c in cases:
            days = c.get("days_to_resolve")
            st.markdown(f"**`{c['grievance_id']}`** · {c['subcategory']} · {c['locality']} · {c['similarity']:.0%} match")
            if c.get("injection_warning"):
                st.warning("Adversarial text detected inside historical record and neutralized.")
            if c.get("complaint_text"):
                st.caption(hide_contact(c["complaint_text"]))
            st.caption(
                f"Resolution: {hide_contact(c.get('resolution_text')) or 'pending'}"
                + (f" · {days} days" if days is not None else "")
                + f" · Feedback: {c.get('citizen_feedback') or 'none'}"
            )


def complaint_detail(user: dict, department_id: str, row: dict, categories: dict, similar_to: list):
    category = categories.get(row["category_id"]) or {}
    protected = bool(category.get("sensitive") or category.get("identity_hiding"))
    st.markdown(f"### `GRV-{row['id']:06d}`")
    st.caption(f"{DOT[row['priority']]} {row['priority']} · {row['status']} · Due {deadline(row, categories):%d %b %Y} ({sla_text(row, categories)})")
    st.markdown(f"**{category.get('subcategory', 'Uncategorised')}** — {row['locality']}")
    st.write(hide_contact(row["complaint_text"]))
    how = "Auto-routed" if row.get("decision") == "AUTO_RESOLVE" else "Human review required"
    st.caption(f"{how}: {hide_contact(row.get('decision_reason')) or 'No policy check recorded'}")
    st.caption(f"Filed {row['created_at'][:10]}")
    if similar_to:
        st.info("Possible duplicate of " + ", ".join(f"GRV-{n:06d}" for n in similar_to) + " (same area, last 7 days).")
    if protected:
        st.warning("Protected case — citizen identity is hidden.")
    for number, path in enumerate(row.get("attachments") or [], 1):
        url = attachment_link(path)
        if url:
            st.link_button(f"Open attachment {number}", url)
        else:
            st.caption(f"Attachment {number} unavailable.")

    if row["status"] == "Closed":
        st.info("Closed after citizen confirmation.")
        if row.get("resolution_text"):
            st.caption(f"Reply: {hide_contact(row['resolution_text'])}")
        return

    similar_cases(row, category, department_id, protected=protected)

    with st.form(f"update_{row['id']}", border=False):
        options = ["In Progress", "Resolved"]
        status = st.radio(
            "Update status",
            options,
            horizontal=True,
            index=options.index(row["status"]) if row["status"] in options else 0,
        )
        reply = st.text_area("Officer response", value=hide_contact(row.get("resolution_text") or ""), height=90)
        if st.form_submit_button("Save update", width="stretch"):
            if status == "Resolved" and not reply.strip():
                st.error("Please record the action taken before marking resolved.")
            else:
                if update_grievance(row["id"], department_id, user["id"], status, reply.strip()):
                    st.rerun()
                st.error("Could not update. Complaint is not open for your department.")


def search_id(text: str, row: dict) -> bool:
    cleaned = text.strip().upper()
    if cleaned in ("GRV", "GRV-", "-"):
        return True
    digits = re.sub(r"\D", "", cleaned)
    if digits and int(digits) == row["id"]:
        return True
    return bool(digits) and digits in f"{row['id']:06d}"


def filters(rows: list, show: str):
    c1, c2, c3, c4 = st.columns([1.2, 1.5, 1.3, 1.3])
    text = c1.text_input("Search ID", placeholder="GRV-000012 or 12", key="officer_search").strip()
    status = c2.multiselect("Status", STATUSES, key="officer_status", placeholder="All statuses")
    priority = c3.multiselect(
        "Priority",
        list(PRIORITY),
        key="officer_priority",
        placeholder="All priorities",
        format_func=lambda p: f"{DOT[p]} {p.title()}",
    )
    dates = c4.date_input("Filed between", value=(), key="officer_dates", format="DD/MM/YYYY")

    def keep(r):
        filed = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).date()
        return (
            (show == "All" or (show == "Open") == (r["status"] in OPEN))
            and (not text or search_id(text, r))
            and (not status or r["status"] in status)
            and (not priority or r["priority"] in priority)
            and (len(dates) == 0 or filed >= dates[0])
            and (len(dates) < 2 or filed <= dates[1])
        )

    return [r for r in rows if keep(r)], (show, text, tuple(status), tuple(priority), tuple(map(str, dates)))


def summary_box(rows: list, categories: dict):
    lines = fact_lines(facts(rows, categories))
    if not lines:
        return
    key = tuple(sorted((r["id"], r["status"], r["priority"]) for r in rows))
    with st.expander("Executive Briefing (exact counts + optional AI overview)", expanded=True):
        for line in lines:
            st.write(f"• {line}")
        if st.button("Generate AI Overview", key="summary_button"):
            with st.spinner("Generating briefing…"):
                st.session_state["summary"] = {"key": key, **summarise(rows, categories)}
        saved = st.session_state.get("summary")
        if saved and saved["key"] == key:
            if saved["text"]:
                st.info(saved["text"])
                st.caption("AI summary (contacts redacted, protected cases excluded). Guidance only.")
            elif saved["error"]:
                st.warning("AI overview unavailable right now. Exact counts above remain valid.")


def complaints_view(user: dict, department_id: str, rows: list, incidents: list, duplicates: list,
                    categories: dict, show: str):
    for incident in incidents:
        name = (categories.get(incident["category_id"]) or {}).get("subcategory")
        ids = ", ".join(f"GRV-{n:06d}" for n in incident["ids"])
        st.error(
            f"CLUSTER ALERT: {incident['people']} citizens reported **{name}** in "
            f"**{incident['locality']}, {incident.get('district') or ''}** (7-day window). Related: {ids}"
        )
    repeated = {n for incident in incidents for n in incident["ids"]}
    twins = {n: [m for m in group["ids"] if m != n] for group in duplicates for n in group["ids"]}

    for level in ("CRITICAL", "HIGH"):
        urgent = [r for r in rows if r["priority"] == level and r["status"] in OPEN]
        if urgent:
            st.warning(f"{DOT[level]} {len(urgent)} open {level.title()} priority case(s): " + ", ".join(f"GRV-{r['id']:06d}" for r in urgent))

    risky = {"at_risk": [], "breached": []}
    for r in rows:
        found = sla_state(r, categories)
        if found:
            risky[found[0]].append((r, found[1]))
    if risky["breached"]:
        st.error(f"SLA BREACHED ({len(risky['breached'])}): " + ", ".join(f"GRV-{r['id']:06d} (+{nice(t)})" for r, t in risky["breached"]))
    if risky["at_risk"]:
        st.warning(f"SLA AT RISK ({len(risky['at_risk'])}): " + ", ".join(f"GRV-{r['id']:06d} (due {nice(t)})" for r, t in risky["at_risk"]))

    if not rows:
        st.info("No complaints assigned to this department yet.")
        return

    summary_box(rows, categories)
    visible, state = filters(rows, show)
    if not visible:
        st.info("No complaints match the active filters.")
        return
    visible.sort(key=lambda r: (r["priority"] != "CRITICAL", r["id"] not in repeated, PRIORITY[r["priority"]], r["id"]))

    table = [{
        "ID": f"GRV-{r['id']:06d}" + (" [CLUSTER]" if r["id"] in repeated else "") + (" [DUP]" if r["id"] in twins else ""),
        "Priority": f"{DOT[r['priority']]} {r['priority'].title()}",
        "Problem": (categories.get(r["category_id"]) or {}).get("subcategory"),
        "Area": r["locality"],
        "District": r.get("district"),
        "Status": r["status"],
        "SLA": sla_text(r, categories),
    } for r in visible]

    left, right = st.columns([2, 1.1], gap="medium")
    with left:
        st.caption(f"{len(visible)} complaints — select any row to inspect & update.")
        sig = hashlib.sha1(repr((state, [r["id"] for r in visible])).encode()).hexdigest()[:10]
        picked = st.dataframe(
            table, hide_index=True, width="stretch", on_select="rerun",
            selection_mode="single-row", key=f"table_{sig}",
        )
    chosen = picked.selection.rows
    index = chosen[0] if chosen and chosen[0] < len(visible) else 0
    with right, st.container(border=True):
        complaint_detail(user, department_id, visible[index], categories, twins.get(visible[index]["id"], []))


def tracker_view(user: dict, rows: list, categories: dict):
    totals = summary(rows, categories)
    if totals["Received"]:
        st.progress(totals["Resolved"] / totals["Received"], text=f"{totals['Resolved']} of {totals['Received']} complaints resolved")
    names = names_of([r.get("handled_by") for r in rows] + [user["id"]])
    st.dataframe(by_officer(rows, names, categories), hide_index=True, width="stretch")


def officer_screen():
    session_user = st.session_state.get("user")
    if not session_user:
        st.session_state["nav_target"] = "home"
        st.rerun()
        return

    profile = get_profile(session_user["id"])
    if not profile or profile["role"] != "officer" or profile["approval_status"] != "approved":
        inject_theme()
        st.error("This account is not approved for the officer dashboard.")
        if st.button("← Back to Home"):
            for name in ("user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()
        return

    user = profile
    departments = load_departments()
    saved = user.get("department")
    department_id = departments.get(saved) or (saved if saved in departments.values() else None)

    active_ver = "V1"
    try:
        active_ver = get_active_snapshot()["version"]
    except Exception:
        pass

    inject_theme()
    render_topbar("GOVERNMENT OF MAHARASHTRA · AUTHORIZED OFFICER COMMAND")
    show = side_bar(user, active_ver)
    render_page_banner(
        f"DEPARTMENT COMMAND / POLICY {active_ver}",
        saved or "Unassigned Department",
        "Citizen identities are masked. Review active clusters, SLA deadlines, and case evidence.",
    )

    if not department_id:
        st.error("This department is not in the directory. Contact an administrator.")
        return

    categories = load_categories()
    rows, incidents = officer_complaints(department_id)
    try:
        alert_clusters(incidents, saved)
    except Exception:
        pass
    try:
        alert_sla(rows, saved, categories)
    except Exception:
        pass
    duplicates = find_duplicates(rows, categories=categories)
    if tracking["mode"] == "memory" and incidents:
        st.sidebar.caption("Run backend/sql/05_cluster_alerts.sql in Supabase so alerts persist.")

    districts = sorted({r["district"] for r in rows if r.get("district")})
    district = st.sidebar.selectbox("District", ["All Maharashtra"] + districts)
    if district != "All Maharashtra":
        rows = [r for r in rows if r.get("district") == district]
        incidents = [i for i in incidents if i.get("district") == district]

    totals = summary(rows, categories)
    specs = [("Received", ""), ("Waiting", ""), ("In progress", ""), ("Resolved", ""), ("Overdue", "dark")]
    boxes = "".join(
        f'<div class="bc-kpi {cls}"><div class="bc-kpi-label">{k}</div><div class="bc-kpi-val">{totals[k]}</div></div>'
        for k, cls in specs
    )
    render_html(f'<div class="bc-kpi-grid">{boxes}</div>')

    complaints_tab, tracker_tab = st.tabs(["Complaints Queue", "Performance Tracker"])
    with complaints_tab:
        complaints_view(user, department_id, rows, incidents, duplicates, categories, show)
    with tracker_tab:
        tracker_view(user, rows, categories)
