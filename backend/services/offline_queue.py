"""Extension 5: Silent Citizens, Offline Drafts & Idempotent Submission Queue.

Guarantees:
- Unfinished reports can be saved and resumed later under the same draft ID.
- Poor connectivity / dropped connection keeps submission pending in submission_queue with an idempotency key.
- Reconnect & retry ALWAYS produces exactly ONE grievance and ONE reference number.
- Missing citizen replies trigger reminders and flag urgent cases for human attention.
- Silence NEVER counts as agreement that a problem is fixed (cases stay open / awaiting confirmation).
"""
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services.ext_store import append_case_history, get_conn, utc_now_iso
from backend.services.policy_engine import evaluate_case, get_active_snapshot
from backend.services.security_guard import inspect_and_log


def save_draft_report(citizen_id: str, title: str, payload: dict, draft_id: str | None = None,
                      last_reply_at: str | None = None, db_path: Path | None = None) -> dict:
    did = draft_id or f"DRF-{uuid.uuid4().hex[:6].upper()}"
    now = utc_now_iso()
    reply_ts = last_reply_at or now
    conn = get_conn(db_path)
    try:
        existing = conn.execute("SELECT draft_id FROM draft_reports WHERE draft_id = ?", (did,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE draft_reports SET title = ?, payload_json = ?, updated_at = ? WHERE draft_id = ?",
                (title, json.dumps(payload, ensure_ascii=False), now, did),
            )
        else:
            conn.execute(
                """
                INSERT INTO draft_reports
                    (draft_id, citizen_id, title, payload_json, step_status, last_reply_at,
                     reminders_sent, urgent_flagged, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'In Progress', ?, 0, 0, ?, ?)
                """,
                (did, citizen_id, title, json.dumps(payload, ensure_ascii=False), reply_ts, now, now),
            )
        conn.commit()
    finally:
        conn.close()
    return next(d for d in list_drafts(citizen_id, db_path) if d["draft_id"] == did)


def list_drafts(citizen_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if citizen_id:
            rows = conn.execute(
                "SELECT * FROM draft_reports WHERE citizen_id = ? ORDER BY updated_at DESC", (citizen_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM draft_reports ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            d["urgent_flagged"] = bool(d["urgent_flagged"])
            out.append(d)
        return out
    finally:
        conn.close()


def enqueue_submission(
    citizen_id: str,
    payload: dict,
    idempotency_key: str | None = None,
    simulate_offline: bool = False,
    db_path: Path | None = None,
) -> dict:
    """Queue a complaint submission with an idempotency key.
    If simulate_offline=True, it stays Pending Retry. Calling retry_queued() later creates ONE case."""
    key = idempotency_key or f"IDEMP-{uuid.uuid4().hex[:10].upper()}"
    now = utc_now_iso()
    conn = get_conn(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM submission_queue WHERE idempotency_key = ?", (key,)
        ).fetchone()
        if existing:
            # Already queued or saved — never create a duplicate!
            res = dict(existing)
            res["payload"] = json.loads(res.pop("payload_json") or "{}")
            return {
                "duplicate_prevented": True,
                "status": res["status"],
                "idempotency_key": key,
                "saved_case_id": res["saved_case_id"],
                "message": (
                    f"Idempotency guard: key {key} already produced {res['saved_case_id']}. No duplicate created."
                    if res["saved_case_id"]
                    else f"Idempotency guard: key {key} is already queued ({res['status']})."
                ),
            }
        conn.execute(
            """
            INSERT INTO submission_queue
                (idempotency_key, citizen_id, payload_json, status, attempts, last_error, saved_case_id, created_at, updated_at)
            VALUES (?, ?, ?, 'Pending Retry', 1, ?, NULL, ?, ?)
            """,
            (
                key,
                citizen_id,
                json.dumps(payload, ensure_ascii=False),
                "Simulated network drop during submission" if simulate_offline else None,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    if simulate_offline:
        return {
            "duplicate_prevented": False,
            "status": "Pending Retry",
            "idempotency_key": key,
            "saved_case_id": None,
            "message": f"Connection dropped — submission saved safely offline under key {key}. Reconnect and retry to submit once.",
        }
    return retry_submission(key, db_path=db_path)


def retry_submission(idempotency_key: str, db_path: Path | None = None) -> dict:
    """Retry a queued submission. Always produces at most ONE grievance and ONE reference number."""
    snapshot = get_active_snapshot(db_path)
    conn = get_conn(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM submission_queue WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if not row:
            return {"success": False, "message": f"Queue item {idempotency_key} not found."}
        item = dict(row)
        if item["saved_case_id"]:
            return {
                "success": True,
                "duplicate_prevented": True,
                "status": "Submitted",
                "idempotency_key": idempotency_key,
                "saved_case_id": item["saved_case_id"],
                "message": f"Already submitted once as {item['saved_case_id']}. Retry returned the existing reference ID.",
            }

        payload = json.loads(item["payload_json"] or "{}")
        now = utc_now_iso()
        submitted_on = payload.get("submitted_on") or now[:10]
        case_id = f"GRV-EXT-{idempotency_key[-6:]}"

        # Screen text for adversarial inputs (Ext 2 integration)
        guard = inspect_and_log(payload.get("complaint_text", ""), source="offline-retry", case_id=case_id, db_path=db_path)
        ev = evaluate_case(
            snapshot,
            payload.get("category_id", "C001"),
            payload.get("taluka", "Nanded"),
            submitted_on,
            payload.get("answers_json", "{}"),
        )
        sup_h, sen_h = ev["escalation_hours"]

        existing_case = conn.execute("SELECT case_id FROM ext_cases WHERE case_id = ?", (case_id,)).fetchone()
        if not existing_case:
            conn.execute(
                """
                INSERT INTO ext_cases (
                    case_id, citizen_id, citizen_label, category_id, subcategory, taluka, locality, district,
                    complaint_text, original_submitted_on, status, priority, sensitive, identity_hiding,
                    policy_version, effective_department_id, effective_department, effective_owner,
                    effective_sla_days, due_date, requires_human_review, review_reason, evidence_mode,
                    supervisor_hours, senior_hours, answers_json, missing_fields_json, invalid_fields_json,
                    escalation_level, escalation_owner, escalation_deadline, history_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Submitted', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    item["citizen_id"],
                    "Citizen (masked)",
                    payload.get("category_id", "C001"),
                    ev.get("subcategory"),
                    payload.get("taluka", "Nanded"),
                    payload.get("locality", "Nanded"),
                    payload.get("district", "Nanded"),
                    guard["masked_text"],
                    submitted_on,
                    payload.get("priority", "HIGH"),
                    int(ev["sensitive"]),
                    int(ev["identity_hiding"]),
                    snapshot["version"],
                    ev["effective_department_id"],
                    ev["effective_department"],
                    ev["effective_owner"],
                    ev["effective_sla_days"],
                    ev["due_date"],
                    int(ev["requires_human_review"]),
                    ev["review_reason"],
                    ev["evidence_mode"],
                    sup_h,
                    sen_h,
                    json.dumps(payload.get("answers_json", {}) if isinstance(payload.get("answers_json"), dict)
                               else json.loads(payload.get("answers_json") or "{}")),
                    json.dumps(ev["missing_fields"]),
                    json.dumps(ev["invalid_fields"]),
                    ev["effective_owner"],
                    ev["due_date"] + "T23:59:59+00:00",
                    json.dumps([{"at": now, "event": "Submitted via offline retry queue",
                                 "actor": "citizen", "details": f"Idempotency key: {idempotency_key}"}]),
                    now,
                    now,
                ),
            )

        conn.execute(
            "UPDATE submission_queue SET status = 'Submitted', attempts = attempts + 1, "
            "last_error = NULL, saved_case_id = ?, updated_at = ? WHERE idempotency_key = ?",
            (case_id, now, idempotency_key),
        )
        conn.commit()
        return {
            "success": True,
            "duplicate_prevented": False,
            "status": "Submitted",
            "idempotency_key": idempotency_key,
            "saved_case_id": case_id,
            "guard": guard,
            "message": f"Reconnected & submitted ONCE as {case_id} ({ev['effective_department']}).",
        }
    finally:
        conn.close()


def list_queue(db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute("SELECT * FROM submission_queue ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            out.append(d)
        return out
    finally:
        conn.close()


def check_silent_citizens(
    threshold_hours: int = 24,
    now: datetime | None = None,
    db_path: Path | None = None,
) -> list[dict]:
    """Send reminders for missing citizen replies and flag urgent cases for human attention.
    Silence NEVER marks a case Resolved or Closed."""
    ref = now or datetime.now(timezone.utc)
    actions = []
    conn = get_conn(db_path)
    try:
        drafts = conn.execute("SELECT * FROM draft_reports WHERE step_status = 'In Progress'").fetchall()
        for r in drafts:
            d = dict(r)
            payload = json.loads(d["payload_json"] or "{}")
            last_str = d["last_reply_at"] or d["updated_at"]
            last_dt = datetime.fromisoformat(str(last_str).replace("Z", "+00:00"))
            if not last_dt.tzinfo:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            if ref - last_dt >= timedelta(hours=threshold_hours):
                is_urgent = str(payload.get("priority", "")).upper() in ("HIGH", "CRITICAL")
                msg = (
                    f"Reminder: Your unfinished report '{d['title']}' ({d['draft_id']}) is saved. "
                    "Please reply with the missing details when ready. Your silence never closes this report."
                )
                conn.execute(
                    "INSERT INTO citizen_reminders (target_id, citizen_id, channel, message, urgent_flag, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (d["draft_id"], d["citizen_id"], payload.get("channel", "portal"), msg,
                     int(is_urgent), ref.isoformat()),
                )
                conn.execute(
                    "UPDATE draft_reports SET reminders_sent = reminders_sent + 1, urgent_flagged = ?, updated_at = ? "
                    "WHERE draft_id = ?",
                    (int(is_urgent or d["urgent_flagged"]), ref.isoformat(), d["draft_id"]),
                )
                actions.append({
                    "target_id": d["draft_id"],
                    "type": "draft",
                    "urgent_flagged": is_urgent,
                    "hours_silent": round((ref - last_dt).total_seconds() / 3600, 1),
                    "message": msg,
                })

        # Also check cases waiting on citizen confirmation — silence NEVER closes them!
        waiting = conn.execute(
            "SELECT * FROM ext_cases WHERE status IN ('Resolved', 'Submitted') AND missing_fields_json != '[]'"
        ).fetchall()
        for r in waiting:
            c = dict(r)
            last_dt = datetime.fromisoformat(str(c["updated_at"]).replace("Z", "+00:00"))
            if not last_dt.tzinfo:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            if ref - last_dt >= timedelta(hours=threshold_hours):
                is_urgent = c["priority"] in ("HIGH", "CRITICAL")
                msg = (
                    f"Reminder for {c['case_id']}: missing details {c['missing_fields_json']}. "
                    "Case stays OPEN — silence never counts as agreement that the problem is fixed."
                )
                conn.execute(
                    "INSERT INTO citizen_reminders (target_id, citizen_id, channel, message, urgent_flag, created_at) "
                    "VALUES (?, ?, 'portal', ?, ?, ?)",
                    (c["case_id"], c["citizen_id"], msg, int(is_urgent), ref.isoformat()),
                )
                append_case_history(conn, c["case_id"], {
                    "event": "Silent citizen reminder sent",
                    "actor": "system",
                    "details": f"Urgent flag={is_urgent}. Case kept OPEN (silence != agreement).",
                })
                actions.append({
                    "target_id": c["case_id"],
                    "type": "open_case",
                    "urgent_flagged": is_urgent,
                    "hours_silent": round((ref - last_dt).total_seconds() / 3600, 1),
                    "message": msg,
                })

        conn.commit()
        return actions
    finally:
        conn.close()


def list_reminders(limit: int = 40, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute("SELECT * FROM citizen_reminders ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
