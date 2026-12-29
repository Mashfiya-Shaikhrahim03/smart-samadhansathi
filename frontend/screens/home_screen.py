"""Home Portal — Rich Cream & Royal Navy Govt UI with Animated Shutter-Style Role Selector.

Clicking 'Citizen Portal' opens the Citizen Login / Register shutter.
Clicking 'Staff Portal' opens the Staff shutter revealing nested Officer & Admin shutters!
"""
import base64
from pathlib import Path

import streamlit as st

from backend.databases.db import (
    login_admin,
    login_citizen,
    login_officer,
    register_admin,
    register_citizen,
    register_officer,
)
from backend.databases.grievances import load_departments
from frontend.theme import inject_theme, render_footer, render_gov_ribbon, render_html
from frontend.utils.translations import get_translation

LANGUAGES = ["English", "मराठी", "हिंदी", "తెలుగు"]
HERO_IMAGE = Path("assets/citizens.jpg")

FORM_TEXT = {
    "English": {
        "heading": "Select Your Access Portal",
        "sub": "Click Citizen or Staff below to open the secure login shutter",
        "login": "Login",
        "register": "Register",
        "name": "Full name",
        "email": "Official / Personal Email",
        "password": "Password",
        "logout": "Logout",
        "department": "Department",
        "officer_id": "Officer ID",
        "logged_in": "Logged in as",
        "staff_title": "Authorized Staff Portal",
        "staff_sub": "Government Officers and System Administrators — select your role inside this shutter.",
        "open_shutter": "Open Shutter ▾",
        "close_shutter": "Close Shutter ▴",
        "ext_btn": "Extensions Lab",
    },
    "मराठी": {
        "heading": "आपले प्रवेश पोर्टल निवडा",
        "sub": "सुरक्षित लॉगिन शटर उघडण्यासाठी नागरिक किंवा कर्मचारी निवडा",
        "login": "लॉगिन",
        "register": "नोंदणी",
        "name": "पूर्ण नाव",
        "email": "ईमेल",
        "password": "पासवर्ड",
        "logout": "लॉगआउट",
        "department": "विभाग",
        "officer_id": "अधिकारी आयडी",
        "logged_in": "लॉगिन केलेले",
        "staff_title": "अधिकृत कर्मचारी पोर्टल",
        "staff_sub": "सरकारी अधिकारी आणि सिस्टीम अ‍ॅडमिन — या शटरमधून आपली भूमिका निवडा.",
        "open_shutter": "शटर उघडा ▾",
        "close_shutter": "शटर बंद करा ▴",
        "ext_btn": "एक्सटेंशन लॅब",
    },
    "हिंदी": {
        "heading": "अपना प्रवेश पोर्टल चुनें",
        "sub": "सुरक्षित लॉगिन शटर खोलने के लिए नागरिक या कर्मचारी चुनें",
        "login": "लॉगिन",
        "register": "पंजीकरण",
        "name": "पूरा नाम",
        "email": "ईमेल",
        "password": "पासवर्ड",
        "logout": "लॉगआउट",
        "department": "विभाग",
        "officer_id": "अधिकारी आईडी",
        "logged_in": "लॉगिन किया है",
        "staff_title": "अधिकृत कर्मचारी पोर्टल",
        "staff_sub": "सरकारी अधिकारी और सिस्टम एडमिन — इस शटर के अंदर अपनी भूमिका चुनें।",
        "open_shutter": "शटर खोलें ▾",
        "close_shutter": "शटर बंद करें ▴",
        "ext_btn": "एक्सटेंशन लैब",
    },
    "తెలుగు": {
        "heading": "మీ ప్రవేశ పోర్టల్‌ను ఎంచుకోండి",
        "sub": "సురక్షిత లాగిన్ షట్టర్ తెరవడానికి పౌరుడు లేదా సిబ్బందిని ఎంచుకోండి",
        "login": "లాగిన్",
        "register": "నమోదు",
        "name": "పూర్తి పేరు",
        "email": "ఇమెయిల్",
        "password": "పాస్‌వర్డ్",
        "logout": "లాగౌట్",
        "department": "విభాగం",
        "officer_id": "అధికారి ఐడి",
        "logged_in": "లాగిన్ అయినవారు",
        "staff_title": "అధికారిక సిబ్బంది పోర్టల్",
        "staff_sub": "ప్రభుత్వ అధికారులు మరియు అడ్మిన్లు — ఈ షట్టర్ లోపల మీ పాత్రను ఎంచుకోండి.",
        "open_shutter": "షట్టర్ తెరవండి ▾",
        "close_shutter": "షట్టర్ మూసివేయండి ▴",
        "ext_btn": "ఎక్స్‌టెన్షన్స్ ల్యాబ్",
    },
}


