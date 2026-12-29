"""Home Portal — Architectural Black & Cream Editorial UI with Animated Shutter Login."""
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
from frontend.theme import inject_theme, render_footer, render_html, render_section_head, render_topbar
from frontend.utils.translations import get_translation

LANGUAGES = ["English", "मराठी", "हिंदी", "తెలుగు"]

LABELS = {
    "English": {
        "select_heading": "Access Portals",
        "select_sub": "Choose Citizen or Staff to slide open the secure login shutter",
        "login": "Sign in",
        "register": "Create account",
        "name": "Full name",
        "email": "Email address",
        "password": "Password",
        "logout": "Sign out",
        "department": "Department",
        "officer_id": "Officer ID",
        "signed_in": "Signed in as",
        "staff_title": "Staff Portal",
        "staff_desc": "Authorized Department Officers & System Administrators. Select your role inside.",
        "open": "Open Shutter ↓",
        "close": "Close Shutter ↑",
    },
    "मराठी": {
        "select_heading": "प्रवेश पोर्टल",
        "select_sub": "सुरक्षित लॉगिन शटर उघडण्यासाठी नागरिक किंवा कर्मचारी निवडा",
        "login": "लॉगिन",
        "register": "नोंदणी करा",
        "name": "पूर्ण नाव",
        "email": "ईमेल पत्ता",
        "password": "पासवर्ड",
        "logout": "लॉगआउट",
        "department": "विभाग",
        "officer_id": "अधिकारी आयडी",
        "signed_in": "लॉगिन केलेले",
        "staff_title": "कर्मचारी पोर्टल",
        "staff_desc": "अधिकृत अधिकारी आणि सिस्टीम अ‍ॅडमिनसाठी — आतून भूमिका निवडा.",
        "open": "शटर उघडा ↓",
        "close": "शटर बंद करा ↑",
    },
    "हिंदी": {
        "select_heading": "प्रवेश पोर्टल",
        "select_sub": "सुरक्षित लॉगिन शटर खोलने के लिए नागरिक या कर्मचारी चुनें",
        "login": "लॉगिन",
        "register": "पंजीकरण करें",
        "name": "पूरा नाम",
        "email": "ईमेल पता",
        "password": "पासवर्ड",
        "logout": "लॉगआउट",
        "department": "विभाग",
        "officer_id": "अधिकारी आईडी",
        "signed_in": "लॉगिन किया है",
        "staff_title": "कर्मचारी पोर्टल",
        "staff_desc": "अधिकृत अधिकारी एवं सिस्टम एडमिन के लिए — अंदर भूमिका चुनें।",
        "open": "शटर खोलें ↓",
        "close": "शटर बंद करें ↑",
    },
    "తెలుగు": {
        "select_heading": "ప్రవేశ పోర్టల్",
        "select_sub": "సురక్షిత లాగిన్ షట్టర్ తెరవడానికి పౌరుడు లేదా సిబ్బందిని ఎంచుకోండి",
        "login": "లాగిన్",
        "register": "నమోదు",
        "name": "పూర్తి పేరు",
        "email": "ఇమెయిల్",
        "password": "పాస్‌వర్డ్",
        "logout": "లాగౌట్",
        "department": "విభాగం",
        "officer_id": "అధికారి ఐడి",
        "signed_in": "లాగిన్ అయినవారు",
        "staff_title": "సిబ్బంది పోర్టల్",
        "staff_desc": "అధికారులు మరియు అడ్మిన్ల కోసం — లోపల మీ పాత్రను ఎంచుకోండి.",
        "open": "షట్టర్ తెరవండి ↓",
        "close": "షట్టర్ మూసివేయండి ↑",
    },
}


