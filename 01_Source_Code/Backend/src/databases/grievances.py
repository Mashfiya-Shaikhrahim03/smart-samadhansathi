"""All Supabase queries for complaints."""
import uuid
from datetime import datetime, timezone

import streamlit as st

from src.databases.config import supabase
from src.services.grouping import find_incidents
from src.services.policy_engine import (
    get_active_snapshot,
    get_case_override,
    load_snapshot,
    reevaluate_open_cases,
    save_case_answers,
)


def load_categories() -> dict:
    """Grievance Category Master from the active live policy snapshot (V1/V2/V3/V4)."""
    snap = get_active_snapshot()
    return snap["categories"]


@st.cache_data(ttl=600)
def load_localities() -> dict:
    """{locality: taluka}, taken from the history data."""
    rows = (
        supabase.table("mock_grievance_history")
        .select("broad_location_locality, broad_location_taluka")
        .execute()
        .data
    )
    return {r["broad_location_locality"]: r["broad_location_taluka"] for r in rows if r["broad_location_locality"]}


def upload_files(citizen_id: str, files: list) -> list:
    """Save attachments to the private bucket and return their paths."""
    paths = []
    for f in files:
        ext = f["name"].rsplit(".", 1)[-1].lower()
        path = f"{citizen_id}/{uuid.uuid4().hex}.{ext}"
        supabase.storage.from_("complaint-files").upload(path, f["data"], {"content-type": f["mime"]})
        paths.append(path)
    return paths


def save_grievance(citizen_id: str, draft: dict) -> int:
    # Keep Supabase FK-safe against baseline V1 tables (no SQL migrations allowed);
    # store effective V2/V3/V4 routing, schema answers, and work orders in policy_runtime.db.
    v1_snap, _ = load_snapshot("V1")
    v1_cats = (v1_snap or {}).get("categories", {})
    v1_depts = (v1_snap or {}).get("departments", {})

    raw_cid = draft.get("category_id")
    raw_did = draft.get("effective_department_id") or draft.get("department_id")
    fk_cid = raw_cid if raw_cid in v1_cats else None
    if raw_did in v1_depts:
        fk_did = raw_did
    elif fk_cid and v1_cats[fk_cid].get("responsible_department_id") in v1_depts:
        fk_did = v1_cats[fk_cid]["responsible_department_id"]
    else:
        fk_did = None

    row = {
        "citizen_id": citizen_id,
        "complaint_text": draft["description"],
        "language": draft["language"],
        "category_id": fk_cid,
        "department_id": fk_did,
        "locality": draft["locality"],
        "taluka": draft["taluka"],
        "district": draft.get("district"),
        "priority": draft["urgency"],
        "attachments": draft.get("attachments", []),
        "decision": draft.get("decision"),
        "decision_reason": draft.get("decision_reason"),
        "confidence": draft.get("confidence"),
        "status": draft.get("status", "Submitted"),
        "resolution_text": draft.get("resolution_text"),
    }
    new_id = supabase.table("grievances").insert(row).execute().data[0]["id"]

    # Record effective live policy evaluation + any citizen answers + idempotent work order in sidecar
    try:
        snap = get_active_snapshot()
        answers = draft.get("answers_json") or {}
        if answers:
            save_case_answers(new_id, answers, actor="citizen")
        eval_row = {
            **row,
            "id": new_id,
            "category_id": raw_cid,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "answers_json": answers,
        }
        reevaluate_open_cases([eval_row], snapshot=snap)
    except Exception:
        pass
    return new_id


def my_grievances(citizen_id: str) -> list:
    return (
        supabase.table("grievances")
        .select("id, complaint_text, category_id, department_id, locality, priority, status, resolution_text, created_at, resolved_at, decision, decision_reason")
        .eq("citizen_id", citizen_id)  # the service key skips RLS, so filter here
        .order("created_at", desc=True)
        .execute()
        .data
    )


# ---------- Officer side ----------

def load_departments() -> dict:
    """{department_name: department_id} from the active live policy snapshot."""
    snap = get_active_snapshot()
    rows = snap["departments"].values()
    return {r["department_name"]: r["department_id"] for r in sorted(rows, key=lambda r: r["department_id"])}


def all_open_grievances_for_policy() -> list:
    """Read-only non-PII open grievances for live policy re-evaluation (no citizen identity)."""
    try:
        return (
            supabase.table("grievances")
            .select("id, category_id, department_id, taluka, locality, district, priority, status, created_at, decision")
            .in_("status", ["Submitted", "In Progress"])
            .order("created_at", desc=True)
            .execute()
            .data
        )
    except Exception:
        return []


def department_grievances(department_id: str) -> list:
    rows = (
        supabase.table("grievances")
        .select("*")
        .eq("department_id", department_id)  # the service key skips RLS, so filter here
        .order("created_at", desc=True)
        .execute()
        .data
    )
    return rows


OFFICER_COLUMNS = ("id, complaint_text, category_id, department_id, locality, taluka, district, priority, status, "
                   "attachments, decision, decision_reason, resolution_text, created_at, resolved_at, handled_by")


