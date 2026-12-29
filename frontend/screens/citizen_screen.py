import uuid

import streamlit as st

from backend.agents.intake import run_intake
from backend.agents.policy import apply, decide
from backend.databases.chats import my_chats, save_chat
from backend.databases.grievances import (
    citizen_feedback,
    load_categories,
    load_departments,
    load_localities,
    my_grievances,
    remove_files,
    save_grievance,
    upload_files,
)
from backend.services.ai import describe_file, speak, transcribe
from backend.services.alerts import check_department
from backend.services.memory import find_similar, hide_contact
from backend.services.notify import message_for, send_alert
from backend.services.performance import deadline, is_overdue
from backend.services.policy_engine import get_active_snapshot
from backend.services.security_guard import sanitize_for_public_trace
from backend.services.tracing import langfuse, new_trace_id, step
from frontend.theme import inject_theme, render_gov_ribbon, render_page_banner

CHAT_KEYS = ("chat", "chat_id", "sent_id", "draft", "trace_id", "files", "speech", "submitting")


def reset_chat():
    for key in CHAT_KEYS:
        st.session_state.pop(key, None)


def remember(user: dict, grievance_id: int | None = None):
    """Save the open conversation. A failure here must not stop the chat."""
    try:
        save_chat(
            st.session_state.chat_id,
            user["id"],
            st.session_state.chat,
            st.session_state.get("draft"),
            st.session_state.trace_id,
            grievance_id,
        )
    except Exception as e:
        st.toast(f"Chat history was not saved: {e}")


def open_chat(saved: dict):
    reset_chat()
    st.session_state.pop("submitted", None)
    st.session_state.update(
        chat=saved["messages"],
        chat_id=saved["id"],
        trace_id=saved["trace_id"],
        draft=saved["draft"],
        sent_id=saved["grievance_id"],
        files=[],
    )


def handle_message(text: str, read_aloud: bool, user: dict):
    st.session_state.chat.append({"role": "citizen", "text": text})
    try:
        draft = run_intake(
            st.session_state.chat, load_categories(), load_localities(), st.session_state.trace_id
        )
    except Exception as e:
        st.session_state.chat.pop()
        st.error(f"Could not process the message: {e}")
        return
    # Deterministic confirmation gate: never auto-submit from LLM output alone
    st.session_state.draft = draft
    st.session_state.chat.append({"role": "assistant", "text": draft["reply"]})
    remember(user)
    if read_aloud:
        st.session_state.speech = speak(draft["reply"], draft["language"])
        st.session_state.voice_failed = st.session_state.speech is None
    st.rerun()


def submit(user: dict, draft: dict):
    """Runs only when the citizen explicitly clicks 'Send to officer'."""
    if st.session_state.get("submitting"):
        return
    st.session_state["submitting"] = True
    trace_id = st.session_state.trace_id
    paths = []
    try:
        protected = bool(draft.get("sensitive") or draft.get("identity_hiding"))
        with step(trace_id, "case-memory-rag", "tool", input={"problem": draft["category"], "department": draft["department"]}) as s:
            cases = find_similar(
                draft["category"],
                draft["description"],
                draft["department_id"],
                sensitive=protected,
            )
            s.update(output=[{"id": c["grievance_id"], "similarity": round(c["similarity"], 3), "problem": c["subcategory"]} for c in cases])

        with step(trace_id, "policy-agent", "agent", input={"category_id": draft["category_id"], "urgency": draft["urgency"], "security_flagged": draft.get("security_flagged", False)}) as s:
            verdict = decide(draft, load_categories())
            draft = apply(draft, verdict)
            s.update(output=verdict)

        with step(trace_id, "citizen-confirmed-submit", "tool", input={"category_id": draft["category_id"], "description": sanitize_for_public_trace(draft["description"], protected=protected)}) as s:
            paths = upload_files(user["id"], st.session_state.files)
            try:
                number = save_grievance(user["id"], {**draft, "attachments": paths})
            except Exception:
                remove_files(paths)
                raise
            s.update(output={"reference": f"GRV-{number:06d}", "status": draft["status"], "decision": draft["decision"]})
    except Exception as e:
        st.session_state["submitting"] = False
        st.error(f"Could not submit: {e}")
        return

    with step(trace_id, "alert-notification", "tool") as s:
        sent, info = send_alert(message_for(number, draft), department=draft.get("department"))
        s.update(output={"accepted": sent, "info": info, "urgent": draft["urgency"] in ("HIGH", "CRITICAL")})

    with step(trace_id, "cluster-alert", "tool") as s:
        try:
            tried = check_department(draft["department_id"], draft["department"])
        except Exception as e:
            tried = [{"error": str(e)}]
        s.update(output={"clusters_tried": tried})

    if not sent:
        st.toast(f"Alert not sent: {info}")
    langfuse().flush()
    st.session_state.chat.append({"role": "assistant", "text": f"Complaint sent. Your Grievance ID is GRV-{number:06d}"})
    remember(user, number)
    st.session_state.submitted = {
        "reference": f"GRV-{number:06d}",
        "alert": None if sent else info,
        "security_flagged": draft.get("security_flagged", False),
    }
    reset_chat()
    st.rerun()