def _citizen_shutter(f: dict):
    render_html(
        """
        <div class="bc-shutter-bar">
            <strong>Citizen Access Shutter</strong>
            <span>Public Filing · Voice Intake · Live Status</span>
        </div>
        """
    )
    _, center, _ = st.columns([0.6, 2.2, 0.6])
    with center:
        user = st.session_state.get("user")
        if user and user["role"] == "citizen":
            with st.container(border=True):
                st.success(f"{f['signed_in']} **{user['full_name']}**")
                c1, c2 = st.columns(2)
                if c1.button("Open Citizen Dashboard →", type="primary", width="stretch"):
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
                    email = st.text_input(f["email"], key="citizen_login_email", placeholder="you@example.com")
                    password = st.text_input(f["password"], type="password", key="citizen_login_password", placeholder="••••••••")
                    if st.form_submit_button(f["login"], width="stretch"):
                        res = login_citizen(email, password)
                        if res["success"]:
                            st.session_state["user"] = res["user"]
                            st.session_state["access_token"] = res["access_token"]
                            st.session_state["refresh_token"] = res["refresh_token"]
                            st.session_state["page"] = "citizen_dashboard"
                            st.rerun()
                        else:
                            st.error(res["message"])
            with register_tab:
                with st.form("citizen_register_form", border=False):
                    full_name = st.text_input(f["name"], key="citizen_reg_name", placeholder="Full name")
                    email = st.text_input(f["email"], key="citizen_reg_email", placeholder="you@example.com")
                    password = st.text_input(f["password"], type="password", key="citizen_reg_password", placeholder="At least 8 characters")
                    if st.form_submit_button(f["register"], width="stretch"):
                        res = register_citizen(full_name, email, password)
                        (st.success if res["success"] else st.error)(res["message"])


