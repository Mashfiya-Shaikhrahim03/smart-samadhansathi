"""Extension 7: Dispute reopening, tiered escalation (Duty -> Supervisor -> Senior),
simulated clock, and unified grievance timeline.

Persists in local SQLite sidecar (data/policy_runtime.db). Zero Supabase schema changes.
Original grievance ID, age, evidence, and previous deadlines are always preserved.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.services.policy_engine import (
    DEFAULT_DB_PATH,
    DEFAULT_ESCALATION_HOURS,
    _normalize_case_id,
    get_active_snapshot,
    redact_identity,
    resolve_effective_rule,
)

LEVEL_NAMES = {0: "Duty officer", 1: "Supervisor", 2: "Senior officer"}


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS clock_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            offset_seconds REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_escalations (
            case_id TEXT PRIMARY KEY,
            escalation_level INTEGER NOT NULL DEFAULT 0,
            owner_role TEXT NOT NULL DEFAULT 'Duty officer',
            department_name TEXT,
            original_submitted_at TEXT,
            current_deadline TEXT,
            previous_deadlines_json TEXT NOT NULL DEFAULT '[]',
            human_intervention INTEGER NOT NULL DEFAULT 0,
            dispute_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_timeline_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            trigger_key TEXT UNIQUE,
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT 'system',
            summary TEXT NOT NULL,
            details_json TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    if not conn.execute("SELECT id FROM clock_state WHERE id = 1").fetchone():
        conn.execute(
            "INSERT INTO clock_state (id, offset_seconds, updated_at) VALUES (1, 0, ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
        )
    conn.commit()
    return conn


# ---------------- Simulated Clock ----------------

def now_utc(db_path: Path | None = None) -> datetime:
    real = datetime.now(timezone.utc)
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT offset_seconds FROM clock_state WHERE id = 1").fetchone()
        offset = float(row["offset_seconds"]) if row else 0.0
        return real + timedelta(seconds=offset)
    finally:
        conn.close()


def advance_clock(hours: float, db_path: Path | None = None) -> datetime:
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE clock_state SET offset_seconds = offset_seconds + ?, updated_at = ? WHERE id = 1",
            (hours * 3600.0, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()
    return now_utc(db_path)


def reset_clock(db_path: Path | None = None) -> datetime:
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE clock_state SET offset_seconds = 0, updated_at = ? WHERE id = 1",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
        )
        conn.commit()
    finally:
        conn.close()
    return now_utc(db_path)


def clock_offset_hours(db_path: Path | None = None) -> float:
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT offset_seconds FROM clock_state WHERE id = 1").fetchone()
        return round((float(row["offset_seconds"]) if row else 0.0) / 3600.0, 2)
    finally:
        conn.close()


# ---------------- Unified Timeline ----------------

def log_timeline_event(
    case_id: int | str,
    event_type: str,
    summary: str,
    actor: str = "system",
    details: dict[str, Any] | None = None,
    trigger_key: str | None = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> bool:
    """Append event to unified grievance timeline. Returns False if trigger_key already processed."""
    cid = _normalize_case_id(case_id)
    ts = created_at or now_utc(db_path).isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            """INSERT OR IGNORE INTO case_timeline_events
               (case_id, trigger_key, event_type, actor, summary, details_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                cid,
                trigger_key,
                event_type,
                actor,
                redact_identity(summary),
                json.dumps(details or {}, ensure_ascii=False),
                ts,
            ),
        )
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def get_grievance_timeline(case_id: int | str, db_path: Path | None = None) -> list[dict[str, Any]]:
    """Unified chronological timeline merging escalation/dispute/injection/status events and policy history."""
    cid = _normalize_case_id(case_id)
    conn = _connect(db_path)
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT event_type, actor, summary, details_json, created_at, trigger_key FROM case_timeline_events WHERE case_id = ?",
            (cid,),
        ).fetchall()]
        # Merge policy_engine case_policy_history if table exists
        has_pol = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='case_policy_history'"
        ).fetchone()
        if has_pol:
            for r in conn.execute(
                "SELECT policy_version, event_type, summary, details_json, created_at FROM case_policy_history WHERE case_id = ?",
                (cid,),
            ).fetchall():
                rows.append({
                    "event_type": r["event_type"],
                    "actor": f"policy:{r['policy_version']}",
                    "summary": r["summary"],
                    "details_json": r["details_json"],
                    "created_at": r["created_at"],
                    "trigger_key": None,
                })
        rows.sort(key=lambda x: x.get("created_at") or "")
        return rows
    finally:
        conn.close()