def read_input(value) -> str:
    """Turn what was sent in the chat box (text, voice, files) into one message."""
    trace_id = st.session_state.trace_id
    parts = [value.text.strip()] if value.text else []

    if value.audio:
        try:
            with step(trace_id, "voice-to-text", "tool") as s:
                text, model, error = transcribe(value.audio.getvalue())
                s.update(output=hide_contact(text), metadata={"model": model, "main_model_error": error})
            parts.append(text)
        except Exception as e:
            st.error(f"Could not understand the recording: {e}")

    for f in value.files[:3]:
        data = f.getvalue()
        if len(st.session_state.files) < 5:
            st.session_state.files.append({"name": f.name, "mime": f.type, "data": data})
        try:
            with step(trace_id, "read-attachment", "tool", input=f.name) as s:
                about = describe_file(data, f.type)
                s.update(output=hide_contact(about))
        except Exception:
            about = "could not be read automatically"
        parts.append(f"[Attached file: {about}]")

    return "\n".join(p for p in parts if p)


def draft_card(user: dict, draft: dict):
    with st.container(border=True):
        st.subheader("Check your complaint")
        if draft.get("security_flagged"):
            st.warning("An unauthorized instruction (rule override / admin request / close request) was blocked and logged. Your genuine complaint proceeds normally.")
        st.write(f"**Problem:** {draft['category']}")
        st.write(f"**Details:** {draft['description']}")
        st.write(
            f"**Location:** {draft['locality']}"
            + (f", {draft['taluka']}" if draft["taluka"] else "")
            + (f", {draft['district']} district" if draft.get("district") else "")
        )
        st.write(f"**Duration:** {draft['duration'] or 'Not given'}")
        st.write(f"**Urgency:** {draft['urgency']}")
        st.write(f"**Department:** {draft['department']}")
        if st.session_state.files:
            st.write("**Attached:** " + ", ".join(f["name"] for f in st.session_state.files))
        st.caption("Please click 'Send to officer' to confirm, or tell me what to correct.")
        if st.button("Send to officer", type="primary"):
            submit(user, draft)


def chat_page(user: dict, read_aloud: bool):
    if "chat" not in st.session_state:
        st.session_state.chat = []
        st.session_state.chat_id = str(uuid.uuid4())
        st.session_state.files = []
        st.session_state.trace_id = new_trace_id()

    done = st.session_state.get("submitted")
    if done:
        st.success(f"Complaint sent. Your Grievance ID is {done['reference']}")
        if done.get("security_flagged"):
            st.warning("Blocked unauthorized instruction inside report text; genuine complaint was submitted safely.")
        if done.get("alert"):
            st.warning(f"Saved, but the alert was not sent: {done['alert']}")

    if not st.session_state.chat and not done:
        render_page_banner(
            "Citizen Grievance Assistant · नागरिक तक्रार सहाय्यक",
            "Describe your issue by text, voice, or photo in मराठी · हिंदी · తెలుగు · English. Nothing is filed until you press Confirm.",
        )

    for m in st.session_state.chat:
        with st.chat_message("user" if m["role"] == "citizen" else "assistant"):
            st.write(m["text"])

    speech = st.session_state.pop("speech", None)
    if speech:
        st.audio(speech, format="audio/mp3", autoplay=True)

    if read_aloud and st.session_state.get("voice_failed"):
        st.caption("Voice reply is not available. Check your internet and that edge-tts is installed.")

    if st.session_state.get("sent_id"):
        st.info("This complaint has been sent. Press New complaint to report another problem.")
        return

    draft = st.session_state.get("draft")
    if draft and draft["ready"]:
        draft_card(user, draft)

    value = st.chat_input(
        "Describe your problem",
        accept_file="multiple",
        file_type=["jpg", "jpeg", "png", "pdf"],
        accept_audio=True,
        max_upload_size=5,
    )
    if value:
        st.session_state.pop("submitted", None)
        text = read_input(value)
        if text:
            handle_message(text, read_aloud, user)


