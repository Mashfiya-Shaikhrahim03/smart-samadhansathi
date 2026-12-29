"""All Supabase queries for complaints, with pagination and upload cleanup."""
import uuid
from datetime import datetime, timezone

import streamlit as st

from backend.databases.config import supabase
from backend.services.grouping import find_incidents


def fetch_all(query_builder, page_size: int = 1000) -> list:
    """Fetch every row across Supabase PostgREST 1000-row pages."""
    rows, start = [], 0
    while True:
        page = query_builder().range(start, start + page_size - 1).execute().data or []
        rows.extend(page)
        if len(page) < page_size:
            return rows
        start += page_size


@st.cache_data(ttl=600)
def load_categories() -> dict:
    """Grievance Category Master: the source of truth."""
    rows = fetch_all(lambda: supabase.table("grievance_category_master").select("*"))
    return {r["category_id"]: r for r in rows}


@st.cache_data(ttl=600)
def load_localities() -> dict:
    """{locality: taluka}, taken from the history data."""
    rows = fetch_all(
        lambda: supabase.table("mock_grievance_history").select("broad_location_locality, broad_location_taluka")
    )
    return {r["broad_location_locality"]: r["broad_location_taluka"] for r in rows if r["broad_location_locality"]}


def upload_files(citizen_id: str, files: list) -> list:
    """Save attachments to the private bucket and return their paths."""
    paths = []
    try:
        for f in files:
            ext = f["name"].rsplit(".", 1)[-1].lower()
            path = f"{citizen_id}/{uuid.uuid4().hex}.{ext}"
            supabase.storage.from_("complaint-files").upload(path, f["data"], {"content-type": f["mime"]})
            paths.append(path)
    except Exception:
        remove_files(paths)
        raise
    return paths


def remove_files(paths: list):
    """Best-effort cleanup if saving the grievance fails after upload."""
    if not paths:
        return
    try:
        supabase.storage.from_("complaint-files").remove(paths)
    except Exception:
        pass


def save_grievance(citizen_id: str, draft: dict) -> int:
    row = {
        "citizen_id": citizen_id,
        "complaint_text": draft["description"],
        "language": draft["language"],
        "category_id": draft["category_id"],
        "department_id": draft["department_id"],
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
    return supabase.table("grievances").insert(row).execute().data[0]["id"]


def my_grievances(citizen_id: str) -> list:
    return fetch_all(
        lambda: supabase.table("grievances")
        .select(
            "id, complaint_text, category_id, department_id, locality, taluka, district, "
            "priority, status, resolution_text, created_at, resolved_at, decision, decision_reason"
        )
        .eq("citizen_id", citizen_id)
        .order("created_at", desc=True)
    )


# ---------- Officer side ----------

@st.cache_data(ttl=600)
def load_departments() -> dict:
    """{department_name: department_id}"""
    rows = fetch_all(lambda: supabase.table("department_directory").select("department_id, department_name"))
    return {r["department_name"]: r["department_id"] for r in sorted(rows, key=lambda r: r["department_id"])}


def department_grievances(department_id: str) -> list:
    return fetch_all(
        lambda: supabase.table("grievances")
        .select("*")
        .eq("department_id", department_id)
        .order("created_at", desc=True)
    )


OFFICER_COLUMNS = (
    "id, complaint_text, category_id, department_id, locality, taluka, district, priority, status, "
    "attachments, decision, decision_reason, resolution_text, created_at, resolved_at, handled_by"
)


def officer_complaints(department_id: str):
    """Complaints of one department for the officer dashboard, WITHOUT any citizen identity.
    Returns (rows, incidents)."""
    rows = fetch_all(
        lambda: supabase.table("grievances")
        .select(OFFICER_COLUMNS + ", citizen_id")
        .eq("department_id", department_id)
        .order("created_at", desc=True)
    )
    incidents = find_incidents(rows)
    for r in rows:
        r.pop("citizen_id", None)
    return rows, incidents


def citizen_feedback(grievance_id: int, citizen_id: str, solved: bool) -> bool:
    """Citizen confirms or disputes a resolution. Guards current status so stale clicks cannot corrupt state."""
    if solved:
        values = {"status": "Closed", "resolved_at": datetime.now(timezone.utc).isoformat()}
        allowed = ["In Progress", "Resolved"]
    else:
        values = {
            "status": "Submitted",
            "resolved_at": None,
            "decision": "HUMAN_REVIEW",
            "decision_reason": "Citizen disputed: problem is not solved",
        }
        allowed = ["In Progress", "Resolved"]
    done = (
        supabase.table("grievances")
        .update(values)
        .eq("id", grievance_id)
        .eq("citizen_id", citizen_id)
        .in_("status", allowed)
        .execute()
        .data
    )
    return bool(done)


def names_of(user_ids: list) -> dict:
    ids = [i for i in set(user_ids) if i]
    if not ids:
        return {}
    rows = supabase.table("user_profiles").select("id, full_name").in_("id", ids).execute().data
    return {r["id"]: r["full_name"] for r in rows}


def attachment_link(path: str) -> str | None:
    """Temporary private link, valid for 10 minutes. Returns None if file is missing."""
    try:
        return supabase.storage.from_("complaint-files").create_signed_url(path, 600)["signedURL"]
    except Exception:
        return None


def update_grievance(grievance_id: int, department_id: str, officer_id: str, status: str, reply: str) -> bool:
    """An officer can only update an open or resolved complaint of THEIR OWN department."""
    if status not in ("In Progress", "Resolved"):
        return False
    values = {
        "status": status,
        "handled_by": officer_id,
        "resolution_text": reply or None,
        "resolved_at": datetime.now(timezone.utc).isoformat() if status == "Resolved" else None,
    }
    done = (
        supabase.table("grievances")
        .update(values)
        .eq("id", grievance_id)
        .eq("department_id", department_id)
        .in_("status", ["Submitted", "In Progress", "Resolved"])
        .execute()
        .data
    )
    return bool(done)


# ---------- Cluster alert tracking ----------

_MEMORY: list = []
_MAX_MEMORY = 1000
tracking = {"mode": "database"}


def already_alerted(incident: dict) -> bool:
    """True if any complaint of this cluster/SLA key was part of an alert already sent."""
    ids = set(incident["ids"])
    try:
        saved = (
            supabase.table("cluster_alerts")
            .select("id, grievance_ids")
            .eq("cluster_key", incident["key"])
            .execute()
            .data
        )
        tracking["mode"] = "database"
        for row in saved:
            known = set(row["grievance_ids"] or [])
            if known & ids:
                if not ids <= known:
                    supabase.table("cluster_alerts").update(
                        {"grievance_ids": sorted(known | ids), "people": incident["people"]}
                    ).eq("id", row["id"]).execute()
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
    """Remember that this cluster/SLA trigger was announced. Call only after delivery succeeded."""
    if tracking["mode"] == "database":
        try:
            supabase.table("cluster_alerts").insert({
                "cluster_key": incident["key"],
                "category_id": incident["category_id"],
                "district": incident.get("district"),
                "locality": incident["locality"],
                "grievance_ids": incident["ids"],
                "people": incident["people"],
            }).execute()
            return
        except Exception:
            tracking["mode"] = "memory"
    _MEMORY.append({"cluster_key": incident["key"], "grievance_ids": list(incident["ids"])})
    if len(_MEMORY) > _MAX_MEMORY:
        del _MEMORY[: len(_MEMORY) - _MAX_MEMORY]