def _staff_shutter(f: dict):
    st.session_state.setdefault("staff_role_shutter", "officer")
    render_html(
        """
        <div class="bc-shutter-bar">
            <strong>Staff Access Shutter</strong>
            <span>Select Department Officer or System Administrator</span>
        </div>
        """
    )
    _, center, _ = st.columns([0.5, 2.4, 0.5])
    with center:
        is_off = st.session_state["staff_role_shutter"] == "officer"
        is_adm = st.session_state["staff_role_shutter"] == "admin"
        r1, r2 = st.columns(2)
        if r1.button(
            "Department Officer" + ("  ●" if is_off else ""),
            key="shutter_pick_officer",
            type="primary" if is_off else "secondary",
            width="stretch",
        ):
            st.session_state["staff_role_shutter"] = "officer"
            st.rerun()
        if r2.button(
            "System Administrator" + ("  ●" if is_adm else ""),
            key="shutter_pick_admin",
            type="primary" if is_adm else "secondary",
            width="stretch",
        ):
            st.session_state["staff_role_shutter"] = "admin"
            st.rerun()

        if st.session_state["staff_role_shutter"] == "officer":
            user = st.session_state.get("user")
            if user and user["role"] == "officer":
                with st.container(border=True):
                    st.success(f"{f['signed_in']} **{user['full_name']}**")
                    c1, c2 = st.columns(2)
                    if c1.button("Open Officer Dashboard →", type="primary", width="stretch"):
                        st.session_state["page"] = "officer_dashboard"
                        st.rerun()
                    if c2.button(f["logout"], key="off_shutter_logout", width="stretch"):
                        for name in ("user", "access_token", "refresh_token"):
                            st.session_state.pop(name, None)
                        st.rerun()
                return

            with st.container(border=True):
                st.caption("Officer accounts require approval against the official department directory.")
                login_tab, register_tab = st.tabs([f["login"], f["register"]])
                with login_tab:
                    with st.form("officer_login_form", border=False):
                        email = st.text_input(f["email"], key="officer_login_email", placeholder="officer@dept.gov.in")
                        password = st.text_input(f["password"], type="password", key="officer_login_password", placeholder="••••••••")
                        if st.form_submit_button("Sign in as Officer", width="stretch"):
                            res = login_officer(email, password)
                            if res["success"]:
                                st.session_state["user"] = res["user"]
                                st.session_state["access_token"] = res["access_token"]
                                st.session_state["refresh_token"] = res["refresh_token"]
                                st.session_state["page"] = "officer_dashboard"
                                st.rerun()
                            else:
                                st.error(res["message"])
                with register_tab:
                    with st.form("officer_register_form", border=False):
                        full_name = st.text_input(f["name"], key="officer_reg_name", placeholder="Official full name")
                        email = st.text_input(f["email"], key="officer_reg_email", placeholder="officer@dept.gov.in")
                        password = st.text_input(f["password"], type="password", key="officer_reg_password", placeholder="At least 8 characters")
                        department = st.selectbox(f["department"], list(load_departments()), key="officer_reg_department")
                        officer_id = st.text_input(f["officer_id"], key="officer_reg_id", placeholder="e.g. DEMO-WAT-001")
                        if st.form_submit_button("Submit Officer Request", width="stretch"):
                            res = register_officer(full_name, email, password, department, officer_id)
                            (st.success if res["success"] else st.error)(res["message"])
        else:
            if st.session_state.get("admin_user"):
                with st.container(border=True):
                    st.success(f"Admin signed in as **{st.session_state['admin_user']['full_name']}**")
                    c1, c2 = st.columns(2)
                    if c1.button("Open Admin Console →", type="primary", width="stretch"):
                        st.session_state["nav_target"] = "admin"
                        st.rerun()
                    if c2.button("Sign out Admin", key="adm_shutter_logout", width="stretch"):
                        st.session_state.pop("admin_user", None)
                        st.rerun()
                return

            with st.container(border=True):
                st.caption("Restricted administrative access. New admin creation requires ADMIN_SETUP_KEY.")
                login_tab, create_tab = st.tabs(["Admin sign in", "Create admin"])
                with login_tab:
                    with st.form("home_admin_login", border=False):
                        email = st.text_input("Admin email", key="home_admin_email", placeholder="admin@samadhansathi.gov.in")
                        password = st.text_input("Password", type="password", key="home_admin_password", placeholder="••••••••")
                        if st.form_submit_button("Sign in to Admin Console", width="stretch"):
                            res = login_admin(email, password)
                            if res["success"]:
                                st.session_state["admin_user"] = res["user"]
                                st.session_state["nav_target"] = "admin"
                                st.rerun()
                            else:
                                st.error(res["message"])
                with create_tab:
                    with st.form("home_admin_create", border=False):
                        name = st.text_input("Full name", key="home_adm_name")
                        email = st.text_input("Email address", key="home_adm_email")
                        password = st.text_input("Password (8+ characters)", type="password", key="home_adm_pw")
                        key = st.text_input("Admin setup key", type="password", key="home_adm_key")
                        if st.form_submit_button("Create admin account", width="stretch"):
                            res = register_admin(name, email, password, key)
                            (st.success if res["success"] else st.error)(res["message"])