def officer_complaints(department_id: str):
    """Complaints effectively routed to one department, WITHOUT any citizen identity.

    Preserves original Supabase department_id values untouched; uses the local SQLite
    policy_runtime.db override when a live policy update reroutes an open case.
    """
    rows = (
        supabase.table("grievances")
        .select(OFFICER_COLUMNS + ", citizen_id")
        .order("created_at", desc=True)
        .execute()
        .data
    )
    snap = get_active_snapshot()
    selected = []
    for r in rows:
        ov = get_case_override(r["id"])
        if r.get("status") in ("Submitted", "In Progress"):
            # Ensure open cases always reflect the active policy routing without mutating Supabase
            if not ov or ov.get("policy_version") != snap["version"]:
                reevaluate_open_cases([r], snapshot=snap)
                ov = get_case_override(r["id"])
            eff_dept = (ov or {}).get("effective_department_id") or r.get("department_id")
        else:
            # Completed/closed history stays with its original department
            eff_dept = r.get("department_id")
        if eff_dept == department_id:
            r["_effective_department_id"] = eff_dept
            r["_policy_override"] = ov if r.get("status") in ("Submitted", "In Progress") else None
            selected.append(r)

    incidents = find_incidents(selected)  # a cluster never changes a complaint's own priority
    for r in selected:
        r.pop("citizen_id", None)
    return selected, incidents


def citizen_feedback(grievance_id: int, citizen_id: str, solved: bool):
    """Only the citizen (or an officer) can finish a case.
    A 'Not solved' dispute reopens the SAME grievance ID and escalates one level."""
    from src.services.escalation import handle_dispute, log_timeline_event, now_utc
    if solved:
        values = {"status": "Closed", "resolved_at": now_utc().isoformat()}
        supabase.table("grievances").update(values).eq("id", grievance_id).eq("citizen_id", citizen_id).execute()
        log_timeline_event(grievance_id, "closed_by_citizen", "Citizen confirmed problem is solved", actor="citizen")
    else:
        existing = (
            supabase.table("grievances")
            .select("id, category_id, department_id, taluka, locality, created_at, status")
            .eq("id", grievance_id)
            .eq("citizen_id", citizen_id)
            .execute()
            .data
        )
        values = {"status": "Submitted", "resolved_at": None, "decision": "HUMAN_REVIEW",
                  "decision_reason": "Citizen says the problem is not solved"}
        supabase.table("grievances").update(values).eq("id", grievance_id).eq("citizen_id", citizen_id).execute()
        if existing:
            handle_dispute(existing[0], reason="Citizen clicked 'Not solved' (reopened same ID)")


def names_of(user_ids: list) -> dict:
    ids = [i for i in set(user_ids) if i]
    if not ids:
        return {}
    rows = supabase.table("user_profiles").select("id, full_name").in_("id", ids).execute().data
    return {r["id"]: r["full_name"] for r in rows}


def attachment_link(path: str) -> str:
    """Temporary private link, valid for 10 minutes."""
    return supabase.storage.from_("complaint-files").create_signed_url(path, 600)["signedURL"]


def update_grievance(grievance_id: int, department_id: str, officer_id: str, status: str, reply: str) -> bool:
    """An officer can only update an open or resolved complaint effectively routed to THEIR department.
    Preserves original Supabase department_id untouched when a live policy override rerouted the case."""
    if status not in ("In Progress", "Resolved"):
        return False
    ov = get_case_override(grievance_id)
    eff_dept = (ov or {}).get("effective_department_id")
    q = (
        supabase.table("grievances").update({
            "status": status,
            "handled_by": officer_id,
            "resolution_text": reply or None,
            "resolved_at": datetime.now(timezone.utc).isoformat() if status == "Resolved" else None,
        })
        .eq("id", grievance_id)
        .in_("status", ["Submitted", "In Progress", "Resolved"])  # a case the citizen closed stays closed
    )
    if eff_dept == department_id:
        done = q.execute().data
    else:
        done = q.eq("department_id", department_id).execute().data
    return bool(done)


# ---------- Cluster alert tracking (so one cluster is announced only once) ----------
# Uses the table cluster_alerts (see cluster_alerts.sql). If the table does not exist yet, alerts are
# remembered in memory instead: no repeats while the app keeps running, but forgotten after a restart.

_MEMORY: list = []  # [{"cluster_key": ..., "grievance_ids": [...]}] used only when the table is missing
tracking = {"mode": "database"}


def already_alerted(incident: dict) -> bool:
    """True if any complaint of this cluster was part of an alert that was already sent.
    A new citizen joining the cluster is added silently, so no second alert is sent."""
    ids = set(incident["ids"])
    try:
        saved = (supabase.table("cluster_alerts").select("id, grievance_ids")
                 .eq("cluster_key", incident["key"]).execute().data)
        tracking["mode"] = "database"
        for row in saved:
            known = set(row["grievance_ids"] or [])
            if known & ids:
                if not ids <= known:
                    supabase.table("cluster_alerts").update({"grievance_ids": sorted(known | ids),
                                                             "people": incident["people"]}).eq("id", row["id"]).execute()
                return True
        return False
    except Exception:
        tracking["mode"] = "memory"
    for row in _MEMORY:
        if row["cluster_key"] == incident["key"] and set(row["grievance_ids"]) & ids:
            row["grievance_ids"] = sorted(set(row["grievance_ids"]) | ids)
            return True
    return False


def record_alert(incident: dict):
    """Remember that this cluster has been announced. Call it only after the message was accepted."""
    if tracking["mode"] == "database":
        try:
            supabase.table("cluster_alerts").insert({
                "cluster_key": incident["key"], "category_id": incident["category_id"],
                "district": incident.get("district"), "locality": incident["locality"],
                "grievance_ids": incident["ids"], "people": incident["people"],
            }).execute()
            return
        except Exception:
            tracking["mode"] = "memory"
    _MEMORY.append({"cluster_key": incident["key"], "grievance_ids": list(incident["ids"])})