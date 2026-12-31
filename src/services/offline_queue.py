"""Extension 5: Silent citizens (reminders, urgent human flag, silence never closes)
and poor-connectivity offline submission queue with strict idempotency keys.

Persists in local SQLite sidecar (data/policy_runtime.db). Zero Supabase schema changes.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from src.services.escalation import log_timeline_event, now_utc
from src.services.policy_engine import DEFAULT_DB_PATH, _normalize_case_id

MAX_REMINDERS = 3


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS offline_submissions (
            idempotency_key TEXT PRIMARY KEY,
            citizen_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            grievance_id TEXT,
            created_at TEXT NOT NULL,
            synced_at TEXT
        );
        CREATE TABLE IF NOT EXISTS citizen_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            reminder_no INTEGER NOT NULL,
            priority TEXT,
            urgent_flagged INTEGER NOT NULL DEFAULT 0,
            sent_at TEXT NOT NULL,
            UNIQUE(case_id, reminder_no)
        );
        """
    )
    conn.commit()
    return conn


# ---------------- Offline Idempotent Retry Queue ----------------

def make_idempotency_key() -> str:
    return f"OFF-{uuid.uuid4().hex[:12].upper()}"


def enqueue_submission(
    citizen_id: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Queue a submission while offline. Re-enqueueing the same key never creates a duplicate."""
    key = (idempotency_key or make_idempotency_key()).strip()
    ts = now_utc(db_path).isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            """INSERT OR IGNORE INTO offline_submissions
               (idempotency_key, citizen_id, payload_json, status, created_at)
               VALUES (?, ?, ?, 'pending', ?)""",
            (key, str(citizen_id), json.dumps(payload, ensure_ascii=False), ts),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM offline_submissions WHERE idempotency_key = ?", (key,)).fetchone()
        return {**dict(row), "created_new": cur.rowcount == 1}
    finally:
        conn.close()


def list_pending_submissions(citizen_id: str | None = None, db_path: Path | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        if citizen_id:
            rows = conn.execute(
                "SELECT * FROM offline_submissions WHERE citizen_id = ? ORDER BY created_at DESC",
                (str(citizen_id),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM offline_submissions ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            out.append(d)
        return out
    finally:
        conn.close()


def retry_submission(
    idempotency_key: str,
    submit_fn: Callable[[str, dict[str, Any]], int | str],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Submit a queued item at most once. Retries return the already-saved grievance reference."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM offline_submissions WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if not row:
            return {"success": False, "reason": "Idempotency key not found", "duplicate": False}
        if row["status"] == "synced" and row["grievance_id"]:
            return {
                "success": True,
                "duplicate": True,
                "idempotency_key": idempotency_key,
                "grievance_id": row["grievance_id"],
                "message": f"Already submitted as {row['grievance_id']} (duplicate prevented).",
            }
        payload = json.loads(row["payload_json"])
        saved_num = submit_fn(row["citizen_id"], payload)
        ref = _normalize_case_id(saved_num)
        ts = now_utc(db_path).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE offline_submissions SET status = 'synced', grievance_id = ?, synced_at = ? WHERE idempotency_key = ?",
            (ref, ts, idempotency_key),
        )
        conn.commit()
    finally:
        conn.close()
    log_timeline_event(
        case_id=ref,
        event_type="offline_retry_synced",
        actor="offline_queue",
        summary=f"Offline submission synced once via key {idempotency_key}",
        details={"idempotency_key": idempotency_key},
        trigger_key=f"SYNC|{idempotency_key}",
        db_path=db_path,
    )
    return {
        "success": True,
        "duplicate": False,
        "idempotency_key": idempotency_key,
        "grievance_id": ref,
        "message": f"Synced once as {ref}.",
    }


# ---------------- Silent Citizens (Reminders; Never Auto-Close) ----------------

def _parse_dt(val: str | None, fallback: datetime) -> datetime:
    if not val:
        return fallback
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return fallback


def reminder_interval_hours(priority: str | None) -> int:
    return 12 if str(priority or "").upper() in ("HIGH", "CRITICAL") else 48


def check_silent_citizens(
    cases: list[dict[str, Any]],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Send reminders after 48h (12h for HIGH/CRITICAL), max 3 per case.
    Urgent silent cases are flagged for human attention. Silence NEVER closes a case."""
    ts = now_utc(db_path)
    sent_actions: list[dict[str, Any]] = []
    conn = _connect(db_path)
    try:
        for row in cases:
            if row.get("status") == "Closed":
                continue
            # Check cases awaiting citizen reply or missing details / resolution confirmation
            cid = _normalize_case_id(row.get("case_id") or row.get("id") or "")
            prio = str(row.get("priority") or "MEDIUM").upper()
            interval_h = reminder_interval_hours(prio)
            is_urgent = prio in ("HIGH", "CRITICAL")
            base_ts = _parse_dt(row.get("last_reply_at") or row.get("updated_at") or row.get("created_at"), ts)

            existing = conn.execute(
                "SELECT MAX(reminder_no) AS mx, MAX(sent_at) AS last_sent FROM citizen_reminders WHERE case_id = ?",
                (cid,),
            ).fetchone()
            count = int(existing["mx"] or 0)
            if count >= MAX_REMINDERS:
                continue
            ref_dt = _parse_dt(existing["last_sent"], base_ts) if existing["last_sent"] else base_ts
            if (ts - ref_dt) < timedelta(hours=interval_h):
                continue

            next_no = count + 1
            urgent_flag = is_urgent and next_no >= 1
            conn.execute(
                """INSERT OR IGNORE INTO citizen_reminders
                   (case_id, reminder_no, priority, urgent_flagged, sent_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (cid, next_no, prio, int(urgent_flag), ts.isoformat(timespec="seconds")),
            )
            conn.commit()
            summary = (
                f"Reminder {next_no}/{MAX_REMINDERS} sent (no citizen reply after {interval_h}h; "
                f"case remains open — silence never closes)."
                + (" FLAGGED FOR HUMAN ATTENTION (urgent)." if urgent_flag else "")
            )
            log_timeline_event(
                case_id=cid,
                event_type="silent_citizen_reminder",
                actor="reminder_scheduler",
                summary=summary,
                details={"reminder_no": next_no, "interval_hours": interval_h, "urgent_flagged": urgent_flag},
                trigger_key=f"REM|{cid}|{next_no}",
                db_path=db_path,
            )
            sent_actions.append({
                "case_id": cid,
                "reminder_no": next_no,
                "priority": prio,
                "interval_hours": interval_h,
                "urgent_flagged": urgent_flag,
                "closed": False,
            })
        return sent_actions
    finally:
        conn.close()
