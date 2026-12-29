import base64
from pathlib import Path

import streamlit as st
from src.databases.db import (
    login_citizen,
    login_officer,
    register_citizen,
    register_officer,
)
from src.databases.grievances import load_departments
from src.utils.translations import get_translation

LANGUAGES = ["English", "मराठी", "हिंदी", "తెలుగు"]

# Put your photo at assets/citizens.jpg in the project root
HERO_IMAGE = Path("assets/citizens.jpg")

# Labels for the login / register forms inside the two cards
FORM_TEXT = {
    "English": {"nav": "Login / Register", "heading": "Login or Register", "sub": "Choose Citizen or Officer to continue",
        "login": "Login", "register": "Register", "name": "Full name", "email": "Email",
                "password": "Password", "logout": "Logout", "department": "Department", "officer_id": "Officer ID",
                "logged_in": "Logged in as"},
    "मराठी": {"nav": "लॉगिन / नोंदणी", "heading": "लॉगिन किंवा नोंदणी करा", "sub": "पुढे जाण्यासाठी नागरिक किंवा अधिकारी निवडा",
        "login": "लॉगिन", "register": "नोंदणी", "name": "पूर्ण नाव", "email": "ईमेल",
              "password": "पासवर्ड", "logout": "लॉगआउट", "department": "विभाग", "officer_id": "अधिकारी आयडी",
              "logged_in": "लॉगिन केलेले"},
    "हिंदी": {"nav": "लॉगिन / पंजीकरण", "heading": "लॉगिन या पंजीकरण करें", "sub": "आगे बढ़ने के लिए नागरिक या अधिकारी चुनें",
        "login": "लॉगिन", "register": "पंजीकरण", "name": "पूरा नाम", "email": "ईमेल",
              "password": "पासवर्ड", "logout": "लॉगआउट", "department": "विभाग", "officer_id": "अधिकारी आईडी",
              "logged_in": "लॉगिन किया है"},
    "తెలుగు": {"nav": "లాగిన్ / నమోదు", "heading": "లాగిన్ లేదా నమోదు చేయండి", "sub": "కొనసాగడానికి పౌరుడు లేదా అధికారిని ఎంచుకోండి",
        "login": "లాగిన్", "register": "నమోదు", "name": "పూర్తి పేరు", "email": "ఇమెయిల్",
               "password": "పాస్‌వర్డ్", "logout": "లాగౌట్", "department": "విభాగం", "officer_id": "అధికారి ఐడి",
               "logged_in": "లాగిన్ అయినవారు"},
}

ADMIN_NAV = {"English": "Admin", "मराठी": "अ‍ॅडमिन", "हिंदी": "एडमिन", "తెలుగు": "అడ్మిన్"}

