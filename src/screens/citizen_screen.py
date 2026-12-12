# import streamlit as st

# from src.agents.intake import analyze
# from src.agents.voice import synthesize, transcribe
# from src.databases.db import logout_user
# from src.databases.grievance_store import STAGES, add_complaint, category_rows, list_for_citizen

# LANGUAGES = ["English", "मराठी", "हिंदी", "తెలుగు"]

# CSS = """
# <style>
# .dash-title { color: #173B65; font-size: 22px; font-weight: 800; margin: 0; }
# .dash-sub { color: #64748B; font-size: 13px; margin-bottom: 8px; }
# .reply-box {
#     background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px;
#     padding: 12px 14px; color: #1E293B; font-size: 15px; line-height: 1.5;
# }
# </style>
# """


# def _logout():
#     logout_user()
#     st.session_state["user"] = None
#     st.session_state["page"] = None
#     for key in ("draft_result", "reply_audio", "speak_error", "heard_text", "last_submit"):
#         st.session_state.pop(key, None)
#     st.rerun()


# def _stage_bar(stage):
#     current = STAGES.index(stage) if stage in STAGES else 0
#     columns = st.columns(len(STAGES))
#     for index, (column, name) in enumerate(zip(columns, STAGES)):
#         with column:
#             if index < current:
#                 st.markdown(f":green[**{index + 1}. {name}**]")
#             elif index == current:
#                 st.markdown(f":blue[**{index + 1}. {name}**]")
#             else:
#                 st.markdown(f":gray[{index + 1}. {name}]")


# def _category_options():
#     return {
#         f"{row['category_id']} — {row['subcategory']}": row
#         for row in category_rows()
#     }


# def citizen_screen():
#     st.html(CSS)
#     user = st.session_state["user"]
#     st.session_state.setdefault("ui_lang", "English")

#     title, language, action = st.columns([2.4, 1.1, 0.7], vertical_alignment="center")
#     with title:
#         st.markdown(f"<div class='dash-title'>Citizen dashboard</div>", unsafe_allow_html=True)
#         st.markdown(
#             f"<div class='dash-sub'>{user['name']} · file a complaint and follow the officer's progress</div>",
#             unsafe_allow_html=True,
#         )
#     with language:
#         current = st.session_state["ui_lang"]
#         st.session_state["ui_lang"] = st.selectbox(
#             "Reply language",
#             LANGUAGES,
#             index=LANGUAGES.index(current) if current in LANGUAGES else 0,
#             key="citizen_language",
#         )
#     with action:
#         if st.button("Log out", width="stretch"):
#             _logout()

#     filing, tracker = st.columns([1.15, 0.85], gap="large")

#     with filing:
#         st.subheader("Speak or type")
#         st.caption("The assistant replies in the language selected above, in text and by voice.")
#         audio = st.audio_input("Hold to speak, or use the box below", key="citizen_mic")
#         typed = st.text_area(
#             "Complaint",
#             placeholder="Example: There is a pothole near Pathrad and two-wheelers are falling.",
#             height=110,
#             key="typed_complaint",
#         )
#         if st.button("Prepare draft", type="primary", width="stretch"):
#             text = typed.strip()
#             voice_error = ""
#             if audio is not None:
#                 spoken, voice_error = transcribe(audio.getvalue(), st.session_state["ui_lang"])
#                 if spoken:
#                     text = spoken
#             if not text:
#                 st.session_state["intake_error"] = voice_error or "Speak or type a complaint first."
#             else:
#                 result = analyze(text, st.session_state["ui_lang"])
#                 reply_audio, speak_error = synthesize(result["reply"], st.session_state["ui_lang"])
#                 options = _category_options()
#                 choice = next(
#                     (label for label, row in options.items() if row["category_id"] == result["category_id"]),
#                     next(iter(options)),
#                 )
#                 st.session_state.update({
#                     "draft_result": result,
#                     "reply_audio": reply_audio,
#                     "speak_error": speak_error,
#                     "heard_text": text,
#                     "edit_choice": choice,
#                     "edit_location": result["location"],
#                     "edit_draft": result["formal_draft"],
#                     "intake_error": voice_error,
#                 })
#             st.rerun()

