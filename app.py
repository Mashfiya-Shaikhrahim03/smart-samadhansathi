# import streamlit as st

# from src.screens.citizen_screen import citizen_screen
# from src.screens.home_screen import home_screen
# from src.screens.officer_screen import officer_screen


# def main():

#     st.set_page_config(
#         page_title="Smart SamadhanSathi",
#         page_icon="🇮🇳",
#         layout="wide",
#         initial_sidebar_state="collapsed",
#     )

#     # home_screen() saves the logged-in profile (returned by db.py) in "user"
#     user = st.session_state.get('user')
#     role = user['role'] if user else None
#     st.session_state['role'] = role

#     # Each screen is a real page with its own address, so the browser's back arrow works
#     home = st.Page(home_screen, title="Home", default=True)
#     dashboards = {
#         'citizen': st.Page(citizen_screen, title="Citizen", url_path="citizen"),
#         'officer': st.Page(officer_screen, title="Officer", url_path="officer"),
#     }
#     current = st.navigation([home, *dashboards.values()], position="hidden")

#     # Right after login, home_screen() sets "page" to "citizen_dashboard" or "officer_dashboard"
#     if st.session_state.get('page') == f"{role}_dashboard":
#         st.session_state['page'] = 'home'
#         st.switch_page(dashboards[role])

#     # A dashboard can only be opened by a logged-in user with that role
#     if current.url_path in dashboards and current.url_path != role:
#         st.switch_page(home)

#     current.run()


# main()

import streamlit as st

from src.screens.admin_screen import admin_screen
from src.screens.citizen_screen import citizen_screen
from src.screens.home_screen import home_screen
from src.screens.officer_screen import officer_screen


def main():

    st.set_page_config(
        page_title="Smart SamadhanSathi",
        page_icon="🇮🇳",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    # home_screen() saves the logged-in profile (returned by db.py) in "user"
    user = st.session_state.get('user')
    role = user['role'] if user else None
    st.session_state['role'] = role

    # Each screen is a real page with its own address, so the browser's back arrow works
    home = st.Page(home_screen, title="Home", default=True)
    dashboards = {
        'citizen': st.Page(citizen_screen, title="Citizen", url_path="citizen"),
        'officer': st.Page(officer_screen, title="Officer", url_path="officer"),
    }
    admin = st.Page(admin_screen, title="Admin", url_path="admin")  # protected by ADMIN_PASSWORD
    current = st.navigation([home, *dashboards.values(), admin], position="hidden")

    # Right after login, home_screen() sets "page" to "citizen_dashboard" or "officer_dashboard"
    if st.session_state.get('page') == f"{role}_dashboard":
        st.session_state['page'] = 'home'
        st.switch_page(dashboards[role])

    # A dashboard can only be opened by a logged-in user with that role
    if current.url_path in dashboards and current.url_path != role:
        st.switch_page(home)

    current.run()


main()