def status_tracker(user: dict):
    """Sidebar tracker (4 stages): Sent -> With department -> In progress -> Resolved"""
    st.divider()
    st.subheader("Status tracker")
    st.button("Refresh status", width="stretch")
    rows = my_grievances(user["id"])
    if not rows:
        st.caption("No complaints yet.")
        return

    categories = load_categories()
    departments = {number: name for name, number in load_departments().items()}
    for n, r in enumerate(rows):
        reached = {"Submitted": 2, "In Progress": 3, "Resolved": 4, "Closed": 4}.get(r["status"], 1)
        department = departments.get(r["department_id"], "department")
        with st.expander(f"GRV-{r['id']:06d} · {r['status']}", expanded=n == 0):
            st.caption(f"{hide_contact(r['complaint_text'])} ({r['locality']})")
            st.progress(reached / 4)
            for number, name in enumerate(["Sent", f"With {department}", "In progress", "Resolved"], 1):
                st.write(f"{'✅' if number <= reached else '⚪'} {name}")
            if reached < 4:
                expected = f"Expected by {deadline(r, categories):%d %b %Y}"
                if is_overdue(r, categories):
                    st.warning(f"{expected}. Delayed.")
                else:
                    st.caption(expected)
            if r["resolution_text"]:
                st.info(r["resolution_text"])
            automatic = r["decision"] == "AUTO_RESOLVE" and r["status"] == "In Progress"
            if automatic or r["status"] == "Resolved":
                st.button("✅ Problem solved", key=f"yes_{r['id']}", width="stretch",
                          on_click=citizen_feedback, args=(r["id"], user["id"], True))
                st.button("❌ Not solved (Dispute)", key=f"no_{r['id']}", width="stretch",
                          on_click=citizen_feedback, args=(r["id"], user["id"], False))


def chat_history(user: dict):
    st.divider()
    st.subheader("Chat history")
    try:
        chats = my_chats(user["id"])
    except Exception as e:
        st.caption(f"Could not load history: {e}")
        return
    if not chats:
        st.caption("No saved chats yet.")
    for saved in chats:
        mark = "✅" if saved["grievance_id"] else "✏️"
        st.button(f"{mark} {saved['title']}", key=f"chat_{saved['id']}", width="stretch",
                  on_click=open_chat, args=(saved,))


def citizen_screen():
    user = st.session_state.get("user")
    if not user:
        st.session_state["nav_target"] = "home"
        st.rerun()
        return

    inject_theme()
    render_gov_ribbon("GOVERNMENT OF MAHARASHTRA · CITIZEN GRIEVANCE PORTAL")

    active_ver = "V1"
    try:
        active_ver = get_active_snapshot()["version"]
    except Exception:
        pass

    with st.sidebar:
        st.write(f"**{user['full_name']}**")
        st.caption(f"Active policy: **{active_ver}**")
        if st.button("New complaint", width="stretch"):
            reset_chat()
            st.session_state.pop("submitted", None)
        if st.button("Extensions Lab (7 Modules)", width="stretch"):
            st.session_state["nav_target"] = "extensions"
            st.rerun()
        read_aloud = st.toggle("Read replies aloud", value=True)
        if st.button("Logout", width="stretch"):
            reset_chat()
            for name in ("submitted", "user", "access_token", "refresh_token", "voice_failed"):
                st.session_state.pop(name, None)
            st.rerun()

    chat_page(user, read_aloud)

    with st.sidebar:
        status_tracker(user)
        chat_history(user)