# ---------------- Escalation Logic ----------------

def parse_escalation_hours(spec: str | None) -> tuple[int, int]:
    s = (spec or DEFAULT_ESCALATION_HOURS).strip()
    parts = s.split("|")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        sup, sen = int(parts[0]), int(parts[1])
        if sup > 0 and sen > 0:
            return sup, sen
    return 24, 12


def _parse_dt(val: str | None, fallback: datetime) -> datetime:
    if not val:
        return fallback
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return fallback


def get_escalation_state(case_id: int | str, db_path: Path | None = None) -> dict[str, Any] | None:
    cid = _normalize_case_id(case_id)
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM case_escalations WHERE case_id = ?", (cid,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["previous_deadlines"] = json.loads(d.pop("previous_deadlines_json") or "[]")
        d["human_intervention"] = bool(d["human_intervention"])
        return d
    finally:
        conn.close()


def _notify_safe(text: str, department: str | None, send_fn=None) -> tuple[bool, str]:
    if send_fn:
        return send_fn(text, department)
    try:
        from src.services.notify import send_alert
        return send_alert(text, department)
    except Exception as e:
        return False, str(e)[:120]


def _advance_level(
    case_id: int | str,
    trigger_type: str,
    trigger_key: str,
    reason: str,
    department_name: str,
    original_submitted_at: str,
    base_deadline: str | None,
    escalation_hours_spec: str | None,
    send_fn=None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    cid = _normalize_case_id(case_id)
    ts = now_utc(db_path)
    sup_h, sen_h = parse_escalation_hours(escalation_hours_spec)

    # Idempotency check on trigger_key
    conn = _connect(db_path)
    try:
        exists = conn.execute(
            "SELECT 1 FROM case_timeline_events WHERE trigger_key = ?", (trigger_key,)
        ).fetchone()
        if exists:
            state = get_escalation_state(cid, db_path)
            return {"processed": False, "reason": "Duplicate trigger ignored", "state": state}

        cur = conn.execute("SELECT * FROM case_escalations WHERE case_id = ?", (cid,)).fetchone()
        prev_level = int(cur["escalation_level"]) if cur else 0
        prev_deadlines = json.loads(cur["previous_deadlines_json"]) if cur else []
        dispute_count = int(cur["dispute_count"]) if cur else 0
        orig_ts = (cur["original_submitted_at"] if cur and cur["original_submitted_at"] else original_submitted_at)
        old_dl = (cur["current_deadline"] if cur and cur["current_deadline"] else base_deadline)

        if old_dl and old_dl not in prev_deadlines:
            prev_deadlines.append(old_dl)

        human_intervention = False
        if prev_level < 2:
            new_level = prev_level + 1
            hours = sup_h if new_level == 1 else sen_h
            new_dl = (ts + timedelta(hours=hours)).isoformat(timespec="seconds")
            owner_role = LEVEL_NAMES[new_level]
        else:
            new_level = 2
            owner_role = LEVEL_NAMES[2]
            new_dl = old_dl or ts.isoformat(timespec="seconds")
            human_intervention = True

        if trigger_type == "DISPUTE":
            dispute_count += 1

        conn.execute(
            """INSERT INTO case_escalations
               (case_id, escalation_level, owner_role, department_name, original_submitted_at,
                current_deadline, previous_deadlines_json, human_intervention, dispute_count, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(case_id) DO UPDATE SET
                   escalation_level = excluded.escalation_level,
                   owner_role = excluded.owner_role,
                   department_name = excluded.department_name,
                   current_deadline = excluded.current_deadline,
                   previous_deadlines_json = excluded.previous_deadlines_json,
                   human_intervention = excluded.human_intervention,
                   dispute_count = excluded.dispute_count,
                   updated_at = excluded.updated_at""",
            (
                cid,
                new_level,
                owner_role,
                department_name,
                orig_ts,
                new_dl,
                json.dumps(prev_deadlines),
                int(human_intervention),
                dispute_count,
                ts.isoformat(timespec="seconds"),
            ),
        )
        summary = (
            f"HUMAN INTERVENTION FLAGGED — {owner_role} missed deadline ({reason})"
            if human_intervention
            else f"{trigger_type}: {LEVEL_NAMES[prev_level]} -> {owner_role} | next deadline {new_dl} | {reason}"
        )
        conn.execute(
            """INSERT INTO case_timeline_events
               (case_id, trigger_key, event_type, actor, summary, details_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                cid,
                trigger_key,
                "human_intervention" if human_intervention else f"escalation_{trigger_type.lower()}",
                "citizen" if trigger_type == "DISPUTE" else "sla_clock",
                redact_identity(summary),
                json.dumps({
                    "from_level": prev_level,
                    "to_level": new_level,
                    "new_owner": f"{department_name} - {owner_role}",
                    "original_submitted_at": orig_ts,
                    "previous_deadlines": prev_deadlines,
                    "new_deadline": new_dl,
                    "escalation_hours": f"{sup_h}|{sen_h}",
                    "human_intervention": human_intervention,
                }, ensure_ascii=False),
                ts.isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    msg = (
        f"🚨 {summary}\nCase: {cid}\nDepartment: {department_name}\n"
        f"Original age preserved from: {orig_ts[:10]}"
    )
    notified, notify_info = _notify_safe(msg, department_name, send_fn=send_fn)
    return {
        "processed": True,
        "case_id": cid,
        "from_level": prev_level,
        "to_level": new_level,
        "owner_role": owner_role,
        "new_deadline": new_dl,
        "human_intervention": human_intervention,
        "notified": notified,
        "notify_info": notify_info,
        "state": get_escalation_state(cid, db_path),
    }


def handle_dispute(
    case_row: dict[str, Any],
    reason: str = "Citizen says the problem is not solved",
    categories: dict | None = None,
    send_fn=None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Reopen same grievance ID, keep age/evidence/deadlines, escalate one level once per dispute window."""
    cid = _normalize_case_id(case_row.get("case_id") or case_row.get("id") or "")
    snap = get_active_snapshot(db_path)
    rule = resolve_effective_rule(case_row.get("category_id"), case_row.get("taluka"), snap)
    ts = now_utc(db_path)
    orig = str(case_row.get("created_at") or ts.isoformat(timespec="seconds"))
    base_dl = (_parse_dt(orig, ts) + timedelta(days=rule["sla_days"])).isoformat(timespec="seconds")
    trigger_key = f"DISPUTE|{cid}|{ts.strftime('%Y%m%d%H')}"
    return _advance_level(
        case_id=cid,
        trigger_type="DISPUTE",
        trigger_key=trigger_key,
        reason=reason,
        department_name=rule.get("department_name") or str(case_row.get("department_id") or "Department"),
        original_submitted_at=orig,
        base_deadline=base_dl,
        escalation_hours_spec=rule.get("escalation_hours"),
        send_fn=send_fn,
        db_path=db_path,
    )


def check_sla_escalations(
    open_cases: list[dict[str, Any]],
    send_fn=None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Advance any open case whose current escalation/SLA deadline is missed under simulated clock."""
    ts = now_utc(db_path)
    snap = get_active_snapshot(db_path)
    actions: list[dict[str, Any]] = []
    for row in open_cases:
        if row.get("status") in ("Resolved", "Closed"):
            continue
        cid = _normalize_case_id(row.get("case_id") or row.get("id") or "")
        rule = resolve_effective_rule(row.get("category_id"), row.get("taluka"), snap)
        orig = str(row.get("created_at") or ts.isoformat(timespec="seconds"))
        esc = get_escalation_state(cid, db_path)
        cur_level = esc["escalation_level"] if esc else 0
        dl_iso = esc["current_deadline"] if esc and esc.get("current_deadline") else (
            _parse_dt(orig, ts) + timedelta(days=rule["sla_days"])
        ).isoformat(timespec="seconds")
        dl_dt = _parse_dt(dl_iso, ts)
        if ts >= dl_dt:
            if esc and esc.get("human_intervention"):
                continue
            trigger_key = f"SLA|{cid}|L{cur_level}|{dl_iso[:13]}"
            res = _advance_level(
                case_id=cid,
                trigger_type="SLA_MISSED",
                trigger_key=trigger_key,
                reason=f"{LEVEL_NAMES[cur_level]} deadline ({dl_iso[:16]}) missed",
                department_name=rule.get("department_name") or str(row.get("department_id") or "Department"),
                original_submitted_at=orig,
                base_deadline=dl_iso,
                escalation_hours_spec=rule.get("escalation_hours"),
                send_fn=send_fn,
                db_path=db_path,
            )
            if res.get("processed"):
                actions.append(res)
    return actions
