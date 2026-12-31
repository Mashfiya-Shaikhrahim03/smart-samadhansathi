"""Extension 3: Multi-department linked tasks, dependencies, and hand-off loop breaker.

Persists in local SQLite sidecar (data/policy_runtime.db). Zero Supabase schema changes.
A grievance cannot be resolved/closed while any required linked task is incomplete.
Unchanged A -> B -> A transfers stop automatically and escalate to a senior officer.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from src.services.escalation import log_timeline_event, now_utc
from src.services.policy_engine import DEFAULT_DB_PATH, _normalize_case_id

SENIOR_ESCALATION_OWNER = "District Grievance Coordination Cell - Senior Officer"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS grievance_tasks (
            task_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            title TEXT NOT NULL,
            owner_dept_id TEXT NOT NULL,
            owner_dept_name TEXT NOT NULL,
            deadline TEXT,
            status TEXT NOT NULL DEFAULT 'Open',
            depends_on_json TEXT NOT NULL DEFAULT '[]',
            progress_note TEXT,
            escalated_to TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS task_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            from_dept TEXT NOT NULL,
            to_dept TEXT NOT NULL,
            progress_made INTEGER NOT NULL DEFAULT 0,
            blocked_loop INTEGER NOT NULL DEFAULT 0,
            escalated_to TEXT,
            reason TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def create_task(
    task_id: str,
    case_id: int | str,
    title: str,
    owner_dept_id: str,
    owner_dept_name: str,
    depends_on: list[str] | None = None,
    due_days: int = 2,
    db_path: Path | None = None,
) -> dict[str, Any]:
    cid = _normalize_case_id(case_id)
    ts = now_utc(db_path)
    dl = (ts + timedelta(days=due_days)).date().isoformat()
    deps = list(depends_on or [])
    conn = _connect(db_path)
    try:
        conn.execute(
            """INSERT OR IGNORE INTO grievance_tasks
               (task_id, case_id, title, owner_dept_id, owner_dept_name, deadline, status, depends_on_json, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'Open', ?, ?)""",
            (task_id, cid, title, owner_dept_id, owner_dept_name, dl, json.dumps(deps), ts.isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()
    return {"task_id": task_id, "case_id": cid, "title": title, "owner_dept_id": owner_dept_id, "owner_dept_name": owner_dept_name, "depends_on": deps, "deadline": dl}


def seed_burst_pipe_tasks(case_id: int | str = "GRV-HF-003", db_path: Path | None = None) -> list[dict[str, Any]]:
    """Idempotently seed the canonical burst-pipe example under one grievance ID."""
    cid = _normalize_case_id(case_id)
    create_task(f"TSK-WATER-{cid}", cid, "Repair burst water main", "D002", "Water Supply Department", depends_on=[], due_days=1, db_path=db_path)
    create_task(f"TSK-LIGHT-{cid}", cid, "Inspect damaged streetlight (parallel)", "D005", "Electricity Distribution Department", depends_on=[], due_days=2, db_path=db_path)
    create_task(f"TSK-ROAD-{cid}", cid, "Resurface damaged road (waits for Water)", "D001", "Public Works Department", depends_on=[f"TSK-WATER-{cid}"], due_days=3, db_path=db_path)
    return list_tasks(cid, db_path=db_path)


def list_tasks(case_id: int | str, db_path: Path | None = None) -> list[dict[str, Any]]:
    cid = _normalize_case_id(case_id)
    conn = _connect(db_path)
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM grievance_tasks WHERE case_id = ? ORDER BY rowid ASC", (cid,)
        ).fetchall()]
    finally:
        conn.close()
    status_map = {r["task_id"]: r["status"] for r in rows}
    for r in rows:
        deps = json.loads(r.pop("depends_on_json") or "[]")
        r["depends_on"] = deps
        waiting = [d for d in deps if status_map.get(d) != "Done"]
        r["waiting_on"] = waiting
        if r["status"] == "Done":
            r["readiness"] = "done"
        elif waiting:
            r["readiness"] = "blocked"
        else:
            r["readiness"] = "ready"
    return rows


def list_transfers(case_id: int | str | None = None, db_path: Path | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        if case_id is not None:
            cid = _normalize_case_id(case_id)
            rows = conn.execute("SELECT * FROM task_transfers WHERE case_id = ? ORDER BY id ASC", (cid,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM task_transfers ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def complete_task(task_id: str, note: str = "Completed and verified", db_path: Path | None = None) -> dict[str, Any]:
    ts = now_utc(db_path).isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM grievance_tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not row:
            return {"success": False, "message": f"Task {task_id} not found"}
        # Check dependencies first
        all_rows = conn.execute("SELECT task_id, status FROM grievance_tasks WHERE case_id = ?", (row["case_id"],)).fetchall()
        status_map = {r["task_id"]: r["status"] for r in all_rows}
        deps = json.loads(row["depends_on_json"] or "[]")
        waiting = [d for d in deps if status_map.get(d) != "Done"]
        if waiting:
            return {"success": False, "message": f"Cannot complete {task_id}; still waiting on {', '.join(waiting)}"}
        conn.execute(
            "UPDATE grievance_tasks SET status = 'Done', progress_note = ?, updated_at = ? WHERE task_id = ?",
            (note, ts, task_id),
        )
        conn.commit()
        cid = row["case_id"]
    finally:
        conn.close()
    log_timeline_event(
        case_id=cid,
        event_type="task_completed",
        actor=row["owner_dept_name"],
        summary=f"Completed linked task {task_id}: {row['title']} ({note})",
        trigger_key=f"TASKDONE|{task_id}",
        db_path=db_path,
    )
    return {"success": True, "task_id": task_id, "case_id": cid}


def can_close_grievance(case_id: int | str, db_path: Path | None = None) -> tuple[bool, list[str]]:
    """Return (True, []) if no open linked tasks remain; else (False, [incomplete task IDs])."""
    tasks = list_tasks(case_id, db_path=db_path)
    if not tasks:
        return True, []
    incomplete = [t["task_id"] for t in tasks if t["status"] != "Done"]
    return (len(incomplete) == 0), incomplete


def transfer_task(
    task_id: str,
    to_dept_id: str,
    to_dept_name: str,
    reason: str = "Department hand-off",
    progress_made: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Transfer a linked task. Stops unchanged A -> B -> A ping-pong loops and escalates."""
    ts = now_utc(db_path).isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        task = conn.execute("SELECT * FROM grievance_tasks WHERE task_id = ?", (task_id,)).fetchone()
        if not task:
            return {"success": False, "blocked_loop": False, "message": f"Task {task_id} not found"}
        if task["escalated_to"]:
            return {
                "success": False,
                "blocked_loop": True,
                "escalated_to": task["escalated_to"],
                "message": f"Transfers frozen — escalated to {task['escalated_to']}",
            }
        from_dept = task["owner_dept_name"]
        cid = task["case_id"]
        if from_dept == to_dept_name:
            return {"success": False, "blocked_loop": False, "message": "Task is already owned by that department."}

        # Detect unchanged A -> B -> A loop (returning to a department that already handed it off without progress)
        prior = conn.execute(
            "SELECT from_dept, to_dept, progress_made FROM task_transfers WHERE task_id = ? ORDER BY id ASC",
            (task_id,),
        ).fetchall()
        visited_without_progress = {r["from_dept"] for r in prior if not r["progress_made"]}
        is_loop = (not progress_made) and (to_dept_name in visited_without_progress)

        if is_loop:
            conn.execute(
                """INSERT INTO task_transfers
                   (task_id, case_id, from_dept, to_dept, progress_made, blocked_loop, escalated_to, reason, created_at)
                   VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?)""",
                (task_id, cid, from_dept, to_dept_name, SENIOR_ESCALATION_OWNER, reason, ts),
            )
            conn.execute(
                "UPDATE grievance_tasks SET escalated_to = ?, status = 'Escalated', updated_at = ? WHERE task_id = ?",
                (SENIOR_ESCALATION_OWNER, ts, task_id),
            )
            conn.commit()
            msg = f"Hand-off loop stopped ({from_dept} -> {to_dept_name} with no progress). Escalated to {SENIOR_ESCALATION_OWNER}."
            log_timeline_event(
                case_id=cid,
                event_type="task_loop_stopped",
                actor="loop_breaker",
                summary=msg,
                details={"task_id": task_id, "from_dept": from_dept, "to_dept": to_dept_name, "escalated_to": SENIOR_ESCALATION_OWNER},
                db_path=db_path,
            )
            return {"success": False, "blocked_loop": True, "escalated_to": SENIOR_ESCALATION_OWNER, "message": msg}

        conn.execute(
            """INSERT INTO task_transfers
               (task_id, case_id, from_dept, to_dept, progress_made, blocked_loop, reason, created_at)
               VALUES (?, ?, ?, ?, ?, 0, ?, ?)""",
            (task_id, cid, from_dept, to_dept_name, int(progress_made), reason, ts),
        )
        conn.execute(
            "UPDATE grievance_tasks SET owner_dept_id = ?, owner_dept_name = ?, updated_at = ? WHERE task_id = ?",
            (to_dept_id, to_dept_name, ts, task_id),
        )
        conn.commit()
    finally:
        conn.close()

    log_timeline_event(
        case_id=cid,
        event_type="task_transferred",
        actor=from_dept,
        summary=f"Transferred {task_id}: {from_dept} -> {to_dept_name} (progress={progress_made})",
        db_path=db_path,
    )
    return {"success": True, "blocked_loop": False, "message": f"Transferred {task_id} to {to_dept_name}"}
