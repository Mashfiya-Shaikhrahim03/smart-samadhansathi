"""Extension 3: Department Dependencies & Hand-off Loop Prevention.

Features:
- Linked multi-department tasks under a single grievance ID with owner, deadline, status, and depends_on.
- Computes READY (can start now) vs BLOCKED (waiting on prerequisites) vs COMPLETED vs FROZEN.
- Tracks every department transfer with progress flag and reason.
- Detects unchanged ping-pong loops (e.g. A -> B -> A without progress), stops further transfers,
  and escalates responsibility to the Senior Officer (District Grievance Coordination Cell).
- Enforces that the parent grievance CANNOT be marked Resolved/Closed until all required tasks are Done.
"""
import json
import uuid
from datetime import date, timedelta
from pathlib import Path

from backend.services.ext_store import append_case_history, get_conn, utc_now_iso

SENIOR_OWNER = "District Grievance Coordination Cell - Senior Officer"


def _parse_task(row) -> dict:
    d = dict(row)
    d["depends_on"] = json.loads(d.pop("depends_on_json") or "[]")
    d["loop_frozen"] = bool(d["loop_frozen"])
    return d


def list_tasks(case_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM grievance_tasks WHERE case_id = ? ORDER BY task_id", (case_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM grievance_tasks ORDER BY case_id, task_id").fetchall()
        tasks = [_parse_task(r) for r in rows]
    finally:
        conn.close()

    by_id = {t["task_id"]: t for t in tasks}
    for t in tasks:
        if t["status"] == "Completed":
            t["readiness"] = "Completed"
            t["waiting_on"] = []
        elif t["loop_frozen"]:
            t["readiness"] = "Loop Stopped — Escalated"
            t["waiting_on"] = []
        else:
            blockers = [
                dep for dep in t["depends_on"]
                if dep in by_id and by_id[dep]["status"] != "Completed"
            ]
            if blockers:
                t["readiness"] = "Blocked"
                t["waiting_on"] = blockers
            else:
                t["readiness"] = "Ready to Start"
                t["waiting_on"] = []
    return tasks


