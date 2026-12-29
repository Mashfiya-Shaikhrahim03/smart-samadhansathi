"""Extension 7: Reopening & Escalating Missed Deadlines (with Simulated Clock).

Rules from the brief:
- A citizen dispute reopens the SAME grievance ID (never creates a new case).
- On a dispute OR a missed service deadline (SLA), advance ONE level:
    Level 0: Duty Officer
    Level 1: Supervisor (timer = supervisor_hours from active policy; default 24h)
    Level 2: Senior Officer (timer = senior_hours from active policy; default 12h)
    Level 2 missed -> flag `needs_human_intervention = True`
- Notify the new owner and set the next deadline.
- Preserve original age (`original_submitted_on`), evidence, previous deadlines, and reasons.
- Process each trigger ONCE (enforced by UNIQUE `trigger_key` in escalation_events).
"""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services.ext_store import append_case_history, get_conn, utc_now_iso

LEVEL_NAMES = {
    0: "Duty Officer",
    1: "Supervisor",
    2: "Senior Officer",
}


def _parse_dt(val: str) -> datetime:
    s = str(val)
    if len(s) == 10:
        s = f"{s}T23:59:59+00:00"
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _owner_for_level(department: str, level: int) -> str:
    return f"{department} - {LEVEL_NAMES.get(level, 'Senior Officer')}"


def list_escalation_events(case_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM escalation_events WHERE case_id = ? ORDER BY id ASC", (case_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM escalation_events ORDER BY id DESC LIMIT 100").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _apply_escalation(
    conn: sqlite3.Connection,
    case: dict,
    trigger_key: str,
    trigger_type: str,
    reason: str,
    event_time: datetime,
    reopen: bool = False,
) -> dict:
    # Ensure each trigger is processed ONCE
    exists = conn.execute(
        "SELECT id FROM escalation_events WHERE trigger_key = ?", (trigger_key,)
    ).fetchone()
    if exists:
        return {"processed": False, "duplicate_trigger": True,
                "message": f"Trigger '{trigger_key}' was already processed once. Skipped."}

    cur_level = int(case.get("escalation_level") or 0)
    from_owner = case.get("escalation_owner") or _owner_for_level(case["effective_department"], cur_level)
    old_deadline = case.get("escalation_deadline") or f"{case['due_date']}T23:59:59+00:00"

    sup_h = int(case.get("supervisor_hours") or 24)
    sen_h = int(case.get("senior_hours") or 12)

    if cur_level >= 2:
        # Senior officer already owns the case — flag for human intervention
        conn.execute(
            """
            INSERT INTO escalation_events
                (case_id, trigger_key, trigger_type, from_level, to_level, from_owner, to_owner,
                 old_deadline, new_deadline, reason, event_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (case["case_id"], trigger_key, trigger_type, cur_level, cur_level,
             from_owner, "District Human Intervention Board", old_deadline, old_deadline,
             reason, event_time.isoformat()),
        )
        conn.execute(
            "UPDATE ext_cases SET needs_human_intervention = 1, updated_at = ? WHERE case_id = ?",
            (event_time.isoformat(), case["case_id"]),
        )
        append_case_history(conn, case["case_id"], {
            "event": "FLAGGED: Senior deadline missed — Human Intervention required",
            "actor": "escalation-engine",
            "details": f"{reason}. Original submission date preserved: {case['original_submitted_on']}.",
        })
        return {
            "processed": True,
            "human_intervention": True,
            "level": cur_level,
            "new_owner": "District Human Intervention Board",
            "new_deadline": old_deadline,
            "message": f"{case['case_id']} exceeded Senior Officer SLA. Flagged for Human Intervention.",
        }

    new_level = cur_level + 1
    hours = sup_h if new_level == 1 else sen_h
    new_owner = _owner_for_level(case["effective_department"], new_level)
    new_deadline = (event_time + timedelta(hours=hours)).isoformat()

    conn.execute(
        """
        INSERT INTO escalation_events
            (case_id, trigger_key, trigger_type, from_level, to_level, from_owner, to_owner,
             old_deadline, new_deadline, reason, event_time)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (case["case_id"], trigger_key, trigger_type, cur_level, new_level,
         from_owner, new_owner, old_deadline, new_deadline, reason, event_time.isoformat()),
    )

    new_status = "Reopened" if reopen else case["status"]
    conn.execute(
        """
        UPDATE ext_cases
        SET status = ?, escalation_level = ?, escalation_owner = ?, escalation_deadline = ?,
            requires_human_review = 1, updated_at = ?
        WHERE case_id = ?
        """,
        (new_status, new_level, new_owner, new_deadline, event_time.isoformat(), case["case_id"]),
    )
    append_case_history(conn, case["case_id"], {
        "event": f"Escalated L{cur_level} -> L{new_level} ({trigger_type})",
        "actor": "escalation-engine",
        "details": (
            f"Owner: {from_owner} -> {new_owner}. "
            f"Timer: {hours}h (new deadline {new_deadline[:16]} UTC). "
            f"Original submitted_on preserved: {case['original_submitted_on']}. Reason: {reason}"
        ),
    })
    return {
        "processed": True,
        "human_intervention": False,
        "from_level": cur_level,
        "level": new_level,
        "new_owner": new_owner,
        "new_deadline": new_deadline,
        "hours_allowed": hours,
        "message": f"{case['case_id']} escalated to {new_owner} (new deadline +{hours}h: {new_deadline[:16]} UTC).",
    }


