import uuid

import streamlit as st

from src.agents.intake import run_intake
from src.agents.policy import apply, decide
from src.databases.chats import my_chats, save_chat
from src.databases.grievances import (
    citizen_feedback,
    load_categories,
    load_departments,
    load_localities,
    my_grievances,
    save_grievance,
    upload_files,
)
from src.services.alerts import check_department
from src.services.memory import find_similar
from src.services.notify import message_for, send_alert
from src.services.ai import describe_file, speak, transcribe
from src.services.offline_queue import (
    enqueue_submission,
    list_pending_submissions,
    make_idempotency_key,
    retry_submission,
)
from src.services.performance import deadline, is_overdue
from src.services.security_guard import inspect_and_log
from src.services.policy_engine import (
    get_active_snapshot,
    get_case_answers,
    get_case_override,
    save_case_answers,
    validate_answers,
)
from src.services.tracing import langfuse, new_trace_id, public_link, step

CHAT_KEYS = ("chat", "chat_id", "sent_id", "draft", "trace_id", "files", "speech")


def reset_chat():
    for key in CHAT_KEYS:
        st.session_state.pop(key, None)


def remember(user: dict, grievance_id: int | None = None):
    """Save the open conversation. A failure here must not stop the chat."""
    try:
        save_chat(st.session_state.chat_id, user["id"], st.session_state.chat,
                  st.session_state.get("draft"), st.session_state.trace_id, grievance_id)
    except Exception as e:
        st.toast(f"Chat history was not saved: {e}")


def open_chat(saved: dict):
    reset_chat()
    st.session_state.pop("submitted", None)
    st.session_state.update(chat=saved["messages"], chat_id=saved["id"], trace_id=saved["trace_id"],
                            draft=saved["draft"], sent_id=saved["grievance_id"], files=[])


def handle_message(text: str, read_aloud: bool, user: dict):
    shown = st.session_state.get("draft")  # what the citizen has already seen
    st.session_state.chat.append({"role": "citizen", "text": text})
    try:
        draft = run_intake(
            st.session_state.chat, load_categories(), load_localities(), st.session_state.trace_id
        )
    except Exception as e:
        st.session_state.chat.pop()
        st.error(f"Could not process the message: {e}")
        return
    # Saying "yes" to the question counts as confirming the draft that was on screen
    if draft["confirmed"] and shown and shown["ready"]:
        submit(user, shown)
        return
    st.session_state.draft = draft
    st.session_state.chat.append({"role": "assistant", "text": draft["reply"]})
    remember(user)
    if read_aloud:
        st.session_state.speech = speak(draft["reply"], draft["language"])
        st.session_state.voice_failed = st.session_state.speech is None
    st.rerun()


