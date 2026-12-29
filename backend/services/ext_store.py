"""Lightweight local SQLite state store for all 7 HackFusion 4.0 extensions.

Uses Python stdlib sqlite3 (zero extra dependencies), WAL mode for safe concurrent reads,
and idempotent schema creation. Mirror Postgres/Supabase DDL lives in sql/07_hackfusion_extensions.sql.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT / "backend" / "data" / "runtime" / "samadhan_extensions.db"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS policy_state (
            id              INTEGER PRIMARY KEY CHECK (id = 1),
            active_version  TEXT NOT NULL,
            snapshot_json   TEXT NOT NULL,
            checksum        TEXT NOT NULL,
            activated_at    TEXT NOT NULL,
            activated_by    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS policy_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            version         TEXT NOT NULL,
            action          TEXT NOT NULL,
            status          TEXT NOT NULL,
            actor           TEXT NOT NULL,
            checksum        TEXT,
            summary         TEXT NOT NULL,
            errors_json     TEXT NOT NULL DEFAULT '[]',
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ext_cases (
            case_id                 TEXT PRIMARY KEY,
            citizen_id              TEXT NOT NULL,
            citizen_label           TEXT NOT NULL DEFAULT 'Citizen (masked)',
            category_id             TEXT NOT NULL,
            subcategory             TEXT,
            taluka                  TEXT NOT NULL,
            locality                TEXT NOT NULL,
            district                TEXT NOT NULL DEFAULT 'Nanded',
            complaint_text          TEXT NOT NULL,
            original_submitted_on   TEXT NOT NULL,
            status                  TEXT NOT NULL,
            priority                TEXT NOT NULL DEFAULT 'HIGH',
            sensitive               INTEGER NOT NULL DEFAULT 0,
            identity_hiding         INTEGER NOT NULL DEFAULT 0,
            policy_version          TEXT NOT NULL DEFAULT 'V1',
            effective_department_id TEXT,
            effective_department    TEXT,
            effective_owner         TEXT,
            effective_sla_days      INTEGER,
            due_date                TEXT,
            requires_human_review   INTEGER NOT NULL DEFAULT 0,
            review_reason           TEXT,
            evidence_mode           TEXT NOT NULL DEFAULT 'standard',
            supervisor_hours        INTEGER NOT NULL DEFAULT 24,
            senior_hours            INTEGER NOT NULL DEFAULT 12,
            answers_json            TEXT NOT NULL DEFAULT '{}',
            missing_fields_json     TEXT NOT NULL DEFAULT '[]',
            invalid_fields_json     TEXT NOT NULL DEFAULT '[]',
            resolution_note         TEXT,
            officer_resolved_at     TEXT,
            escalation_level        INTEGER NOT NULL DEFAULT 0,
            escalation_owner        TEXT,
            escalation_deadline     TEXT,
            needs_human_intervention INTEGER NOT NULL DEFAULT 0,
            history_json            TEXT NOT NULL DEFAULT '[]',
            created_at              TEXT NOT NULL,
            updated_at              TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS security_events (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id         TEXT,
            source          TEXT NOT NULL,
            threat_type     TEXT NOT NULL,
            severity        TEXT NOT NULL,
            matched_rule    TEXT NOT NULL,
            action_taken    TEXT NOT NULL,
            masked_excerpt  TEXT NOT NULL,
            reason          TEXT NOT NULL,
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS grievance_tasks (
            task_id         TEXT PRIMARY KEY,
            case_id         TEXT NOT NULL,
            title           TEXT NOT NULL,
            department_id   TEXT NOT NULL,
            department_name TEXT NOT NULL,
            owner           TEXT NOT NULL,
            status          TEXT NOT NULL,
            deadline        TEXT NOT NULL,
            depends_on_json TEXT NOT NULL DEFAULT '[]',
            notes           TEXT DEFAULT '',
            last_progress_at TEXT,
            loop_frozen     INTEGER NOT NULL DEFAULT 0,
            escalated_to    TEXT,
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_transfers (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id         TEXT NOT NULL,
            from_dept       TEXT NOT NULL,
            to_dept         TEXT NOT NULL,
            reason          TEXT NOT NULL,
            progress_made   INTEGER NOT NULL DEFAULT 0,
            blocked_loop    INTEGER NOT NULL DEFAULT 0,
            escalated_to    TEXT,
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS field_verifications (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id         TEXT NOT NULL,
            before_label    TEXT NOT NULL,
            after_label     TEXT NOT NULL,
            before_hash     TEXT,
            after_hash      TEXT,
            distance        INTEGER,
            verdict         TEXT NOT NULL,
            findings_json   TEXT NOT NULL,
            requires_human  INTEGER NOT NULL DEFAULT 1,
            reviewer_status TEXT NOT NULL DEFAULT 'Pending Review',
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS submission_queue (
            idempotency_key TEXT PRIMARY KEY,
            citizen_id      TEXT NOT NULL,
            payload_json    TEXT NOT NULL,
            status          TEXT NOT NULL,
            attempts        INTEGER NOT NULL DEFAULT 0,
            last_error      TEXT,
            saved_case_id   TEXT,
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS draft_reports (
            draft_id        TEXT PRIMARY KEY,
            citizen_id      TEXT NOT NULL,
            title           TEXT NOT NULL,
            payload_json    TEXT NOT NULL,
            step_status     TEXT NOT NULL DEFAULT 'In Progress',
            last_reply_at   TEXT,
            reminders_sent  INTEGER NOT NULL DEFAULT 0,
            urgent_flagged  INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS citizen_reminders (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            target_id       TEXT NOT NULL,
            citizen_id      TEXT NOT NULL,
            channel         TEXT NOT NULL,
            message         TEXT NOT NULL,
            urgent_flag     INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS escalation_events (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id         TEXT NOT NULL,
            trigger_key     TEXT NOT NULL UNIQUE,
            trigger_type    TEXT NOT NULL,
            from_level      INTEGER NOT NULL,
            to_level        INTEGER NOT NULL,
            from_owner      TEXT NOT NULL,
            to_owner        TEXT NOT NULL,
            old_deadline    TEXT,
            new_deadline    TEXT,
            reason          TEXT NOT NULL,
            event_time      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS hotspot_reviews (
            hotspot_key     TEXT PRIMARY KEY,
            area            TEXT NOT NULL,
            pattern_type    TEXT NOT NULL,
            status          TEXT NOT NULL DEFAULT 'Proposed for Officer Review',
            note            TEXT DEFAULT '',
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_runs (
            run_id          TEXT PRIMARY KEY,
            case_id         TEXT,
            language        TEXT NOT NULL,
            outcome         TEXT NOT NULL,
            provider        TEXT NOT NULL,
            steps_json      TEXT NOT NULL,
            policy_json     TEXT NOT NULL,
            rag_json        TEXT NOT NULL,
            duplicates_json TEXT NOT NULL,
            total_ms        REAL NOT NULL,
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS work_orders (
            work_order_id   TEXT PRIMARY KEY,
            case_id         TEXT NOT NULL,
            department_id   TEXT NOT NULL,
            department_name TEXT NOT NULL,
            webhook_id      TEXT,
            status          TEXT NOT NULL,
            payload_json    TEXT NOT NULL,
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notification_outbox (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id         TEXT,
            channel         TEXT NOT NULL,
            recipient_role  TEXT NOT NULL,
            subject         TEXT NOT NULL,
            body_masked     TEXT NOT NULL,
            delivery_status TEXT NOT NULL,
            created_at      TEXT NOT NULL
        );
        """
    )
    conn.commit()


def append_case_history(conn: sqlite3.Connection, case_id: str, event: dict):
    row = conn.execute("SELECT history_json FROM ext_cases WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        return
    history = json.loads(row["history_json"] or "[]")
    history.append({"at": utc_now_iso(), **event})
    conn.execute(
        "UPDATE ext_cases SET history_json = ?, updated_at = ? WHERE case_id = ?",
        (json.dumps(history, ensure_ascii=False), utc_now_iso(), case_id),
    )