def dispute_resolution(
    case_id: str,
    dispute_reason: str = "Citizen disputes repair: problem persists on site.",
    now: datetime | None = None,
    trigger_id: str | None = None,
    db_path: Path | None = None,
) -> dict:
    """Reopen the SAME grievance ID upon citizen dispute and escalate one level."""
    event_time = now or datetime.now(timezone.utc)
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM ext_cases WHERE case_id = ?", (case_id,)).fetchone()
        if not row:
            return {"processed": False, "message": f"Case {case_id} not found."}
        case = dict(row)
        tkey = trigger_id or f"DISPUTE|{case_id}|{event_time.strftime('%Y%m%d%H')}"
        res = _apply_escalation(conn, case, tkey, "citizen_dispute", dispute_reason, event_time, reopen=True)
        conn.commit()
        return res
    finally:
        conn.close()


def check_sla_escalations(
    now: datetime | None = None,
    case_id: str | None = None,
    db_path: Path | None = None,
) -> list[dict]:
    """Advance any open/reopened case whose current escalation deadline has passed at `now`."""
    ref = now or datetime.now(timezone.utc)
    conn = get_conn(db_path)
    results = []
    try:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM ext_cases WHERE case_id = ? AND status IN ('Submitted', 'In Progress', 'Reopened')",
                (case_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM ext_cases WHERE status IN ('Submitted', 'In Progress', 'Reopened')"
            ).fetchall()

        for r in rows:
            case = dict(r)
            if case["needs_human_intervention"]:
                continue
            dl_str = case.get("escalation_deadline") or case.get("due_date")
            if not dl_str:
                continue
            dl = _parse_dt(dl_str)
            if ref > dl:
                level = int(case.get("escalation_level") or 0)
                tkey = f"SLA_MISS|{case['case_id']}|L{level}|{dl_str[:16]}"
                res = _apply_escalation(
                    conn,
                    case,
                    tkey,
                    "sla_missed",
                    f"Level {level} ({LEVEL_NAMES.get(level, 'Senior')}) missed deadline {dl_str[:16]} UTC at simulated clock {ref.isoformat()[:16]} UTC.",
                    ref,
                    reopen=False,
                )
                if res.get("processed"):
                    results.append({"case_id": case["case_id"], **res})
        conn.commit()
        return results
    finally:
        conn.close()
