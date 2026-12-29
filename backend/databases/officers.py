"""Officer accounts and their approval."""
from backend.databases.config import supabase


def get_profile(user_id: str):
    rows = supabase.table("user_profiles").select("*").eq("id", user_id).execute().data
    return rows[0] if rows else None


def list_officers() -> list:
    return (
        supabase.table("user_profiles")
        .select("id, full_name, email, department, officer_id, approval_status, created_at")
        .eq("role", "officer")
        .order("created_at", desc=True)
        .execute()
        .data
    )


def officer_records() -> dict:
    """The official officer list: {officer_id: record}."""
    rows = supabase.table("officer_directory").select("*").execute().data
    return {r["officer_id"].strip().upper(): r for r in rows}


def check_officer(officer: dict, records: dict):
    """Return (matches, explanation) after comparing a request with the official list."""
    record = records.get((officer.get("officer_id") or "").strip().upper())
    if not record:
        return False, "Officer ID is not in the official list"
    if record["department"] != officer["department"]:
        return False, f"Official list says department: {record['department']}"
    if record["full_name"].strip().lower() != officer["full_name"].strip().lower():
        return False, f"Official list says name: {record['full_name']}"
    return True, "ID, name and department match the official list"


def set_approval(officer_id: str, status: str):
    supabase.table("user_profiles").update({"approval_status": status}).eq("id", officer_id).eq(
        "role", "officer"
    ).execute()


def add_directory_record(officer_id: str, full_name: str, department: str) -> dict:
    """Add (or correct) one person in the official officer list."""
    officer_id, full_name = officer_id.strip().upper(), full_name.strip()
    if not officer_id or not full_name:
        return {"success": False, "message": "Officer ID and full name are required"}
    try:
        supabase.table("officer_directory").upsert(
            {"officer_id": officer_id, "full_name": full_name, "department": department}
        ).execute()
    except Exception as e:
        return {"success": False, "message": f"Could not save: {e}"}
    return {"success": True, "message": f"{officer_id} saved in the official list"}


def remove_directory_record(officer_id: str):
    supabase.table("officer_directory").delete().eq("officer_id", officer_id).execute()