#         if st.session_state.get("intake_error"):
#             st.warning(st.session_state["intake_error"])
#         if st.session_state.get("last_submit"):
#             grievance_id, count, priority = st.session_state["last_submit"]
#             if priority == "URGENT":
#                 st.error(
#                     f"{grievance_id} was marked urgent. {count} similar open complaints "
#                     "at this place are now on the officer dashboard."
#                 )
#             else:
#                 st.success(f"{grievance_id} is filed. The status bar on the right follows the officer's work.")

#         result = st.session_state.get("draft_result")
#         if result:
#             st.markdown("**Assistant**")
#             st.markdown(f"<div class='reply-box'>{result['reply']}</div>", unsafe_allow_html=True)
#             if st.session_state.get("reply_audio"):
#                 st.audio(st.session_state["reply_audio"], format="audio/mp3")
#             elif st.session_state.get("speak_error"):
#                 st.warning(st.session_state["speak_error"])
#             st.caption(f"Heard: {st.session_state.get('heard_text', '')}")
#             if result.get("warning"):
#                 st.warning(result["warning"])

#             options = _category_options()
#             if st.session_state.get("edit_choice") not in options:
#                 st.session_state["edit_choice"] = next(iter(options))
#             choice = st.selectbox("Category", list(options), key="edit_choice")
#             selected = options[choice]
#             st.caption(f"Department: {selected['responsible_department']}")
#             if str(selected["sensitive"]).lower() == "true":
#                 st.info("This category stays with an officer for human review.")
#             location = st.text_input("Location", key="edit_location")
#             draft = st.text_area("Formal draft", key="edit_draft", height=220)
#             if st.button("Submit complaint", width="stretch"):
#                 record = {
#                     "citizen_id": user["id"],
#                     "citizen_name": user.get("name", "Citizen"),
#                     "original_text": st.session_state.get("heard_text", draft),
#                     "language": result["language"],
#                     "category_id": selected["category_id"],
#                     "category": selected["category"],
#                     "subcategory": selected["subcategory"],
#                     "department": selected["responsible_department"],
#                     "location": location.strip() or "Not specified",
#                     "formal_draft": draft.strip(),
#                     "summary": result["summary"],
#                     "priority": selected["default_priority"] or "MEDIUM",
#                     "stage": "Submitted",
#                     "officer_note": "",
#                     "sensitive": str(selected["sensitive"]).lower() == "true",
#                 }
#                 saved, count = add_complaint(record)
#                 st.session_state["last_submit"] = (saved["id"], count, saved["priority"])
#                 for key in ("draft_result", "reply_audio", "speak_error", "heard_text", "edit_choice", "edit_location", "edit_draft"):
#                     st.session_state.pop(key, None)
#                 st.rerun()

#     with tracker:
#         st.subheader("Status tracker")
#         st.caption("Refresh after the officer moves a stage or writes a note.")
#         if st.button("Refresh status", width="stretch"):
#             st.rerun()
#         mine = sorted(
#             list_for_citizen(user["id"]),
#             key=lambda row: row.get("created_at", ""),
#             reverse=True,
#         )
#         if not mine:
#             st.info("You have not filed a complaint yet.")
#         for row in mine:
#             st.markdown(f"**{row['id']}** · {row.get('priority', 'MEDIUM')}")
#             st.caption(f"{row.get('subcategory') or row.get('category')} · {row.get('location')} · {row.get('department')}")
#             _stage_bar(row.get("stage", "Submitted"))
#             note = row.get("officer_note") or "No update from the officer yet."
#             st.write(note)
#             st.divider()

import streamlit as st

def citizen_screen():

    st.header("Citizen screen")