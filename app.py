import streamlit as st

from frontend.screens.admin_screen import admin_screen
from frontend.screens.citizen_screen import citizen_screen
from frontend.screens.extensions_screen import extensions_screen
from frontend.screens.home_screen import home_screen
from frontend.screens.officer_screen import officer_screen


def main():
    st.set_page_config(
        page_title="Smart SamadhanSathi",
        page_icon="🇮🇳",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    user = st.session_state.get("user")
    role = user["role"] if user else None
    st.session_state["role"] = role

    home = st.Page(home_screen, title="Home", default=True)
    dashboards = {
        "citizen": st.Page(citizen_screen, title="Citizen", url_path="citizen"),
        "officer": st.Page(officer_screen, title="Officer", url_path="officer"),
    }
    admin = st.Page(admin_screen, title="Admin", url_path="admin")
    extensions = st.Page(extensions_screen, title="Extensions Lab", url_path="extensions")
    current = st.navigation([home, *dashboards.values(), admin, extensions], position="hidden")

    # Programmatic safe navigation across pages
    target = st.session_state.pop("nav_target", None)
    if target == "home":
        st.switch_page(home)
    elif target == "extensions":
        st.switch_page(extensions)
    elif target == "admin":
        st.switch_page(admin)

    # Right after login, home_screen() sets "page" to "citizen_dashboard" or "officer_dashboard"
    if st.session_state.get("page") == f"{role}_dashboard":
        st.session_state["page"] = "home"
        st.switch_page(dashboards[role])

    # A dashboard can only be opened by a logged-in user with that role
    if current.url_path in dashboards and current.url_path != role:
        st.switch_page(home)

    current.run()


main()