@st.cache_data(ttl=3600)
def hero_style():
    if not HERO_IMAGE.is_file():
        return ""
    data = base64.b64encode(HERO_IMAGE.read_bytes()).decode()
    return (
        'style="background: linear-gradient(125deg, rgba(14,29,58,.86), rgba(20,39,78,.82)), '
        f"url('data:image/jpeg;base64,{data}') center / cover no-repeat;\""
    )


def _citizen_shutter(f: dict):
    render_html(
        """
        <div class="shutter-panel shutter-citizen">
            <div class="shutter-header">
                <span class="shutter-pill pill-navy">👤 CITIZEN ACCESS SHUTTER</span>
                <span style="font-size:11px;color:#5A5346;font-weight:600;">Public Grievance Filing & Live Tracker</span>
            </div>
        </div>
        """
    )
    user = st.session_state.get("user")
    if user and user["role"] == "citizen":
        st.success(f"{f['logged_in']} **{user['full_name']}**")
        c1, c2 = st.columns(2)
        if c1.button("Open Citizen Dashboard", type="primary", width="stretch"):
            st.session_state["page"] = "citizen_dashboard"
            st.rerun()
        if c2.button(f["logout"], key="cit_shutter_logout", width="stretch"):
            for name in ("user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()
        return

    with st.container(border=True):
        login_tab, register_tab = st.tabs([f["login"], f["register"]])
        with login_tab:
            with st.form("citizen_login_form", border=False):
                email = st.text_input(f["email"], key="citizen_login_email")
                password = st.text_input(f["password"], type="password", key="citizen_login_password")
                if st.form_submit_button(f"🔐 {f['login']} as Citizen", width="stretch"):
                    result = login_citizen(email, password)
                    if result["success"]:
                        st.session_state["user"] = result["user"]
                        st.session_state["access_token"] = result["access_token"]
                        st.session_state["refresh_token"] = result["refresh_token"]
                        st.session_state["page"] = "citizen_dashboard"
                        st.rerun()
                    else:
                        st.error(result["message"])
        with register_tab:
            with st.form("citizen_register_form", border=False):
                full_name = st.text_input(f["name"], key="citizen_reg_name")
                email = st.text_input(f["email"], key="citizen_reg_email")
                password = st.text_input(f["password"], type="password", key="citizen_reg_password")
                if st.form_submit_button(f"✍️ {f['register']} Citizen Account", width="stretch"):
                    result = register_citizen(full_name, email, password)
                    (st.success if result["success"] else st.error)(result["message"])


def _officer_form(f: dict):
    render_html(
        """
        <div class="shutter-panel shutter-officer">
            <div class="shutter-header">
                <span class="shutter-pill pill-emerald">🛡️ DEPARTMENT OFFICER</span>
                <span style="font-size:11px;color:#5A5346;font-weight:600;">Requires Admin Directory Verification</span>
            </div>
        </div>
        """
    )
    user = st.session_state.get("user")
    if user and user["role"] == "officer":
        st.success(f"{f['logged_in']} **{user['full_name']}**")
        c1, c2 = st.columns(2)
        if c1.button("Open Officer Dashboard", type="primary", width="stretch"):
            st.session_state["page"] = "officer_dashboard"
            st.rerun()
        if c2.button(f["logout"], key="off_shutter_logout", width="stretch"):
            for name in ("user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()
        return

    with st.container(border=True):
        login_tab, register_tab = st.tabs([f["login"], f["register"]])
        with login_tab:
            with st.form("officer_login_form", border=False):
                email = st.text_input(f["email"], key="officer_login_email")
                password = st.text_input(f["password"], type="password", key="officer_login_password")
                if st.form_submit_button(f"🏛️ {f['login']} as Officer", width="stretch"):
                    result = login_officer(email, password)
                    if result["success"]:
                        st.session_state["user"] = result["user"]
                        st.session_state["access_token"] = result["access_token"]
                        st.session_state["refresh_token"] = result["refresh_token"]
                        st.session_state["page"] = "officer_dashboard"
                        st.rerun()
                    else:
                        st.error(result["message"])
        with register_tab:
            with st.form("officer_register_form", border=False):
                full_name = st.text_input(f["name"], key="officer_reg_name")
                email = st.text_input(f["email"], key="officer_reg_email")
                password = st.text_input(f["password"], type="password", key="officer_reg_password")
                department = st.selectbox(f["department"], list(load_departments()), key="officer_reg_department")
                officer_id = st.text_input(f["officer_id"], key="officer_reg_id")
                if st.form_submit_button(f"📋 Request Officer Access", width="stretch"):
                    result = register_officer(full_name, email, password, department, officer_id)
                    (st.success if result["success"] else st.error)(result["message"])


def _admin_form():
    render_html(
        """
        <div class="shutter-panel shutter-admin">
            <div class="shutter-header">
                <span class="shutter-pill pill-burgundy">⚙️ SYSTEM ADMINISTRATOR</span>
                <span style="font-size:11px;color:#7F1D1D;font-weight:700;">Restricted Governance & Officer Approvals</span>
            </div>
        </div>
        """
    )
    if st.session_state.get("admin_user"):
        st.success(f"Admin signed in as **{st.session_state['admin_user']['full_name']}**")
        c1, c2 = st.columns(2)
        if c1.button("Open Admin Console", type="primary", width="stretch"):
            st.session_state["nav_target"] = "admin"
            st.rerun()
        if c2.button("Logout Admin", key="adm_shutter_logout", width="stretch"):
            st.session_state.pop("admin_user", None)
            st.rerun()
        return

    with st.container(border=True):
        login_tab, create_tab = st.tabs(["Admin Login", "Create Admin"])
        with login_tab:
            with st.form("home_admin_login", border=False):
                email = st.text_input("Admin Email", key="home_admin_email")
                password = st.text_input("Password", type="password", key="home_admin_password")
                if st.form_submit_button("🔒 Enter Admin Console", width="stretch"):
                    result = login_admin(email, password)
                    if result["success"]:
                        st.session_state["admin_user"] = result["user"]
                        st.session_state["nav_target"] = "admin"
                        st.rerun()
                    else:
                        st.error(result["message"])
        with create_tab:
            st.caption("Requires `ADMIN_SETUP_KEY` configured in `.streamlit/secrets.toml`.")
            with st.form("home_admin_create", border=False):
                name = st.text_input("Full name", key="home_adm_name")
                email = st.text_input("Email", key="home_adm_email")
                password = st.text_input("Password (8+ characters)", type="password", key="home_adm_pw")
                key = st.text_input("Admin Setup Key", type="password", key="home_adm_key")
                if st.form_submit_button("Create Admin Account", width="stretch"):
                    result = register_admin(name, email, password, key)
                    (st.success if result["success"] else st.error)(result["message"])


def _staff_shutter(f: dict):
    st.session_state.setdefault("staff_role_shutter", "officer")
    render_html(
        """
        <div class="shutter-panel shutter-officer" style="border-top-color:#C87D20;background:#FFF9EE;">
            <div class="shutter-header">
                <span class="shutter-pill pill-gold">🏛️ STAFF ACCESS SHUTTER · CHOOSE ROLE</span>
                <span style="font-size:11px;color:#5A5346;font-weight:600;">Department Officer or System Administrator</span>
            </div>
        </div>
        """
    )
    sr1, sr2 = st.columns(2)
    is_off = st.session_state["staff_role_shutter"] == "officer"
    is_adm = st.session_state["staff_role_shutter"] == "admin"
    if sr1.button(
        "🛡️ Officer Login / Register" + ("  ✓" if is_off else ""),
        key="shutter_pick_officer",
        type="primary" if is_off else "secondary",
        width="stretch",
    ):
        st.session_state["staff_role_shutter"] = "officer"
        st.rerun()
    if sr2.button(
        "⚙️ Admin Console Login" + ("  ✓" if is_adm else ""),
        key="shutter_pick_admin",
        type="primary" if is_adm else "secondary",
        width="stretch",
    ):
        st.session_state["staff_role_shutter"] = "admin"
        st.rerun()

    if st.session_state["staff_role_shutter"] == "officer":
        _officer_form(f)
    else:
        _admin_form()


def home_screen():
    st.session_state.setdefault("ui_lang", "English")
    st.session_state.setdefault("page", "home")
    st.session_state.setdefault("active_shutter", None)  # None | 'citizen' | 'staff'

    inject_theme()
    t = get_translation(st.session_state["ui_lang"])
    f = FORM_TEXT.get(st.session_state["ui_lang"], FORM_TEXT["English"])

    render_gov_ribbon(t["strip"])

    # -------------------- TOP NAVIGATION --------------------
    nav1, nav2, nav3, nav4 = st.columns([3.0, 1.15, 0.85, 1.0], vertical_alignment="center")
    with nav1:
        render_html(
            f"""
            <div class="gov-crest-bar">
                <div class="gov-emblem">स</div>
                <div>
                    <div class="gov-brand-title">{t['title']}</div>
                    <div class="gov-brand-sub">{t['brand_sub']} · MAHARASHTRA</div>
                </div>
            </div>
            """
        )
    with nav2:
        if st.button(f"🧪 {f['ext_btn']}", key="nav_extensions_btn", width="stretch"):
            st.session_state["nav_target"] = "extensions"
            st.rerun()
    with nav3:
        if st.button("Admin", key="nav_admin_btn", width="stretch"):
            st.session_state["nav_target"] = "admin"
            st.rerun()
    with nav4:
        current = st.session_state["ui_lang"]
        st.session_state["ui_lang"] = st.selectbox(
            "Select Language",
            options=LANGUAGES,
            index=LANGUAGES.index(current) if current in LANGUAGES else 0,
            label_visibility="collapsed",
            key="home_language",
        )

    # -------------------- HERO BANNER --------------------
    render_html(
        f"""
        <div id="home" class="gov-hero" {hero_style()}>
            <div class="gov-hero-badge">{t['badge']}</div>
            <h1>{t['title']}</h1>
            <p>{t['desc']}</p>
        </div>
        """
    )

    # -------------------- SHUTTER ROLE SELECTOR --------------------
    render_html(
        f"""
        <div id="services" class="gov-section-title">{f['heading']}</div>
        <div class="gov-section-rule"></div>
        <div class="gov-section-sub">{f['sub']}</div>
        """
    )

    active = st.session_state["active_shutter"]
    sc1, sc2 = st.columns(2, gap="large")

    with sc1:
        cit_cls = "shutter-card-preview navy-accent" + (" active-card" if active == "citizen" else "")
        render_html(
            f"""
            <div class="{cit_cls}">
                <span class="shutter-pill pill-navy">👤 {t['cit_pill']}</span>
                <div class="shutter-title">{t['cit_title']}</div>
                <div class="shutter-desc">{t['cit_sub']}</div>
            </div>
            """
        )
        if st.button(
            f["close_shutter"] if active == "citizen" else f"👤 Citizen · {f['open_shutter']}",
            key="toggle_citizen_shutter",
            type="primary" if active == "citizen" else "secondary",
            width="stretch",
        ):
            st.session_state["active_shutter"] = None if active == "citizen" else "citizen"
            st.rerun()

    with sc2:
        stf_cls = "shutter-card-preview emerald-accent" + (" active-card" if active == "staff" else "")
        render_html(
            f"""
            <div class="{stf_cls}">
                <span class="shutter-pill pill-emerald">🏛️ AUTHORIZED PORTAL · STAFF</span>
                <div class="shutter-title">{f['staff_title']}</div>
                <div class="shutter-desc">{f['staff_sub']}</div>
            </div>
            """
        )
        if st.button(
            f["close_shutter"] if active == "staff" else f"🏛️ Staff (Officer / Admin) · {f['open_shutter']}",
            key="toggle_staff_shutter",
            type="primary" if active == "staff" else "secondary",
            width="stretch",
        ):
            st.session_state["active_shutter"] = None if active == "staff" else "staff"
            st.rerun()

    # Slide-down shutter drawer
    if active == "citizen":
        _citizen_shutter(f)
    elif active == "staff":
        _staff_shutter(f)

    # -------------------- SERVICE CHARTER --------------------
    render_html(
        """
        <div class="charter-grid">
            <div class="charter-card">
                <div style="font-size:22px;">🎙️</div>
                <h4>4-Language Voice Intake</h4>
                <p>Speak or type in Marathi, Hindi, Telugu, or English with live confirmation before filing.</p>
            </div>
            <div class="charter-card">
                <div style="font-size:22px;">⚖️</div>
                <h4>Live Policy &amp; Safety Gate</h4>
                <p>Deterministic V1–V4 rules, local taluka overrides, and zero auto-close on protected cases.</p>
            </div>
            <div class="charter-card">
                <div style="font-size:22px;">🔗</div>
                <h4>Multi-Dept Task Control</h4>
                <p>Linked tasks, dependency locks, A→B→A loop breaker, and recurring hotspot analytics.</p>
            </div>
            <div class="charter-card">
                <div style="font-size:22px;">📸</div>
                <h4>Anti-Spoofing &amp; Audit</h4>
                <p>Perceptual photo verification, prompt-injection firewall, and full escalation timeline.</p>
            </div>
        </div>
        """
    )

    render_footer(t["title"], t["footer_about"], t["footer_links"], t["footer_tag"])