def list_transfers(task_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if task_id:
            rows = conn.execute(
                "SELECT * FROM task_transfers WHERE task_id = ? ORDER BY id ASC", (task_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM task_transfers ORDER BY id DESC LIMIT 100").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_task(
    case_id: str,
    title: str,
    department_id: str,
    department_name: str,
    deadline: str | None = None,
    depends_on: list[str] | None = None,
    task_id: str | None = None,
    owner: str | None = None,
    db_path: Path | None = None,
) -> dict:
    tid = task_id or f"TSK-{uuid.uuid4().hex[:6].upper()}"
    due = deadline or (date.today() + timedelta(days=3)).isoformat()
    own = owner or f"{department_name} - Duty Officer (Demo)"
    deps = list(depends_on or [])
    now = utc_now_iso()
    conn = get_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO grievance_tasks
                (task_id, case_id, title, department_id, department_name, owner, status, deadline,
                 depends_on_json, notes, last_progress_at, loop_frozen, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?, '', ?, 0, ?, ?)
            """,
            (tid, case_id, title, department_id, department_name, own, due, json.dumps(deps), now, now, now),
        )
        append_case_history(conn, case_id, {
            "event": f"Linked task created: {tid}",
            "actor": "system",
            "details": f"{title} assigned to {department_name} (depends on: {deps or 'none'})",
        })
        conn.commit()
    finally:
        conn.close()
    return next(t for t in list_tasks(case_id, db_path) if t["task_id"] == tid)


def complete_task(task_id: str, actor: str = "officer", note: str = "Work completed",
                  db_path: Path | None = None) -> dict:
    """Complete a task ONLY if all its dependencies are already Completed."""
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM grievance_tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not row:
            return {"success": False, "message": f"Task {task_id} not found."}
        task = _parse_task(row)
        # Check dependencies
        for dep_id in task["depends_on"]:
            dep = conn.execute("SELECT status, title FROM grievance_tasks WHERE task_id = ?", (dep_id,)).fetchone()
            if dep and dep["status"] != "Completed":
                return {
                    "success": False,
                    "message": f"Cannot complete {task_id}: blocked until prerequisite '{dep_id} ({dep['title']})' is Completed.",
                }
        now = utc_now_iso()
        conn.execute(
            "UPDATE grievance_tasks SET status = 'Completed', notes = ?, last_progress_at = ?, "
            "loop_frozen = 0, updated_at = ? WHERE task_id = ?",
            (note, now, now, task_id),
        )
        append_case_history(conn, task["case_id"], {
            "event": f"Task completed: {task_id}",
            "actor": actor,
            "details": f"{task['title']} ({task['department_name']}): {note}",
        })
        conn.commit()
        return {"success": True, "message": f"Task {task_id} marked Completed. Downstream dependent tasks are now unblocked."}
    finally:
        conn.close()


def transfer_task(
    task_id: str,
    to_dept_id: str,
    to_dept_name: str,
    reason: str,
    progress_made: bool = False,
    db_path: Path | None = None,
) -> dict:
    """Transfer a task to another department.
    Detects unchanged ping-pong loop (A -> B -> A without progress), freezes transfers, and
    assigns accountability to SENIOR_OWNER."""
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM grievance_tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not row:
            return {"success": False, "loop_detected": False, "message": f"Task {task_id} not found."}
        task = _parse_task(row)
        if task["loop_frozen"]:
            return {
                "success": False,
                "loop_detected": True,
                "escalated_to": task["escalated_to"] or SENIOR_OWNER,
                "message": f"Transfers frozen on {task_id}. Responsibility rests with {task['escalated_to'] or SENIOR_OWNER}.",
            }
        if task["department_id"] == to_dept_id:
            return {"success": False, "loop_detected": False, "message": "Task is already assigned to that department."}

        from_label = f"{task['department_id']} ({task['department_name']})"
        to_label = f"{to_dept_id} ({to_dept_name})"
        now = utc_now_iso()

        # Check recent transfers since last progress for unchanged ping-pong (A -> B -> A)
        prior = conn.execute(
            "SELECT * FROM task_transfers WHERE task_id = ? ORDER BY id ASC", (task_id,)
        ).fetchall()
        since_progress = []
        for p in prior:
            if p["progress_made"]:
                since_progress = []
            else:
                since_progress.append(dict(p))

        visited_depts = set()
        for p in since_progress:
            visited_depts.add(p["from_dept"])
            visited_depts.add(p["to_dept"])

        loop_detected = (not progress_made) and (to_label in visited_depts) and len(since_progress) >= 1
        escalated_to = SENIOR_OWNER if loop_detected else None

        conn.execute(
            """
            INSERT INTO task_transfers
                (task_id, from_dept, to_dept, reason, progress_made, blocked_loop, escalated_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (task_id, from_label, to_label, reason or "Department hand-off", int(progress_made),
             int(loop_detected), escalated_to, now),
        )

        if loop_detected:
            # Stop the loop and escalate to Senior Officer instead of bouncing back!
            conn.execute(
                """
                UPDATE grievance_tasks
                SET loop_frozen = 1, escalated_to = ?, owner = ?, status = 'Escalated',
                    notes = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (SENIOR_OWNER, SENIOR_OWNER,
                 f"Hand-off loop stopped ({from_label} -> {to_label} repeated without progress). Escalated to senior officer.",
                 now, task_id),
            )
            append_case_history(conn, task["case_id"], {
                "event": f"Hand-off loop STOPPED on {task_id}",
                "actor": "system",
                "details": f"Unchanged loop detected: {from_label} -> {to_label}. Transfers frozen; assigned to {SENIOR_OWNER}.",
            })
            conn.commit()
            return {
                "success": False,
                "loop_detected": True,
                "escalated_to": SENIOR_OWNER,
                "message": f"LOOP DETECTED ({from_label} -> {to_label} without progress). "
                           f"Transfers stopped and responsibility escalated to {SENIOR_OWNER}.",
            }

        new_owner = f"{to_dept_name} - Duty Officer (Demo)"
        conn.execute(
            """
            UPDATE grievance_tasks
            SET department_id = ?, department_name = ?, owner = ?, status = 'In Progress',
                last_progress_at = CASE WHEN ? THEN ? ELSE last_progress_at END,
                notes = ?, updated_at = ?
            WHERE task_id = ?
            """,
            (to_dept_id, to_dept_name, new_owner, int(progress_made), now,
             f"Transferred from {from_label}: {reason}", now, task_id),
        )
        append_case_history(conn, task["case_id"], {
            "event": f"Task transferred: {task_id}",
            "actor": from_label,
            "details": f"{from_label} -> {to_label} (progress_made={progress_made}): {reason}",
        })
        conn.commit()
        return {
            "success": True,
            "loop_detected": False,
            "message": f"Task {task_id} transferred from {from_label} to {to_label}.",
        }
    finally:
        conn.close()


def can_close_grievance(case_id: str, db_path: Path | None = None) -> tuple[bool, list[str]]:
    """A grievance must stay open until ALL required tasks are Completed."""
    tasks = list_tasks(case_id, db_path)
    incomplete = [f"{t['task_id']} ({t['title']} — {t['status']})" for t in tasks if t["status"] != "Completed"]
    return (len(incomplete) == 0), incomplete


def reset_task_loop(task_id: str, owner: str = SENIOR_OWNER, note: str = "Senior officer resolved ownership",
                    db_path: Path | None = None):
    conn = get_conn(db_path)
    now = utc_now_iso()
    try:
        conn.execute(
            "UPDATE grievance_tasks SET loop_frozen = 0, owner = ?, status = 'In Progress', "
            "last_progress_at = ?, notes = ?, updated_at = ? WHERE task_id = ?",
            (owner, now, note, now, task_id),
        )
        conn.commit()
    finally:
        conn.close()