CSS = """
<style>
[data-testid="stAppViewContainer"] { background: #F3F6FA; }
[data-testid="stHeader"] { display: none; }
[data-testid="stMain"] { overflow-x: hidden; }
[data-testid="stMainBlockContainer"] {
    max-width: 1120px;
    padding-top: 0 !important;
    padding-bottom: 2rem;
}

/* Top strip: stretch to both screen edges */
.gov-strip, .tricolor {
    width: 100vw;
    margin-left: calc(50% - 50vw);
}
.gov-strip {
    background: #142C4B;
    color: #E8EEF7;
    padding: 7px 22px;
    font-size: 11px;
    letter-spacing: .35px;
    text-align: center;
}
.tricolor {
    height: 4px;
    background: linear-gradient(to right,
        #FF9933 0 33.33%, #FFFFFF 33.33% 66.66%, #138808 66.66% 100%);
}

/* Navigation */
.brand { display: flex; align-items: center; gap: 12px; padding: 7px 0; }
.brand-icon {
    width: 43px; height: 43px; border-radius: 10px;
    background: #173B65; color: white;
    display: flex; align-items: center; justify-content: center;
    font-size: 21px; font-weight: 800;
}
.brand-name { color: #173B65; font-size: 17px; font-weight: 800; line-height: 1.3; }
.brand-sub { color: #64748B; font-size: 10px; letter-spacing: .8px; font-weight: 600; }
a.nav-link {
    color: #173B65 !important;
    font-size: 13px;
    font-weight: 650;
    text-decoration: none !important;
    white-space: nowrap;
}

/* Hero */
.hero {
    background: linear-gradient(120deg, #173B65, #24568A);
    border-radius: 14px;
    padding: 37px 25px;
    text-align: center;
    margin: 22px 0 28px 0;
    box-shadow: 0 8px 22px rgba(23, 59, 101, .15);
    border-bottom: 4px solid #E69A35;
}
.hero-label {
    display: inline-block;
    color: #FDE7C5;
    border: 1px solid rgba(255,255,255,.25);
    background: rgba(255,255,255,.09);
    padding: 6px 14px;
    border-radius: 30px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1px;
    margin-bottom: 14px;
}
.hero h1 { color: #FFFFFF !important; font-size: 37px; font-weight: 800; margin: 0 0 12px 0; }
.hero p { color: #E0EAF5; font-size: 14px; line-height: 1.7; max-width: 720px; margin: auto; }

/* Section heading */
.section-heading { color: #173B65; text-align: center; font-size: 21px; font-weight: 800; margin: 8px 0 5px 0; }
.section-sub { color: #64748B; font-size: 13px; text-align: center; margin-bottom: 22px; }

/* Portal cards (targeted by container key) */
.st-key-citizen_card, .st-key-officer_card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 23px 21px;
    box-shadow: 0 4px 14px rgba(15,23,42,.055);
}
.st-key-citizen_card { border-top: 4px solid #2864D9; }
.st-key-officer_card { border-top: 4px solid #15968C; }
.portal-icon { font-size: 27px; margin-bottom: 11px; }
.portal-pill {
    display: inline-block;
    padding: 5px 10px;
    border-radius: 5px;
    font-size: 10px;
    font-weight: 750;
    letter-spacing: .5px;
    margin-bottom: 12px;
}
.blue-pill { background: #EFF6FF; color: #1D4ED8; }
.teal-pill { background: #F0FDFA; color: #0F766E; }
.portal-title { color: #172B45; font-size: 20px; font-weight: 800; line-height: 1.35; margin-bottom: 8px; }
.portal-description { color: #64748B; font-size: 13px; line-height: 1.6; min-height: 63px; margin-bottom: 13px; }
.st-key-citizen_card label p, .st-key-officer_card label p { color: #334155; }
.st-key-citizen_card button[role="tab"] p, .st-key-officer_card button[role="tab"] p { color: #172B45; font-weight: 650; }

/* Form submit buttons */
.st-key-citizen_card [data-testid="stFormSubmitButton"] button,
.st-key-officer_card [data-testid="stFormSubmitButton"] button {
    border: none;
    border-radius: 7px;
    min-height: 40px;
    font-weight: 650;
}
.st-key-citizen_card [data-testid="stFormSubmitButton"] button p,
.st-key-officer_card [data-testid="stFormSubmitButton"] button p { color: white; }
.st-key-citizen_card [data-testid="stFormSubmitButton"] button { background: #2864D9; }
.st-key-citizen_card [data-testid="stFormSubmitButton"] button:hover { background: #174DB5; }
.st-key-officer_card [data-testid="stFormSubmitButton"] button { background: #15968C; }
.st-key-officer_card [data-testid="stFormSubmitButton"] button:hover { background: #10766F; }

/* Footer */
.footer {
    border-top: 1px solid #DCE3EC;
    margin-top: 35px;
    padding-top: 18px;
    text-align: center;
    color: #64748B;
    font-size: 11px;
    line-height: 1.8;
}

@media (max-width: 650px) {
    .hero { padding: 27px 15px; }
    .hero h1 { font-size: 27px; }
    .st-key-citizen_card, .st-key-officer_card { padding: 18px; }
}
</style>
"""


def render_html(code):
    """Remove indentation and blank lines so Markdown does not show HTML as code."""
    clean = "\n".join(line.strip() for line in code.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)


@st.cache_data(ttl=3600)
def hero_style():
    """Return an inline background style, or nothing if the photo is missing."""
    if not HERO_IMAGE.is_file():
        return ""
    data = base64.b64encode(HERO_IMAGE.read_bytes()).decode()
    return (
        'style="background: linear-gradient(rgba(15,40,72,.78), rgba(15,40,72,.78)), '
        f"url('data:image/jpeg;base64,{data}') center / cover no-repeat;\""
    )