def home_screen():
    st.session_state.setdefault("ui_lang", "English")
    st.session_state.setdefault("page", "home")
    st.session_state.setdefault("active_shutter", None)

    inject_theme()
    t = get_translation(st.session_state["ui_lang"])
    f = LABELS.get(st.session_state["ui_lang"], LABELS["English"])

    render_topbar(t["strip"])

    # Header bar
    n1, n2, n3, n4 = st.columns([3.2, 1.15, 0.8, 1.05], vertical_alignment="center")
    with n1:
        render_html(
            f"""
            <div class="bc-brand-wrap">
                <div class="bc-monogram">स</div>
                <div>
                    <div class="bc-brand-name">{t['title']}</div>
                    <div class="bc-brand-sub">{t['brand_sub']} · MAHARASHTRA</div>
                </div>
            </div>
            """
        )
    with n2:
        if st.button("Extensions Lab", key="nav_extensions_btn", width="stretch"):
            st.session_state["nav_target"] = "extensions"
            st.rerun()
    with n3:
        if st.button("Admin", key="nav_admin_btn", width="stretch"):
            st.session_state["nav_target"] = "admin"
            st.rerun()
    with n4:
        cur = st.session_state["ui_lang"]
        st.session_state["ui_lang"] = st.selectbox(
            "Language",
            options=LANGUAGES,
            index=LANGUAGES.index(cur) if cur in LANGUAGES else 0,
            label_visibility="collapsed",
            key="home_language",
        )

    render_html('<hr class="bc-rule">')

    # Hero
    render_html(
        f"""
        <div class="bc-hero">
            <div class="bc-kicker">{t['badge']}</div>
            <h1>{t['title']}</h1>
            <p>{t['desc']}</p>
            <div class="bc-hero-meta">
                <div class="bc-hero-stat"><b>04</b><span>AI Agents</span></div>
                <div class="bc-hero-stat"><b>04</b><span>Languages</span></div>
                <div class="bc-hero-stat"><b>07</b><span>Live Extensions</span></div>
                <div class="bc-hero-stat"><b>28</b><span>Specialist Cells</span></div>
            </div>
        </div>
        """
    )

    # Shutter Role Selector
    render_section_head(f["select_heading"], f["select_sub"])

    active = st.session_state["active_shutter"]
    c1, c2 = st.columns(2, gap="large")

    with c1:
        open_cls = " is-open" if active == "citizen" else ""
        render_html(
            f"""
            <div class="bc-portal-tile{open_cls}">
                <div class="bc-portal-num">PORTAL / 01 · PUBLIC</div>
                <div class="bc-portal-title">{t['cit_title']}</div>
                <div class="bc-portal-desc">{t['cit_sub']}</div>
            </div>
            """
        )
        if st.button(
            f"Citizen · {f['close']}" if active == "citizen" else f"Citizen · {f['open']}",
            key="toggle_citizen_shutter",
            type="primary" if active == "citizen" else "secondary",
            width="stretch",
        ):
            st.session_state["active_shutter"] = None if active == "citizen" else "citizen"
            st.rerun()

    with c2:
        open_cls = " is-open" if active == "staff" else ""
        render_html(
            f"""
            <div class="bc-portal-tile{open_cls}">
                <div class="bc-portal-num">PORTAL / 02 · AUTHORIZED STAFF</div>
                <div class="bc-portal-title">{f['staff_title']}</div>
                <div class="bc-portal-desc">{f['staff_desc']}</div>
            </div>
            """
        )
        if st.button(
            f"Staff (Officer / Admin) · {f['close']}" if active == "staff" else f"Staff (Officer / Admin) · {f['open']}",
            key="toggle_staff_shutter",
            type="primary" if active == "staff" else "secondary",
            width="stretch",
        ):
            st.session_state["active_shutter"] = None if active == "staff" else "staff"
            st.rerun()

    if active == "citizen":
        _citizen_shutter(f)
    elif active == "staff":
        _staff_shutter(f)

    # Capabilities strip
    st.write("")
    render_section_head("Platform Standards", "Built for accountability & transparency")
    render_html(
        """
        <div class="bc-pillars">
            <div class="bc-pillar">
                <div class="bc-pillar-idx">01</div>
                <h4>Multilingual Intake</h4>
                <p>Two-way voice and text complaints in Marathi, Hindi, Telugu, and English with confirmation gate.</p>
            </div>
            <div class="bc-pillar">
                <div class="bc-pillar-idx">02</div>
                <h4>Live Policy Engine</h4>
                <p>Atomic V1–V4 rules, local taluka overrides, strict schema validation, and protected human review.</p>
            </div>
            <div class="bc-pillar">
                <div class="bc-pillar-idx">03</div>
                <h4>Multi-Dept Tasks</h4>
                <p>Parallel and blocked task graphs, transfer history, A→B→A loop breaker, and hotspot analytics.</p>
            </div>
            <div class="bc-pillar">
                <div class="bc-pillar-idx">04</div>
                <h4>Evidence &amp; Security</h4>
                <p>Photo reuse &amp; crop forensics, prompt-injection firewall, PII masking, and escalation audit logs.</p>
            </div>
        </div>
        """
    )

    render_footer(t["title"], t["footer_about"], t["footer_links"], t["footer_tag"])
