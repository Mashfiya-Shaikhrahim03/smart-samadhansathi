import re
from datetime import datetime, timezone

import streamlit as st

from src.databases.grievances import (
    attachment_link,
    tracking,
    load_categories,
    load_departments,
    names_of,
    officer_complaints,
    update_grievance,
)
from src.databases.officers import get_profile
from src.screens.evidence_panel import can_resolve, evidence_box
from src.services.alerts import alert_clusters, alert_predictions, alert_sla
from src.services.briefing import fact_lines, facts, summarise
from src.services.duplicates import find_duplicates
from src.services.memory import find_similar_cached, hide_contact
from src.databases.history import history_rows, model as history_model
from src.services.performance import by_officer, deadline, is_overdue, summary
from src.services.escalation import (
    get_escalation_state,
    get_grievance_timeline,
    now_utc as sim_now_utc,
)
from src.services.policy_engine import (
    get_active_snapshot,
    get_case_answers,
    get_case_history,
    get_case_override,
    list_work_orders,
    redact_identity,
)
from src.services.predict import predict_open, recurrence
from src.services.root_cause import find_cross_department_hypotheses
from src.services.security_guard import guard_retrieved_cases, inspect_and_log
from src.services.sla import nice, state as sla_state
from src.services.tasks import can_close_grievance, complete_task, list_tasks, list_transfers, transfer_task

PRIORITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
DOT = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢"}
OPEN = ("Submitted", "In Progress")
STATUSES = ["Submitted", "In Progress", "Resolved", "Closed"]
def sla_text(row: dict, categories: dict) -> str:
    """Short deadline text with an overdue indicator."""
    end = deadline(row, categories)
    if row["status"] in OPEN:
        found = sla_state(row, categories)
        if found and found[0] == "at_risk":
            return f"⚠️ Due in {nice(found[1])}"
        left = end - sim_now_utc()
        days = int(abs(left.total_seconds()) // 86400)
        return f"⏰ Overdue by {max(days, 1)}d" if left.total_seconds() < 0 else f"{days}d left"
    return "❌ Late" if is_overdue(row, categories) else "✅ On time"

CSS = """
<style>
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1200px; padding-top: 2.8rem; padding-left: 1.5rem; padding-right: 1.5rem; }
.st-key-topbar { background: #142C4B; border-radius: 10px; padding: 10px 18px 24px 18px; }
.st-key-topbar p { color: #FFFFFF; margin: 0; line-height: 1.5; }
.stats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; }
.stat { border: 1px solid #E2E8F0; border-radius: 8px; padding: 6px 12px; font-size: 13px; color: #64748B; }
.stat b { display: block; font-size: 20px; color: #172B45; }
</style>
"""


def side_bar(user: dict) -> str:
    """Officer name, complaint filter and logout. Returns the chosen filter."""
    with st.sidebar:
        st.write(f"**{user['full_name']}**")
        st.caption("Officer")
        show = st.radio("Show complaints", ["Open", "Resolved", "All"], key="officer_filter")
        st.divider()
        if st.button("Logout", width="stretch"):
            for name in ("user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()
    return show


def top_bar(department: str):
    with st.container(key="topbar"):
        st.markdown(f"**{department}**  \nOfficer dashboard")


def similar_cases(row: dict, category: dict, department_id: str):
    """Case Memory (RAG): how similar past cases were handled. Supporting evidence only."""
    with st.expander("Similar past cases (supporting evidence only)"):
        cases = find_similar_cached(category.get("subcategory") or "", row["complaint_text"], department_id)
        cases, rag_flags = guard_retrieved_cases(cases, case_id=row["id"])
        if rag_flags:
            st.warning("⚠️ Retrieved case contained embedded instruction text (treated as data only, ignored).")
        if not cases:
            st.caption("No similar past cases found. If this is the first run, build the memory index first.")
        for c in cases:
            days = c.get("days_to_resolve")
            st.markdown(f"**{c['grievance_id']}** · {c['subcategory']} · {c['locality']} · {c['similarity']:.0%} similar")
            if c.get("complaint_text"):
                st.caption(c["complaint_text"])
            st.caption(f"Handled: {c.get('resolution_text') or 'not resolved yet'}"
                       + (f" · {days} days" if days is not None else "")
                       + f" · Citizen feedback: {c.get('citizen_feedback') or 'none'}")
        if cases:
            st.caption("Past cases help you decide. They never change this complaint's priority or status.")


def complaint_detail(user: dict, department_id: str, row: dict, categories: dict, similar_to: list):
    category = categories.get(row["category_id"]) or {}
    ov = row.get("_policy_override") or (get_case_override(row["id"]) if row["status"] in OPEN else None)
    st.markdown(f"**GRV-{row['id']:06d}** · {DOT[row['priority']]} {row['priority']} · {row['status']}")
    st.caption(f"SLA deadline {deadline(row, categories):%d %b %Y} · {sla_text(row, categories)}")
    if ov:
        st.caption(
            f"Policy **{ov['policy_version']}**"
            + (f" · Rerouted `{ov['original_department_id']}` → `{ov['effective_department_id']}`" if ov.get("original_department_id") != ov.get("effective_department_id") else "")
            + (f" · Evidence: `{ov['evidence_mode']}`" if ov.get("evidence_mode") else "")
            + (f" · Escalation: `{ov['escalation_hours']}h`" if ov.get("escalation_hours") else "")
        )
        if ov.get("missing_fields") or ov.get("invalid_fields"):
            st.warning(
                "Pending follow-up schema details: "
                + ", ".join(ov.get("missing_fields") or [i["field_id"] for i in ov.get("invalid_fields", [])])
            )
    st.markdown(f"**{category.get('subcategory', 'Uncategorised')}** in {row['locality']}")
    sec = inspect_and_log(row["complaint_text"], source="complaint", case_id=row["id"])
    if sec["flagged"]:
        st.warning(sec["banner"] + " (" + "; ".join(sec["reasons"]) + ")")
    st.write(redact_identity(hide_contact(row["complaint_text"])))
    ans = get_case_answers(row["id"])
    if ans:
        with st.container(border=True):
            st.caption("**Citizen follow-up reply (submitted details):**")
            for k, v in ans.items():
                st.caption(f"• **{k}:** {redact_identity(hide_contact(str(v)))}")
    how = "🤖 Handled automatically" if row.get("decision") == "AUTO_RESOLVE" else "👤 Needs human review"
    st.caption(f"{how}: {redact_identity(hide_contact(row.get('decision_reason'))) or 'No policy check recorded'}")
    st.caption(f"Filed {row['created_at'][:10]} (original submission date preserved)")
    if ov:
        wos = list_work_orders(row["id"])
        hist = get_case_history(row["id"])
        if wos or hist:
            with st.expander(f"Policy audit & work orders ({len(wos)} WO, {len(hist)} events)"):
                for w in wos:
                    st.caption(f"WO `{w['work_order_id']}` · {w['policy_version']} · {w['department_name']} · due {w['due_date']}")
                for h in hist[:8]:
                    st.caption(f"[{h['policy_version']}] {h['event_type']}: {redact_identity(h['summary'])}")
    esc = get_escalation_state(row["id"])
    if esc:
        if esc.get("human_intervention"):
            st.error(f"🚨 HUMAN INTERVENTION REQUIRED — Senior officer missed deadline (original age from {str(esc['original_submitted_at'])[:10]})")
        else:
            st.warning(f"Escalation Level {esc['escalation_level']}: **{esc['owner_role']}** · next deadline `{str(esc['current_deadline'])[:16]}` · disputes: {esc['dispute_count']}")
    timeline = get_grievance_timeline(row["id"])
    if timeline:
        with st.expander(f"Unified timeline ({len(timeline)} events)"):
            for ev in timeline:
                st.caption(f"`{str(ev['created_at'])[:19]}` · **{ev['event_type']}** ({ev['actor']}) — {redact_identity(ev['summary'])}")
    if similar_to:
        st.info("🔗 Possibly the same issue as " + ", ".join(f"GRV-{n:06d}" for n in similar_to)
                + " (similar meaning, same area, last 7 days). Each complaint keeps its own ID.")
    if category.get("sensitive") or category.get("identity_hiding"):
        st.warning("Sensitive case. Citizen identity is hidden.")
    for number, path in enumerate(row.get("attachments") or [], 1):
        st.link_button(f"Open attachment {number}", attachment_link(path))

    if row["status"] == "Closed":
        st.info("The citizen confirmed this problem is solved, so it is closed.")
        if row.get("resolution_text"):
            st.caption(f"Reply: {hide_contact(row['resolution_text'])}")
        return

    similar_cases(row, category, department_id)
    evidence_box(user, row, category)

    linked = list_tasks(row["id"])
    if linked:
        with st.expander(f"Linked department tasks ({sum(t['status'] == 'Done' for t in linked)}/{len(linked)} done)"):
            for t in linked:
                tag = "✅ DONE" if t["readiness"] == "done" else ("🟢 CAN START" if t["readiness"] == "ready" else f"⏳ WAITING ON {', '.join(t['waiting_on'])}")
                st.write(f"**{t['task_id']}** · {t['title']} — {tag} (Owner: {t['owner_dept_name']}, due {t['deadline']})")
                if t.get("escalated_to"):
                    st.error(f"Loop stopped — escalated to {t['escalated_to']}")
                elif t["readiness"] == "ready":
                    if st.button("Mark task Done", key=f"tk_done_{t['task_id']}"):
                        res = complete_task(t["task_id"])
                        st.success("Task marked Done") if res["success"] else st.error(res["message"])
                        st.rerun()

    with st.form(f"update_{row['id']}", border=False):
        options = ["In Progress", "Resolved"]
        status = st.radio("Status", options, horizontal=True,
                          index=options.index(row["status"]) if row["status"] in options else 0)
        reply = st.text_area("Reply to citizen", value=row.get("resolution_text") or "", height=90)
        if st.form_submit_button("Save update", type="primary"):
            allowed, why = can_resolve(row, category) if status == "Resolved" else (True, "")
            tasks_ok, pending_tks = can_close_grievance(row["id"]) if status == "Resolved" else (True, [])
            if status == "Resolved" and not reply.strip():
                st.error("Write what was done before marking it resolved.")
            elif not allowed:
                st.error(why)
            elif not tasks_ok:
                st.error(f"Cannot resolve yet — waiting on required linked tasks: {', '.join(pending_tks)}")
            else:
                if update_grievance(row["id"], department_id, user["id"], status, reply.strip()):
                    st.rerun()
                st.error("Could not update. This complaint is not open for your department.")


def search_id(text: str, row: dict) -> bool:
    """Matches 'GRV-000012', '000012' or '12'."""
    digits = re.sub(r"\D", "", text)
    return bool(digits) and int(digits) == row["id"] or text.strip().upper() in f"GRV-{row['id']:06d}"


def filters(rows: list, show: str):
    """Search and filters above the table. Returns the rows that match."""
    c1, c2, c3, c4 = st.columns([1.2, 1.5, 1.3, 1.3])
    text = c1.text_input("Search Grievance ID", placeholder="GRV-000012 or 12", key="officer_search").strip()
    status = c2.multiselect("Status", STATUSES, key="officer_status", placeholder="All statuses")
    priority = c3.multiselect("Priority", list(PRIORITY), key="officer_priority", placeholder="All priorities",
                              format_func=lambda p: f"{DOT[p]} {p.title()}")
    dates = c4.date_input("Filed between", value=(), key="officer_dates", format="DD/MM/YYYY")

    def keep(r):
        filed = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).date()
        return ((show == "All" or (show == "Open") == (r["status"] in OPEN))
                and (not text or search_id(text, r))
                and (not status or r["status"] in status)
                and (not priority or r["priority"] in priority)
                and (len(dates) == 0 or filed >= dates[0])
                and (len(dates) < 2 or filed <= dates[1]))

    return [r for r in rows if keep(r)], (show, text, tuple(status), tuple(priority), tuple(map(str, dates)))


def summary_box(rows: list, categories: dict):
    """Short briefing of the open complaints. The counts are exact; the AI overview is written on request."""
    lines = fact_lines(facts(rows, categories))
    if not lines:
        return
    key = tuple(sorted((r["id"], r["status"]) for r in rows))  # a changed list needs a fresh overview
    with st.expander("📝 Summary of open complaints", expanded=True):
        for line in lines:
            st.write(f"• {line}")
        if st.button("Write AI overview", key="summary_button"):
            with st.spinner("Writing the overview..."):
                st.session_state["summary"] = {"key": key, **summarise(rows, categories)}
        saved = st.session_state.get("summary")
        if saved and saved["key"] == key:
            if saved["text"]:
                st.info(saved["text"])
                st.caption("Written by AI from the complaint text (phone numbers and emails hidden, sensitive cases left out). "
                           "Guidance only: open each complaint before acting.")
            elif saved["error"]:
                st.warning("The AI overview is not available right now. The counts above are still correct.")


def prediction_box(rows: list, categories: dict):
    """Predictive intelligence: complaints likely to miss the deadline (not late yet) and problems that keep coming back."""
    try:
        model = history_model()
        risky = predict_open(rows, categories, model, datetime.now(timezone.utc))
    except Exception:
        return
    likely = [x for x in risky if x["level"] == "likely"]
    watch = [x for x in risky if x["level"] == "watch"]
    if likely or watch:
        with st.expander(f"🔮 Predicted to miss the deadline: {len(likely)} likely, {len(watch)} to watch", expanded=bool(likely)):
            for x in likely + watch:
                r = x["row"]
                name = (categories.get(r["category_id"]) or {}).get("subcategory") or "Complaint"
                st.write(f"{'🔴' if x['level'] == 'likely' else '🟡'} **GRV-{r['id']:06d}** {name}, {r['locality']}: "
                         f"**{x['p']:.0%}** chance of missing the deadline, {max(x['left_days'], 0):.1f} day(s) left")
                st.caption("Why: " + "; ".join(x["reasons"]))
            st.caption("A prediction from past cases, not a missed deadline. It does not change any priority or status.")
    mine = {r["category_id"] for r in rows}
    past = [{"id": h["grievance_id"], "category_id": h["category_id"], "locality": h["locality"],
             "date": datetime.fromisoformat(h["submission_date"]).date()}
            for h in history_rows() if h["category_id"] in mine]
    live = [{"id": r["id"], "category_id": r["category_id"], "locality": r["locality"],
             "date": datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).date()} for r in rows]
    again = recurrence(past + live, datetime.now(timezone.utc).date(), categories)
    if again:
        with st.expander(f"🔁 Problems that keep coming back: {len(again)}", expanded=False):
            for x in again[:8]:
                st.write(("🔴 " if x["level"] == "recurring" else "🟡 ") + x["text"])
    all_rows_rc = [
        {"id": h["grievance_id"], "category_id": h["category_id"], "locality": h["locality"], "date": h["submission_date"]}
        for h in history_rows()
    ] + [
        {"id": f"GRV-{r['id']:06d}", "category_id": r["category_id"], "locality": r["locality"], "date": r["created_at"]}
        for r in rows
    ]
    hyps = find_cross_department_hypotheses(all_rows_rc, categories)
    if hyps:
        with st.expander(f"🧩 Cross-department root-cause hypotheses: {len(hyps)}", expanded=False):
            for h in hyps[:6]:
                st.markdown(f"**{h['locality']}** — {', '.join(h['sectors'])} ({h['case_count']} cases over {h['span_days']} days: {h['first_date']} to {h['last_date']})")
                st.write(h["hypothesis"])
                st.caption("Cited cases: " + ", ".join(f"{c['id']} ({c['date']}, {c['sector']})" for c in h["cited_cases"][:6]))
                st.caption(h["uncertainty"])
                st.info(f"Proposed for officer review: {h['recommended_action']}")


