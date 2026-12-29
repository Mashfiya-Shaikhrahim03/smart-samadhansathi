import hmac
import time

import streamlit as st
from supabase import create_client

# This client must use the SERVICE ROLE key (backend only, never in frontend code)
from backend.databases.config import supabase

TABLE = "user_profiles"


def _auth_client():
    """Separate client for login, using the same URL and key as config.py,
    so a user's session never replaces the key on the shared client."""
    return create_client(str(supabase.supabase_url), supabase.supabase_key)


# ---------- Register ----------

def _register(full_name: str, email: str, password: str, role: str, department: str | None = None,
              officer_id: str | None = None) -> dict:
    full_name = full_name.strip()
    email = email.strip().lower()

    if not full_name or not email or not password:
        return {"success": False, "message": "All fields are required"}
    if len(password) < 8:
        return {"success": False, "message": "Password must be at least 8 characters"}

    # 1. Create the user in Supabase Auth (it stores the hashed password)
    try:
        res = supabase.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True,  # skips email verification
        })
    except Exception as e:
        return {"success": False, "message": f"Registration failed: {e}"}

    user_id = res.user.id
    # created_at is filled in by Supabase
    profile = {"id": user_id, "full_name": full_name, "email": email,
               "role": role, "department": department,
               # officers cannot log in until an admin approves them
               "approval_status": "pending" if role == "officer" else "approved",
               "officer_id": officer_id}

    # 2. Save the profile
    try:
        supabase.table(TABLE).insert(profile).execute()
    except Exception as e:
        # Remove the auth user so the same email can register again
        supabase.auth.admin.delete_user(user_id)
        return {"success": False, "message": f"Could not save profile: {e}"}

    message = ("Request sent. You can log in after an admin approves it."
               if role == "officer" else "Registered successfully")
    return {"success": True, "message": message, "user": profile}


def register_citizen(full_name: str, email: str, password: str) -> dict:
    return _register(full_name, email, password, "citizen")


def register_officer(full_name: str, email: str, password: str, department: str, officer_id: str) -> dict:
    department = department.strip()
    if not department:
        return {"success": False, "message": "Department is required"}
    officer_id = officer_id.strip().upper()
    if not officer_id:
        return {"success": False, "message": "Officer ID is required"}
    return _register(full_name, email, password, "officer", department, officer_id)


# ---------- Login ----------

def _login(email: str, password: str, role: str) -> dict:
    try:
        res = _auth_client().auth.sign_in_with_password({
            "email": email.strip().lower(),
            "password": password,
        })
    except Exception as e:
        # Show Supabase's real reason (wrong password, email logins disabled, etc.)
        return {"success": False, "message": f"Login failed: {e}"}

    rows = supabase.table(TABLE).select("*").eq("id", res.user.id).execute().data

    if not rows:
        return {"success": False, "message": "Profile not found"}
    if rows[0]["role"] != role:
        return {"success": False, "message": f"This account is not registered as {role}"}

    if role in ("officer", "admin"):
        status = rows[0].get("approval_status")
        if status == "rejected":
            return {"success": False, "message": "Your officer request was rejected. Contact the admin."}
        if status != "approved":
            return {"success": False, "message": "Your account is waiting for admin approval."}

    return {
        "success": True,
        "message": "Login successful",
        "user": rows[0],
        "access_token": res.session.access_token,
        "refresh_token": res.session.refresh_token,
    }


def login_citizen(email: str, password: str) -> dict:
    return _login(email, password, "citizen")


def login_officer(email: str, password: str) -> dict:
    return _login(email, password, "officer")


# ---------- Admin ----------

def register_admin(full_name: str, email: str, password: str, setup_key: str) -> dict:
    """Only someone who knows ADMIN_SETUP_KEY (kept in secrets.toml) can create an admin."""
    expected = st.secrets.get("ADMIN_SETUP_KEY", "")
    if len(expected) < 10:
        return {"success": False, "message": "Admin setup is not configured. Set ADMIN_SETUP_KEY (at least 10 characters) in secrets.toml."}
    if not hmac.compare_digest(setup_key.encode(), expected.encode()):
        time.sleep(2)  # slows down guessing
        return {"success": False, "message": "Wrong setup key"}
    result = _register(full_name, email, password, "admin")
    if result["success"]:
        result["message"] = "Admin created. You can log in now."
    return result


def login_admin(email: str, password: str) -> dict:
    result = _login(email, password, "admin")
    if not result["success"]:
        time.sleep(2)
    return result