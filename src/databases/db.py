from supabase import create_client

# This client must use the SERVICE ROLE key (backend only, never in frontend code)
from src.databases.config import supabase

TABLE = "user_profiles"


def _auth_client():
    """Separate client for login, using the same URL and key as config.py,
    so a user's session never replaces the key on the shared client."""
    return create_client(str(supabase.supabase_url), supabase.supabase_key)


# ---------- Register ----------

def _register(full_name: str, email: str, password: str, role: str, department: str | None = None) -> dict:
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
               "role": role, "department": department}

    # 2. Save the profile
    try:
        supabase.table(TABLE).insert(profile).execute()
    except Exception as e:
        # Remove the auth user so the same email can register again
        supabase.auth.admin.delete_user(user_id)
        return {"success": False, "message": f"Could not save profile: {e}"}

    return {"success": True, "message": "Registered successfully", "user": profile}


def register_citizen(full_name: str, email: str, password: str) -> dict:
    return _register(full_name, email, password, "citizen")


def register_officer(full_name: str, email: str, password: str, department: str) -> dict:
    department = department.strip()
    if not department:
        return {"success": False, "message": "Department is required"}
    return _register(full_name, email, password, "officer", department)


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