def portal_card(t, prefix, role, pill_class, icon):
    """One card: heading, then Login and Register forms."""
    f = FORM_TEXT.get(st.session_state["ui_lang"], FORM_TEXT["English"])
    is_officer = role == "officer"

    with st.container(key=f"{role}_card"):
        render_html(f"""
        <div class="portal-icon">{icon}</div>
        <div class="portal-pill {pill_class}">{t[f'{prefix}_pill']}</div>
        <div class="portal-title">{t[f'{prefix}_title']}</div>
        <div class="portal-description">{t[f'{prefix}_sub']}</div>
        """)

        user = st.session_state.get("user")
        if user and user["role"] == role:
            st.success(f"{f['logged_in']} {user['full_name']}")
            if st.button(f["logout"], key=f"{role}_logout", width="stretch"):
                for name in ("user", "access_token", "refresh_token"):
                    st.session_state.pop(name, None)
                st.rerun()
            return

        login_tab, register_tab = st.tabs([f["login"], f["register"]])

        with login_tab:
            with st.form(f"{role}_login_form", border=False):
                email = st.text_input(f["email"], key=f"{role}_login_email")
                password = st.text_input(f["password"], type="password", key=f"{role}_login_password")
                submitted = st.form_submit_button(f["login"], width="stretch")

            if submitted:
                login = login_officer if is_officer else login_citizen
                result = login(email, password)
                if result["success"]:
                    st.session_state["user"] = result["user"]
                    st.session_state["access_token"] = result["access_token"]
                    st.session_state["refresh_token"] = result["refresh_token"]
                    st.session_state["page"] = f"{role}_dashboard"
                    st.rerun()
                else:
                    st.error(result["message"])

        with register_tab:
            with st.form(f"{role}_register_form", border=False):
                full_name = st.text_input(f["name"], key=f"{role}_reg_name")
                email = st.text_input(f["email"], key=f"{role}_reg_email")
                password = st.text_input(f["password"], type="password", key=f"{role}_reg_password")
                if is_officer:
                    department = st.selectbox(f["department"], list(load_departments()), key="officer_reg_department")
                if is_officer:
                    officer_id = st.text_input(f["officer_id"], key="officer_reg_id")
                submitted = st.form_submit_button(f["register"], width="stretch")

            if submitted:
                if is_officer:
                    result = register_officer(full_name, email, password, department, officer_id)
                else:
                    result = register_citizen(full_name, email, password)
                (st.success if result["success"] else st.error)(result["message"])


def home_screen():
    st.session_state.setdefault("ui_lang", "English")
    st.session_state.setdefault("page", "home")

    st.html(CSS)  # style-only st.html adds no blank space at the top

    # Placeholder so the top strip can be translated after the language is chosen
    strip = st.empty()

    # -------------------- TOP NAVIGATION --------------------
    nav1, nav2, nav3, nav4, nav_ext, nav_admin, nav5 = st.columns(
        [2.1, 0.65, 0.7, 1.05, 1.15, 0.85, 1.1], vertical_alignment="center"
    )

    with nav5:
        current = st.session_state["ui_lang"]
        st.session_state["ui_lang"] = st.selectbox(
            "Select Language",
            options=LANGUAGES,
            index=LANGUAGES.index(current) if current in LANGUAGES else 0,
            label_visibility="collapsed",
            key="home_language",
        )

    t = get_translation(st.session_state["ui_lang"])
    f = FORM_TEXT.get(st.session_state["ui_lang"], FORM_TEXT["English"])

    with strip:
        render_html(f"""
        <div class="gov-strip">{t['strip']}</div>
        <div class="tricolor"></div>
        """)

    with nav1:
        render_html(f"""
        <div class="brand">
            <div class="brand-icon">S</div>
            <div>
                <div class="brand-name">{t['title']}</div>
                <div class="brand-sub">{t['brand_sub']}</div>
            </div>
        </div>
        """)

    for column, anchor, label in (
        (nav2, "home", t["nav_home"]),
        (nav3, "about", t["nav_about"]),
        (nav4, "services", f["nav"]),
    ):
        with column:
            render_html(f'<a class="nav-link" href="#{anchor}" target="_self">{label}</a>')

    with nav_ext:
        if st.button("Extensions Lab", key="nav_extensions_btn"):
            st.session_state["nav_target"] = "extensions"
            st.rerun()

    with nav_admin:
        if st.button(ADMIN_NAV.get(st.session_state["ui_lang"], "Admin"), key="nav_admin_btn"):
            st.session_state["nav_target"] = "admin"
            st.rerun()

    # -------------------- HERO --------------------
    render_html(f"""
    <div id="home" class="hero" {hero_style()}>
        <div class="hero-label">{t['badge']}</div>
        <h1>{t['title']}</h1>
        <p>{t['desc']}</p>
    </div>
    """)

    # -------------------- PORTALS --------------------
    render_html(f"""
    <div id="services" class="section-heading">{f['heading']}</div>
    <div class="section-sub">{f['sub']}</div>
    """)

    col1, col2 = st.columns(2, gap="large")

    with col1:
        portal_card(t, "cit", "citizen", "blue-pill", "👤")

    with col2:
        portal_card(t, "off", "officer", "teal-pill", "🏛️")

    # -------------------- FOOTER / ABOUT --------------------
    render_html(f"""
    <div id="about" class="footer">
        <b style="color:#173B65;font-size:13px;">{t['title']}</b><br>
        {t['footer_about']}<br>
        {t['footer_links']}<br>
        <span style="color:#94A3B8;">{t['footer_tag']}</span>
    </div>
    """)