def submit(user: dict, draft: dict):
    """Runs only when the citizen presses Confirm."""
    trace_id = st.session_state.trace_id
    try:
        # Case Memory (RAG): similar past cases, kept as supporting evidence only. It does not feed the policy rules.
        with step(trace_id, "case-memory-rag", "tool", input={"problem": draft["category"], "department": draft["department"]}) as s:
            cases = find_similar(draft["category"], draft["description"], draft["department_id"])
            s.update(output=[{"id": c["grievance_id"], "similarity": round(c["similarity"], 3),
                              "problem": c["subcategory"]} for c in cases])
        with step(trace_id, "policy-agent", "agent", input=draft) as s:
            snap = get_active_snapshot()
            verdict = decide(draft, load_categories(), policy_snapshot=snap)
            draft = apply(draft, verdict)
            s.update(output=verdict)
        with step(trace_id, "citizen-confirmed-submit", "tool", input=draft) as s:
            if st.session_state.get("simulate_offline"):
                idem_key = st.session_state.setdefault("pending_idem_key", make_idempotency_key())
                enqueue_submission(user["id"], draft, idempotency_key=idem_key)
                s.update(output={"queued_offline": True, "idempotency_key": idem_key})
                st.warning(f"Offline mode: submission kept pending (key `{idem_key}`). Use 'Reconnect & Retry' in the sidebar to submit once.")
                st.session_state.pop("pending_idem_key", None)
                return
            paths = upload_files(user["id"], st.session_state.files)
            number = save_grievance(user["id"], {**draft, "attachments": paths})
            s.update(output={"reference": f"GRV-{number:06d}", "status": draft["status"],
                             "decision": draft["decision"]})
            # Never publish traces of sensitive complaints
            if not draft["sensitive"]:
                langfuse().set_current_trace_as_public()
    except Exception as e:
        idem_key = st.session_state.setdefault("pending_idem_key", make_idempotency_key())
        enqueue_submission(user["id"], draft, idempotency_key=idem_key)
        st.error(f"Connection interrupted — submission kept pending (key `{idem_key}`): {e}")
        return
    # Real-world action: alert the demo officer (mentor) on WhatsApp
    with step(trace_id, "alert-notification", "tool") as s:
        sent, info = send_alert(message_for(number, draft), draft.get("department"))  # alert 1: this complaint (urgent if HIGH/CRITICAL)
        s.update(output={"accepted": sent, "info": info, "urgent": draft["urgency"] in ("HIGH", "CRITICAL")})
    # Alert 2: 3 or more different citizens, same problem and place. Sent once per cluster.
    with step(trace_id, "cluster-alert", "tool") as s:
        try:
            tried = check_department(draft["department_id"], draft["department"])
        except Exception as e:
            tried = [{"error": str(e)}]
        s.update(output={"clusters_tried": tried})
    if not sent:
        st.toast(f"WhatsApp alert not sent: {info}")
    langfuse().flush()
    # Extension 2: inspect raw complaint text as untrusted data; keep genuine complaint, block embedded orders
    raw_citizen_text = " ".join(m["text"] for m in st.session_state.chat if m.get("role") == "citizen")
    sec = inspect_and_log(raw_citizen_text, source="complaint", case_id=number)
    if sec["flagged"]:
        st.info(sec["banner"])
    st.session_state.chat.append(
        {"role": "assistant", "text": f"Complaint sent. Your Grievance ID is GRV-{number:06d}"}
    )
    remember(user, number)
    st.session_state.submitted = {
        "reference": f"GRV-{number:06d}",
        "alert": None if sent else info,
        "link": None if draft["sensitive"] else public_link(trace_id),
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
                s.update(output=text, metadata={"model": model, "main_model_error": error})
            parts.append(text)
        except Exception as e:
            st.error(f"Could not understand the recording: {e}")

    for f in value.files:
        data = f.getvalue()
        st.session_state.files.append({"name": f.name, "mime": f.type, "data": data})
        try:
            with step(trace_id, "read-attachment", "tool", input=f.name) as s:
                about = describe_file(data, f.type)
                s.update(output=about)
        except Exception:
            about = "could not be read automatically"
        parts.append(f"[Attached file: {about}]")

    return "\n".join(p for p in parts if p)


def _render_schema_field_input(fid: str, fdef: dict, current_val, key_prefix: str, skippable: bool = False):
    """Render one native Streamlit input matching fields.csv type/constraint.
    When skippable=True, landmark/text and enum (choice) questions may be left blank/skipped;
    skipped fields remain flagged as 'details still missing'."""
    prompt = fdef.get("prompt", fid)
    ftype = fdef.get("type", "text")
    key = f"{key_prefix}_{fid}"
    if ftype == "boolean":
        opts = ["Skip for now", "Yes", "No"] if skippable else ["Select...", "Yes", "No"]
        choice = st.selectbox(prompt, opts,
                              index=0 if current_val is None else (1 if current_val is True else 2),
                              key=key)
        return None if choice in ("Select...", "Skip for now") else (choice == "Yes")
    if ftype == "integer":
        lo, hi = fdef.get("parsed_constraint") or (1, 10000)
        init = int(current_val) if isinstance(current_val, int) and not isinstance(current_val, bool) and lo <= current_val <= hi else None
        val = st.number_input(f"{prompt} ({lo}–{hi})", min_value=int(lo), max_value=int(hi),
                              value=init, step=1, key=key, placeholder="Leave blank to skip" if skippable else None)
        return None if val is None else int(val)
    if ftype == "enum":
        choices = fdef.get("parsed_constraint") or []
        opts = (["Skip for now"] if skippable else ["Select..."]) + list(choices)
        idx = opts.index(current_val) if current_val in choices else 0
        picked = st.selectbox(f"{prompt}{' (optional to skip)' if skippable else ''}", opts, index=idx, key=key)
        return None if picked in ("Select...", "Skip for now") else picked
    label = f"{prompt}{' (optional to skip)' if skippable else ''}"
    return st.text_input(label, value=str(current_val or ""), key=key).strip()


def draft_card(user: dict, draft: dict):
    snap = get_active_snapshot()
    with st.container(border=True):
        st.subheader("Check your complaint")
        st.caption(f"Active policy: **{snap['version']}**" + (f" · Local rule applied for {draft['taluka']}" if draft.get("matched_local_rule") else ""))
        st.write(f"**Problem:** {draft['category']}")
        st.write(f"**Details:** {draft['description']}")
        st.write(f"**Location:** {draft['locality']}" + (f", {draft['taluka']}" if draft["taluka"] else "")
                 + (f", {draft['district']} district" if draft.get("district") else ""))
        st.write(f"**Duration:** {draft['duration'] or 'Not given'}")
        st.write(f"**Urgency:** {draft['urgency']}")
        st.write(f"**Department:** {draft['department']}" + (f" (SLA: {draft['effective_sla_days']} days)" if draft.get("effective_sla_days") else ""))
        if draft.get("evidence_mode"):
            st.caption(f"Resolution evidence mode: `{draft['evidence_mode']}`")

        # Ask ONLY for newly required missing/invalid fields from active fields.csv
        answers = dict(draft.get("answers_json") or {})
        req_fields = draft.get("required_fields") or []
        missing_f, invalid_f, _ = validate_answers(req_fields, snap["fields"], answers)
        need_fields = list(dict.fromkeys(missing_f + [i["field_id"] for i in invalid_f if i["field_id"] in snap["fields"]]))
        if need_fields:
            st.info(f"Policy {snap['version']} requires additional detail(s) before routing automatically:")
            for fid in need_fields:
                fdef = snap["fields"].get(fid)
                if fdef:
                    val = _render_schema_field_input(fid, fdef, answers.get(fid), "draft_fld")
                    if val is not None and val != "":
                        answers[fid] = val
            draft["answers_json"] = answers

        if st.session_state.files:
            st.write("**Attached:** " + ", ".join(f["name"] for f in st.session_state.files))
        st.caption("Say yes to send it, or tell me what to correct.")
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
        if done.get("alert"):
            st.warning(f"Saved, but the WhatsApp alert was not sent: {done['alert']}")
        if done["link"]:
            st.link_button("View AI trace", done["link"])

    if not st.session_state.chat:
        st.markdown(
            "<h3 style='text-align:center;margin-top:18vh'>What problem are you facing?</h3>"
            "<p style='text-align:center'>Type, speak or attach a photo. मराठी · हिंदी · English</p>",
            unsafe_allow_html=True,
        )

    for m in st.session_state.chat:
        with st.chat_message("user" if m["role"] == "citizen" else "assistant"):
            st.write(m["text"])

    speech = st.session_state.pop("speech", None)
    if speech:
        st.audio(speech, format="audio/mp3", autoplay=True)

    if read_aloud and st.session_state.get("voice_failed"):
        st.caption("Voice reply is not available. Check your internet and that edge-tts is installed.")

    # A chat that was already sent can be read, but not sent again
    if st.session_state.get("sent_id"):
        st.info("This complaint has been sent. Press New complaint to report another problem.")
        return

    draft = st.session_state.get("draft")
    if draft and draft["ready"]:
        draft_card(user, draft)

    # One box at the bottom with the + (upload) and mic icons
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
    """Sidebar tracker: Sent -> With department -> In progress -> Resolved"""
    st.divider()
    st.subheader("Status tracker")
    st.button("Refresh status", width="stretch")  # reloads from the database without logging out
    rows = my_grievances(user["id"])
    if not rows:
        st.caption("No complaints yet.")
        return

    categories = load_categories()
    snap = get_active_snapshot()
    departments = {number: name for name, number in load_departments().items()}
    for n, r in enumerate(rows):
        reached = {"Submitted": 2, "In Progress": 3, "Resolved": 4, "Closed": 4}[r["status"]]
        ov = get_case_override(r["id"]) if r["status"] in ("Submitted", "In Progress") else None
        department = (ov or {}).get("effective_department_name") or departments.get(r["department_id"], "department")
        with st.expander(f"GRV-{r['id']:06d} · {r['status']}", expanded=n == 0):
            st.caption(f"{r['complaint_text']} ({r['locality']})")
            st.progress(reached / 4)
            for number, name in enumerate(["Sent", f"With {department}", "In progress", "Resolved"], 1):
                st.write(f"{'✅' if number <= reached else '⚪'} {name}")
            if ov:
                st.caption(f"Policy **{ov['policy_version']}** · Original filing preserved ({r['created_at'][:10]})")
                if ov.get("original_department_id") and ov.get("effective_department_id") != ov.get("original_department_id"):
                    st.caption(f"Rerouted live: {ov['original_department_id']} → {ov['effective_department_id']} ({department})")
            if reached < 4:
                due_txt = ov["due_date"] if ov and ov.get("due_date") else f"{deadline(r, categories):%d %b %Y}"
                expected = f"Expected by {due_txt}"
                if is_overdue(r, categories):
                    st.warning(f"{expected}. Delayed.")
                else:
                    st.caption(expected)
            if r["status"] in ("Submitted", "In Progress") and ov:
                need = list(dict.fromkeys(
                    (ov.get("missing_fields") or [])
                    + [i["field_id"] for i in (ov.get("invalid_fields") or []) if i.get("field_id") in snap["fields"]]
                ))
                if need:
                    cur_ans = get_case_answers(r["id"])
                    st.warning("Details still missing: " + ", ".join(need) + " (case stays open, same ID & history)")
                    with st.form(f"followup_{r['id']}", border=True):
                        st.caption(f"Additional details requested by Policy {snap['version']} (landmark & choice questions may be skipped):")
                        collected = {}
                        for fid in need:
                            fdef = snap["fields"].get(fid)
                            if fdef:
                                val = _render_schema_field_input(fid, fdef, cur_ans.get(fid), f"fu_{r['id']}", skippable=True)
                                if val is not None and val != "":
                                    collected[fid] = val
                        c_save, c_skip = st.columns(2)
                        save_clicked = c_save.form_submit_button("Save details", width="stretch")
                        skip_clicked = c_skip.form_submit_button("Skip for now", width="stretch")
                        if save_clicked:
                            if collected:
                                # Validate strictly before saving (integer a..b, text non-empty, enum exact, boolean bool)
                                _, bad_f, _ = validate_answers(list(collected.keys()), snap["fields"], collected)
                                if bad_f:
                                    st.error("; ".join(f"{x['field_id']}: {x['reason']}" for x in bad_f))
                                else:
                                    save_case_answers(r["id"], collected, actor="citizen", case_row=r)
                                    st.success("Details saved under the same grievance ID.")
                                    st.rerun()
                            else:
                                st.info("Skipped — details remain marked as still missing. Your case stays open.")
                        elif skip_clicked:
                            st.info("Skipped — details remain marked as still missing. Your case stays open.")
            if r["resolution_text"]:
                st.info(r["resolution_text"])
            # Automatic or officer-resolved cases wait for the citizen's confirmation
            automatic = r["decision"] == "AUTO_RESOLVE" and r["status"] == "In Progress"
            if automatic or r["status"] == "Resolved":
                st.button("✅ Problem solved", key=f"yes_{r['id']}", width="stretch",
                          on_click=citizen_feedback, args=(r["id"], user["id"], True))
                st.button("❌ Not solved", key=f"no_{r['id']}", width="stretch",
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
    user = st.session_state["user"]

    # ChatGPT-style side menu
    with st.sidebar:
        st.write(f"**{user['full_name']}**")
        if st.button("New complaint", width="stretch"):
            reset_chat()
            st.session_state.pop("submitted", None)
        read_aloud = st.toggle("Read replies aloud", value=True)
        st.toggle("Simulate offline (queue for retry)", value=False, key="simulate_offline")
        pending_items = list_pending_submissions(user["id"])
        open_pend = [p for p in pending_items if p["status"] == "pending"]
        if open_pend:
            with st.expander(f"Pending offline ({len(open_pend)})", expanded=True):
                for item in open_pend:
                    st.caption(f"`{item['idempotency_key']}` · {item['payload'].get('category') or 'Draft'}")
                    if st.button("Reconnect & Retry", key=f"retry_{item['idempotency_key']}", width="stretch"):
                        res = retry_submission(item["idempotency_key"], save_grievance)
                        st.success(res["message"]) if res["success"] else st.error(res.get("reason", "Failed"))
                        st.rerun()
        if st.button("Logout", width="stretch"):
            reset_chat()
            for name in ("submitted", "user", "access_token", "refresh_token"):
                st.session_state.pop(name, None)
            st.rerun()

    chat_page(user, read_aloud)

    # Drawn after the chat so a newly sent complaint shows up immediately
    with st.sidebar:
        status_tracker(user)
        chat_history(user)