def complaints_view(user: dict, department_id: str, rows: list, incidents: list, duplicates: list,
                    categories: dict, show: str):
    # Cluster alerts: shown on their own, separate from a complaint's own priority
    for incident in incidents:
        name = (categories.get(incident["category_id"]) or {}).get("subcategory")
        ids = ", ".join(f"GRV-{n:06d}" for n in incident["ids"])
        st.error(f"🚨 CLUSTER ALERT: {incident['people']} different citizens reported **{name}** in "
                 f"**{incident['locality']}, {incident.get('district') or ''}** (last 7 days)  \n"
                 f"Related complaints: {ids}  \nEach complaint keeps its own priority.")
    repeated = {n for incident in incidents for n in incident["ids"]}
    twins = {n: [m for m in group["ids"] if m != n] for group in duplicates for n in group["ids"]}

    # Individual urgent complaints (HIGH / CRITICAL), still open
    for level in ("CRITICAL", "HIGH"):
        urgent = [r for r in rows if r["priority"] == level and r["status"] in OPEN]
        if urgent:
            st.warning(f"{DOT[level]} {len(urgent)} {level.title()} priority complaint"
                       f"{'s' if len(urgent) > 1 else ''} open: " + ", ".join(f"GRV-{r['id']:06d}" for r in urgent))

    # Proactive SLA escalation: warn before the deadline, flag after it
    risky = {"at_risk": [], "breached": []}
    for r in rows:
        found = sla_state(r, categories)
        if found:
            risky[found[0]].append((r, found[1]))
    if risky["breached"]:
        st.error(f"🔴 {len(risky['breached'])} complaint{'s' if len(risky['breached']) > 1 else ''} missed the SLA deadline: "
                 + ", ".join(f"GRV-{r['id']:06d} (late {nice(t)})" for r, t in risky["breached"]))
    if risky["at_risk"]:
        st.warning(f"⏰ {len(risky['at_risk'])} complaint{'s' if len(risky['at_risk']) > 1 else ''} close to the SLA deadline: "
                   + ", ".join(f"GRV-{r['id']:06d} (due in {nice(t)})" for r, t in risky["at_risk"]))

    if not rows:
        st.info("No complaints have been received for this department yet.")
        return
    prediction_box(rows, categories)
    summary_box(rows, categories)
    visible, state = filters(rows, show)
    if not visible:
        st.info("No complaints match these filters.")
        return
    # Dangerous cases always first, then repeated ones, then by priority
    visible.sort(key=lambda r: (r["priority"] != "CRITICAL", r["id"] not in repeated, PRIORITY[r["priority"]]))

    table = [{
        "ID": f"GRV-{r['id']:06d} " + ("🚨" if r["id"] in repeated else "")
                + ("🔗" if r["id"] in twins else "")
                + ("⏰" if r["status"] in OPEN and is_overdue(r, categories) else "")
                + ("🤖" if r.get("decision") == "AUTO_RESOLVE" else ""),
        "Priority": f"{DOT[r['priority']]} {r['priority'].title()}",
        "Problem": (categories.get(r["category_id"]) or {}).get("subcategory"),
        "Area": r["locality"],
        "District": r.get("district"),
        "Status": r["status"],
        "SLA deadline": f"{deadline(r, categories):%d %b %Y}",
        "SLA": sla_text(r, categories),
    } for r in visible]

    left, right = st.columns([2, 1], gap="medium")
    with left:
        st.caption(f"{len(visible)} complaints. Tick a row to open it.  "
                   "🔴 Critical  🟠 High  🟡 Medium  🟢 Low  ·  🚨 in a cluster  🔗 similar meaning  ⏰ late  🤖 automatic")
        # A new key whenever a filter changes, so an old row selection cannot point at a different complaint
        picked = st.dataframe(table, hide_index=True, width="stretch", on_select="rerun",
                              selection_mode="single-row", key=f"table_{hash(state)}")
    chosen = picked.selection.rows
    index = chosen[0] if chosen and chosen[0] < len(visible) else 0
    with right, st.container(border=True):
        complaint_detail(user, department_id, visible[index], categories, twins.get(visible[index]["id"], []))


def tracker_view(user: dict, rows: list, categories: dict):
    totals = summary(rows, categories)
    if totals["Received"]:
        st.progress(totals["Resolved"] / totals["Received"],
                    text=f"{totals['Resolved']} of {totals['Received']} complaints resolved")
    names = names_of([r.get("handled_by") for r in rows] + [user["id"]])
    st.dataframe(by_officer(rows, names, categories), hide_index=True, width="stretch")


def officer_screen():
    # Read the profile again on every run, so removing approval takes effect at once
    profile = get_profile(st.session_state["user"]["id"])
    if not profile or profile["role"] != "officer" or profile["approval_status"] != "approved":
        st.error("This account is not approved for the officer dashboard.")
        if st.button("Back to home"):
            for name in ("user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()
        return
    user = profile
    departments = load_departments()
    saved = user.get("department")
    department_id = departments.get(saved) or (saved if saved in departments.values() else None)

    st.set_page_config(layout="wide", initial_sidebar_state="expanded")
    st.html(CSS)
    show = side_bar(user)
    top_bar(saved or "No department")

    if not department_id:
        st.error("This department is not in the directory. Log out and log in again. "
                 "If it still shows, register with a department from the list.")
        return

    categories = load_categories()
    snap = get_active_snapshot()
    rows, incidents = officer_complaints(department_id)
    st.sidebar.caption(f"Active Policy: **{snap['version']}** (`{snap['checksum']}`)")
    try:  # announce new clusters on WhatsApp once; clusters already announced are skipped
        alert_clusters(incidents, saved)
    except Exception:
        pass
    try:  # warn about complaints close to (or past) their SLA deadline, once per stage
        alert_sla(rows, saved, categories)
    except Exception:
        pass
    try:  # predictive: warn about complaints that will probably miss the deadline, before it happens
        alert_predictions(rows, saved, history_model(), categories)
    except Exception:
        pass
    duplicates = find_duplicates(rows)  # possible duplicates by meaning, place and time
    if tracking["mode"] == "memory" and incidents:
        st.sidebar.caption("Run cluster_alerts.sql in Supabase so alerts are not repeated after a restart.")
    districts = sorted({r["district"] for r in rows if r.get("district")})
    district = st.sidebar.selectbox("District", ["All Maharashtra"] + districts)
    if district != "All Maharashtra":
        rows = [r for r in rows if r.get("district") == district]
        incidents = [i for i in incidents if i.get("district") == district]

    totals = summary(rows, categories)
    boxes = "".join(f'<div class="stat">{key}<b>{totals[key]}</b></div>'
                    for key in ["Received", "Waiting", "In progress", "Resolved", "Overdue"])
    st.markdown(f'<div class="stats">{boxes}</div>', unsafe_allow_html=True)

    complaints_tab, tracker_tab = st.tabs(["Complaints", "Performance tracker"])
    with complaints_tab:
        complaints_view(user, department_id, rows, incidents, duplicates, categories, show)
    with tracker_tab:
        tracker_view(user, rows, categories)