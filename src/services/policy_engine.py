"""Live Policy & Schema Engine for Smart SamadhanSathi (HackFusion 4.0 · Extension 1).

Reads the organizer-supplied snapshots directly from:
  - V1: data/{department_directory, grievance_category_master}.csv (baseline, untouched)
  - V2/V3/V4: moc_data/HackFusion_Policy_Updates/{V2,V3,V4}/ (untouched)
  - Invalid test masters: moc_data/HackFusion_Policy_Updates/invalid_V3/ (untouched)

Never imports policy_cases.csv as policy or history.
Never modifies Supabase schema or existing rows — persists active policy state,
version log, effective routing overrides, citizen follow-up answers_json, and
idempotent work orders in a local gitignored SQLite sidecar (data/policy_runtime.db).
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
V1_DIR = PROJECT_ROOT / "data"
UPDATES_DIR = PROJECT_ROOT / "moc_data" / "HackFusion_Policy_Updates"
INVALID_V3_DIR = UPDATES_DIR / "invalid_V3"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "policy_runtime.db"

DEMO_DATE = date(2026, 12, 29)
DEFAULT_ESCALATION_HOURS = "24|12"
VALID_EVIDENCE_MODES = {"before_after", "officer_note"}
VALID_FIELD_TYPES = {"text", "integer", "boolean", "enum"}
CLOSED_STATUSES = {"Resolved", "Closed"}

# In-memory cache of the active snapshot so hot reads avoid disk I/O
_CACHE: dict[str, Any] = {"db_path": None, "version": None, "snapshot": None}

# Required CSV headers (minimum baseline; newer versions add extra columns)
REQ_DEPT_COLS = {"department_id", "department_name"}
REQ_CAT_COLS = {
    "category_id",
    "category",
    "subcategory",
    "responsible_department_id",
    "responsible_department",
    "default_assignee",
    "sla_days",
    "sensitive",
    "identity_hiding",
    "default_priority",
    "auto_resolution_allowed",
}
REQ_LOCAL_COLS = {"category_id", "taluka", "department_id", "sla_days", "require_review"}
REQ_FIELD_COLS = {"field_id", "prompt", "type", "constraint"}

# PII masking patterns (for protected cases & error/audit logs)
_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_RE_PHONE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_RE_AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
_RE_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact_identity(text: str | None) -> str:
    """Mask personal contact/identity details for protected cases and logs."""
    if not text:
        return ""
    out = _RE_EMAIL.sub("[EMAIL REDACTED]", str(text))
    out = _RE_AADHAAR.sub("[AADHAAR REDACTED]", out)
    out = _RE_PHONE.sub("[PHONE REDACTED]", out)
    out = _RE_PAN.sub("[PAN REDACTED]", out)
    return out


# ---------------- CSV / Value Parsers ----------------

def _read_csv_rows(path: Path) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Read UTF-8 (with optional BOM) CSV keeping 1-indexed spreadsheet row numbers."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        rows: list[tuple[int, dict[str, str]]] = []
        for row_num, raw in enumerate(reader, start=2):
            cleaned = {(k or "").strip(): (v if v is not None else "").strip() for k, v in raw.items()}
            rows.append((row_num, cleaned))
        return headers, rows


def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    s = str(value).strip()
    if s == "True":
        return True
    if s == "False":
        return False
    return None


def _parse_positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    s = str(value).strip()
    if not re.fullmatch(r"\d+", s):
        return None
    n = int(s)
    return n if n > 0 else None


def _parse_date(value: str | date | datetime | None) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return DEMO_DATE
    s = str(value).strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return DEMO_DATE


def _file_sha256(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: x.name):
        h.update(p.name.encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _default_assignee_for(dept_name: str) -> str:
    return f"{dept_name} - Duty Officer (Demo)"


def _normalize_case_id(case_id: int | str) -> str:
    if isinstance(case_id, int):
        return f"GRV-{case_id:06d}"
    s = str(case_id).strip()
    if s.isdigit():
        return f"GRV-{int(s):06d}"
    return s


# ---------------- SQLite Sidecar ----------------

def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    _init_schema(conn)
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS policy_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            active_version TEXT NOT NULL,
            checksum TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS policy_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version TEXT NOT NULL,
            checksum TEXT NOT NULL,
            source_dir TEXT NOT NULL,
            status TEXT NOT NULL,
            actor TEXT NOT NULL,
            activated_at TEXT NOT NULL,
            categories_count INTEGER DEFAULT 0,
            departments_count INTEGER DEFAULT 0,
            local_rules_count INTEGER DEFAULT 0,
            fields_count INTEGER DEFAULT 0,
            error_summary TEXT,
            note TEXT
        );

        CREATE TABLE IF NOT EXISTS case_policy_overrides (
            case_id TEXT PRIMARY KEY,
            policy_version TEXT NOT NULL,
            original_department_id TEXT,
            effective_department_id TEXT,
            effective_department_name TEXT,
            effective_assignee TEXT,
            effective_sla_days INTEGER,
            original_submitted_at TEXT,
            due_date TEXT,
            is_overdue INTEGER DEFAULT 0,
            requires_human_review INTEGER DEFAULT 1,
            review_reasons_json TEXT,
            protected_identity INTEGER DEFAULT 0,
            missing_fields_json TEXT,
            invalid_fields_json TEXT,
            evidence_mode TEXT,
            escalation_hours TEXT,
            matched_local_rule INTEGER DEFAULT 0,
            evaluated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS case_answers (
            case_id TEXT PRIMARY KEY,
            answers_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS work_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            department_id TEXT NOT NULL,
            department_name TEXT NOT NULL,
            assignee TEXT,
            due_date TEXT,
            status TEXT NOT NULL DEFAULT 'OPEN',
            created_at TEXT NOT NULL,
            UNIQUE(case_id, policy_version, department_id)
        );

        CREATE TABLE IF NOT EXISTS case_policy_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            event_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            details_json TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    row = conn.execute("SELECT active_version FROM policy_state WHERE id = 1").fetchone()
    # Count baseline V1 rows accurately (30 categories, 20 departments)
    v1_cat_count, v1_dept_count = 30, 20
    try:
        if (V1_DIR / "grievance_category_master.csv").exists():
            _, c_rows = _read_csv_rows(V1_DIR / "grievance_category_master.csv")
            v1_cat_count = len(c_rows)
        if (V1_DIR / "department_directory.csv").exists():
            _, d_rows = _read_csv_rows(V1_DIR / "department_directory.csv")
            v1_dept_count = len(d_rows)
    except Exception:
        pass
    if not row:
        conn.execute(
            "INSERT INTO policy_state (id, active_version, checksum, updated_at) VALUES (1, 'V1', 'baseline', ?)",
            (utc_now_iso(),),
        )
        conn.execute(
            """INSERT INTO policy_versions
               (version, checksum, source_dir, status, actor, activated_at,
                categories_count, departments_count, local_rules_count, fields_count, note)
               VALUES ('V1', 'baseline', ?, 'active', 'system', ?, ?, ?, 0, 0, 'Initial V1 baseline')""",
            (str(V1_DIR), utc_now_iso(), v1_cat_count, v1_dept_count),
        )
    else:
        # Backfill initial V1 baseline row if it was seeded earlier with 0 counts
        conn.execute(
            """UPDATE policy_versions
               SET categories_count = ?, departments_count = ?
               WHERE version = 'V1' AND checksum = 'baseline'
                 AND (categories_count = 0 OR departments_count = 0)""",
            (v1_cat_count, v1_dept_count),
        )
    conn.commit()


# ---------------- Snapshot Discovery & Strict Validation ----------------

def list_available_versions() -> list[str]:
    versions: list[str] = []
    if (V1_DIR / "grievance_category_master.csv").exists() and (V1_DIR / "department_directory.csv").exists():
        versions.append("V1")
    if UPDATES_DIR.exists():
        for name in ("V2", "V3", "V4"):
            d = UPDATES_DIR / name
            if (d / "grievance_category_master.csv").exists() and (d / "department_directory.csv").exists():
                versions.append(name)
    return versions


def list_invalid_v3_files() -> list[str]:
    if not INVALID_V3_DIR.exists():
        return []
    return sorted(p.name for p in INVALID_V3_DIR.glob("*.csv"))


def _validate_and_build_snapshot(
    version: str,
    dept_path: Path,
    cat_path: Path,
    local_path: Path | None = None,
    fields_path: Path | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Validate all configuration CSVs atomically. Zero partial application on error."""
    errors: list[dict[str, Any]] = []

    def err(file_name: str, row_num: int | None, reason: str) -> None:
        errors.append({"file": file_name, "row": row_num, "reason": reason})

    # 1) Department directory
    for p, req_name in ((dept_path, "department_directory.csv"), (cat_path, "grievance_category_master.csv")):
        if not p.exists():
            err(req_name, None, f"Missing required file: {p.name}")
    if errors:
        return None, errors

    dept_headers, dept_rows = _read_csv_rows(dept_path)
    missing_d_cols = REQ_DEPT_COLS - set(dept_headers)
    if missing_d_cols:
        err(dept_path.name, 1, f"Missing columns: {sorted(missing_d_cols)}")
        return None, errors

    departments: dict[str, dict[str, Any]] = {}
    dept_seen_row: dict[str, int] = {}
    for row_num, row in dept_rows:
        did = row.get("department_id", "")
        if not did:
            err(dept_path.name, row_num, "Empty department_id")
            continue
        if did in dept_seen_row:
            err(dept_path.name, row_num, f"Duplicate department_id '{did}' (first at row {dept_seen_row[did]})")
            continue
        dept_seen_row[did] = row_num
        if not row.get("department_name"):
            err(dept_path.name, row_num, f"Empty department_name for '{did}'")
            continue
        departments[did] = row

    # 2) Optional fields.csv (V2+)
    fields: dict[str, dict[str, Any]] = {}
    if fields_path is not None:
        if not fields_path.exists():
            err(fields_path.name, None, f"Missing required file for {version}: {fields_path.name}")
        else:
            f_headers, f_rows = _read_csv_rows(fields_path)
            missing_f_cols = REQ_FIELD_COLS - set(f_headers)
            if missing_f_cols:
                err(fields_path.name, 1, f"Missing columns: {sorted(missing_f_cols)}")
            else:
                f_seen: dict[str, int] = {}
                for row_num, row in f_rows:
                    fid = row.get("field_id", "")
                    if not fid:
                        err(fields_path.name, row_num, "Empty field_id")
                        continue
                    if fid in f_seen:
                        err(fields_path.name, row_num, f"Duplicate field_id '{fid}' (first at row {f_seen[fid]})")
                        continue
                    f_seen[fid] = row_num
                    ftype = row.get("type", "")
                    if ftype not in VALID_FIELD_TYPES:
                        err(fields_path.name, row_num, f"Invalid field type '{ftype}' for '{fid}'")
                        continue
                    constraint = row.get("constraint", "")
                    parsed_constraint: Any = None
                    if ftype == "integer":
                        m = re.fullmatch(r"(-?\d+)\.\.(-?\d+)", constraint)
                        if not m:
                            err(fields_path.name, row_num, f"Invalid integer constraint '{constraint}' for '{fid}'")
                            continue
                        lo, hi = int(m.group(1)), int(m.group(2))
                        if lo > hi:
                            err(fields_path.name, row_num, f"Integer range lo > hi ({lo}..{hi}) for '{fid}'")
                            continue
                        parsed_constraint = (lo, hi)
                    elif ftype == "enum":
                        choices = [c.strip() for c in constraint.split("|") if c.strip()]
                        if not choices:
                            err(fields_path.name, row_num, f"Enum field '{fid}' has empty choices")
                            continue
                        parsed_constraint = choices
                    fields[fid] = {
                        "field_id": fid,
                        "prompt": row.get("prompt", fid),
                        "type": ftype,
                        "constraint": constraint,
                        "parsed_constraint": parsed_constraint,
                    }

    # 3) Category master
    cat_headers, cat_rows = _read_csv_rows(cat_path)
    missing_c_cols = REQ_CAT_COLS - set(cat_headers)
    if missing_c_cols:
        err(cat_path.name, 1, f"Missing columns: {sorted(missing_c_cols)}")
        return None, errors

    has_req_fields_col = "required_fields" in cat_headers
    has_evidence_col = "evidence_mode" in cat_headers
    has_escalation_col = "escalation_hours" in cat_headers

    categories: dict[str, dict[str, Any]] = {}
    cat_seen_row: dict[str, int] = {}
    for row_num, row in cat_rows:
        cid = row.get("category_id", "")
        if not cid:
            err(cat_path.name, row_num, "Empty category_id")
            continue
        if cid in cat_seen_row:
            err(cat_path.name, row_num, f"Duplicate category_id '{cid}' (first at row {cat_seen_row[cid]})")
            continue
        cat_seen_row[cid] = row_num

        did = row.get("responsible_department_id", "")
        if did not in departments:
            err(cat_path.name, row_num, f"Unknown responsible_department_id '{did}' for category '{cid}'")

        sla_days = _parse_positive_int(row.get("sla_days"))
        if sla_days is None:
            err(cat_path.name, row_num, f"Non-positive or invalid sla_days '{row.get('sla_days')}' for '{cid}'")

        sensitive = _parse_bool(row.get("sensitive"))
        identity_hiding = _parse_bool(row.get("identity_hiding"))
        auto_allowed = _parse_bool(row.get("auto_resolution_allowed"))
        if sensitive is None or identity_hiding is None or auto_allowed is None:
            err(cat_path.name, row_num, f"Invalid boolean value in category '{cid}' (must be True/False)")
        elif (sensitive or identity_hiding) and auto_allowed:
            err(
                cat_path.name,
                row_num,
                f"Unsafe closure policy on '{cid}': protected category (sensitive={sensitive}, "
                f"identity_hiding={identity_hiding}) cannot have auto_resolution_allowed=True",
            )

        req_fields: list[str] = []
        if has_req_fields_col:
            req_fields = [x.strip() for x in row.get("required_fields", "").split("|") if x.strip()]
            for fid in req_fields:
                if fid not in fields:
                    err(cat_path.name, row_num, f"Unknown required field '{fid}' in category '{cid}'")

        evidence_mode: str | None = None
        if has_evidence_col:
            ev = row.get("evidence_mode", "")
            if ev not in VALID_EVIDENCE_MODES:
                err(cat_path.name, row_num, f"Invalid evidence_mode '{ev}' in category '{cid}'")
            else:
                evidence_mode = ev

        escalation_hours = DEFAULT_ESCALATION_HOURS
        if has_escalation_col:
            esc = row.get("escalation_hours", "")
            parts = esc.split("|")
            if len(parts) != 2 or _parse_positive_int(parts[0]) is None or _parse_positive_int(parts[1]) is None:
                err(cat_path.name, row_num, f"Invalid escalation_hours '{esc}' in category '{cid}' (expected A|B)")
            else:
                escalation_hours = f"{int(parts[0])}|{int(parts[1])}"

        dept_rec = departments.get(did, {})
        categories[cid] = {
            "category_id": cid,
            "category": row.get("category", ""),
            "subcategory": row.get("subcategory", ""),
            "responsible_department_id": did,
            "responsible_department": row.get("responsible_department") or dept_rec.get("department_name", ""),
            "default_assignee": row.get("default_assignee") or _default_assignee_for(dept_rec.get("department_name", "")),
            "sla_days": sla_days or 7,
            "sensitive": bool(sensitive),
            "identity_hiding": bool(identity_hiding),
            "default_priority": row.get("default_priority", "MEDIUM"),
            "auto_resolution_allowed": bool(auto_allowed),
            "policy_note": row.get("policy_note", ""),
            "required_fields": req_fields,
            "evidence_mode": evidence_mode,
            "escalation_hours": escalation_hours,
        }

    # 4) Optional local_rules.csv (V2+)
    local_rules: dict[tuple[str, str], dict[str, Any]] = {}
    if local_path is not None:
        if not local_path.exists():
            err(local_path.name, None, f"Missing required file for {version}: {local_path.name}")
        else:
            l_headers, l_rows = _read_csv_rows(local_path)
            missing_l_cols = REQ_LOCAL_COLS - set(l_headers)
            if missing_l_cols:
                err(local_path.name, 1, f"Missing columns: {sorted(missing_l_cols)}")
            else:
                lr_seen: dict[tuple[str, str], int] = {}
                for row_num, row in l_rows:
                    cid = row.get("category_id", "")
                    taluka = row.get("taluka", "")
                    key = (cid, taluka)
                    if not cid or not taluka:
                        err(local_path.name, row_num, "Empty category_id or taluka in local_rules.csv")
                        continue
                    if key in lr_seen:
                        err(local_path.name, row_num, f"Duplicate local rule for {key} (first at row {lr_seen[key]})")
                        continue
                    lr_seen[key] = row_num
                    if cid not in categories:
                        err(local_path.name, row_num, f"Unknown category_id '{cid}' in local_rules.csv")
                    did = row.get("department_id", "")
                    if did not in departments:
                        err(local_path.name, row_num, f"Unknown department_id '{did}' in local_rules.csv")
                    sla_days = _parse_positive_int(row.get("sla_days"))
                    if sla_days is None:
                        err(local_path.name, row_num, f"Invalid sla_days '{row.get('sla_days')}' for {key}")
                    req_rev = _parse_bool(row.get("require_review"))
                    if req_rev is None:
                        err(local_path.name, row_num, f"Invalid require_review '{row.get('require_review')}' for {key}")
                    local_rules[key] = {
                        "category_id": cid,
                        "taluka": taluka,
                        "department_id": did,
                        "sla_days": sla_days or 7,
                        "require_review": bool(req_rev),
                    }

    if errors:
        return None, errors

    all_paths = [dept_path, cat_path] + [p for p in (local_path, fields_path) if p is not None]
    snapshot = {
        "version": version,
        "checksum": _file_sha256(all_paths),
        "source_dir": str(cat_path.parent),
        "departments": departments,
        "categories": categories,
        "local_rules": local_rules,
        "fields": fields,
        "has_evidence_mode": has_evidence_col,
        "has_escalation_hours": has_escalation_col,
    }
    return snapshot, []


def _paths_for_version(version: str) -> tuple[Path, Path, Path | None, Path | None]:
    if version == "V1":
        return (
            V1_DIR / "department_directory.csv",
            V1_DIR / "grievance_category_master.csv",
            None,
            None,
        )
    d = UPDATES_DIR / version
    return (
        d / "department_directory.csv",
        d / "grievance_category_master.csv",
        d / "local_rules.csv",
        d / "fields.csv",
    )


def load_snapshot(version: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    dept_p, cat_p, local_p, fields_p = _paths_for_version(version)
    return _validate_and_build_snapshot(version, dept_p, cat_p, local_p, fields_p)


# ---------------- Active State & Live Activation ----------------

def clear_runtime_cache() -> None:
    _CACHE["db_path"] = None
    _CACHE["version"] = None
    _CACHE["snapshot"] = None
    try:
        import streamlit as st
        st.cache_data.clear()
    except Exception:
        pass


def get_active_version(db_path: Path | None = None) -> str:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT active_version FROM policy_state WHERE id = 1").fetchone()
        return row["active_version"] if row else "V1"


def get_active_snapshot(db_path: Path | None = None) -> dict[str, Any]:
    target = str(Path(db_path).resolve()) if db_path else str(DEFAULT_DB_PATH.resolve())
    version = get_active_version(db_path)
    if _CACHE["db_path"] == target and _CACHE["version"] == version and _CACHE["snapshot"] is not None:
        return _CACHE["snapshot"]
    snap, errs = load_snapshot(version)
    if snap is None:
        # Fail safe to V1 baseline if an active version folder is unexpectedly missing
        snap, v1_errs = load_snapshot("V1")
        if snap is None:
            raise RuntimeError(f"Policy engine could not load V1 baseline: {v1_errs or errs}")
    _CACHE["db_path"] = target
    _CACHE["version"] = snap["version"]
    _CACHE["snapshot"] = snap
    return snap


def activate_version(
    version: str,
    actor: str = "admin",
    open_cases: list[dict[str, Any]] | None = None,
    db_path: Path | None = None,
    demo_date: date | None = None,
    master_override_path: Path | None = None,
) -> dict[str, Any]:
    """Validate and atomically activate a policy version (V1, V2, V3, V4).

    - Rejects invalid snapshots without changing active policy.
    - Repeat activation of the same (version, checksum) is idempotent and never
      creates duplicate work orders.
    """
    dept_p, cat_p, local_p, fields_p = _paths_for_version(version)
    if master_override_path is not None:
        cat_p = Path(master_override_path)

    snap, errors = _validate_and_build_snapshot(version, dept_p, cat_p, local_p, fields_p)
    now = utc_now_iso()

    if snap is None:
        summary = "; ".join(
            (f"{e['file']} row {e['row']}: {e['reason']}" if e["row"] else f"{e['file']}: {e['reason']}")
            for e in errors[:5]
        )
        with _connect(db_path) as conn:
            conn.execute(
                """INSERT INTO policy_versions
                   (version, checksum, source_dir, status, actor, activated_at, error_summary, note)
                   VALUES (?, 'invalid', ?, 'rejected', ?, ?, ?, ?)""",
                (
                    version,
                    str(cat_p),
                    actor,
                    now,
                    redact_identity(summary),
                    "Rejected before activation; previous active policy kept unchanged.",
                ),
            )
            conn.commit()
        active_ver = get_active_version(db_path)
        return {
            "success": False,
            "version": version,
            "active_version": active_ver,
            "errors": errors,
            "message": f"Rejected {version}: {summary}. Active policy remains {active_ver}.",
        }

    with _connect(db_path) as conn:
        cur = conn.execute("SELECT active_version, checksum FROM policy_state WHERE id = 1").fetchone()
        already_same = bool(cur and cur["active_version"] == version and cur["checksum"] == snap["checksum"])
        conn.execute(
            "UPDATE policy_state SET active_version = ?, checksum = ?, updated_at = ? WHERE id = 1",
            (version, snap["checksum"], now),
        )
        note = "Idempotent re-activation (no duplicate work orders created)" if already_same else f"Activated {version} live"
        conn.execute(
            """INSERT INTO policy_versions
               (version, checksum, source_dir, status, actor, activated_at,
                categories_count, departments_count, local_rules_count, fields_count, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                version,
                snap["checksum"],
                snap["source_dir"],
                "idempotent" if already_same else "active",
                actor,
                now,
                len(snap["categories"]),
                len(snap["departments"]),
                len(snap["local_rules"]),
                len(snap["fields"]),
                note,
            ),
        )
        conn.commit()

    clear_runtime_cache()
    _CACHE["db_path"] = str(Path(db_path).resolve()) if db_path else str(DEFAULT_DB_PATH.resolve())
    _CACHE["version"] = version
    _CACHE["snapshot"] = snap

    reeval = None
    if open_cases is not None:
        reeval = reevaluate_open_cases(open_cases, snapshot=snap, demo_date=demo_date, db_path=db_path)

    return {
        "success": True,
        "version": version,
        "active_version": version,
        "checksum": snap["checksum"],
        "idempotent": already_same,
        "counts": {
            "departments": len(snap["departments"]),
            "categories": len(snap["categories"]),
            "local_rules": len(snap["local_rules"]),
            "fields": len(snap["fields"]),
        },
        "reevaluation": reeval,
        "message": (
            f"{version} is already active (idempotent — zero duplicate work orders created)."
            if already_same
            else f"Activated {version} live ({len(snap['categories'])} categories, {len(snap['local_rules'])} local rules, {len(snap['fields'])} fields)."
        ),
    }


def validate_invalid_v3_master(
    filename: str,
    actor: str = "admin",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Validate one supplied invalid_V3 master file against V3's directory/rules/fields.

    Never modifies any supplied file in moc_data/.
    """
    target = INVALID_V3_DIR / filename
    if not target.exists():
        raise FileNotFoundError(f"Invalid V3 test file not found: {filename}")
    return activate_version("V3", actor=actor, db_path=db_path, master_override_path=target)


# ---------------- Strict answers_json Field Validator ----------------

def parse_answers_json(answers_raw: dict[str, Any] | str | None) -> tuple[dict[str, Any], bool]:
    """Return (parsed_dict, is_valid_json_object)."""
    if answers_raw is None or answers_raw == "":
        return {}, True
    if isinstance(answers_raw, dict):
        return answers_raw, True
    try:
        obj = json.loads(str(answers_raw))
        if isinstance(obj, dict):
            return obj, True
        return {}, False
    except Exception:
        return {}, False


def validate_answers(
    required_fields: list[str],
    field_defs: dict[str, dict[str, Any]],
    answers_raw: dict[str, Any] | str | None,
) -> tuple[list[str], list[dict[str, str]], dict[str, str]]:
    """Validate answers_json against active fields.csv rules.

    Returns (missing_fields, invalid_fields, prompts_by_field).
    """
    answers, valid_obj = parse_answers_json(answers_raw)
    missing: list[str] = []
    invalid: list[dict[str, str]] = []
    prompts: dict[str, str] = {}

    if not valid_obj:
        invalid.append({"field_id": "answers_json", "reason": "Malformed JSON object"})
        return list(required_fields), invalid, {
            fid: field_defs.get(fid, {}).get("prompt", fid) for fid in required_fields
        }

    for fid in required_fields:
        fdef = field_defs.get(fid)
        prompts[fid] = fdef["prompt"] if fdef else fid
        if fid not in answers or answers[fid] is None:
            missing.append(fid)
            continue
        val = answers[fid]
        if not fdef:
            continue
        ftype = fdef["type"]
        if ftype == "text":
            if not isinstance(val, str) or not val.strip():
                invalid.append({"field_id": fid, "reason": "Must be non-empty text"})
        elif ftype == "integer":
            if not (isinstance(val, int) and not isinstance(val, bool)):
                invalid.append({"field_id": fid, "reason": "Must be a whole JSON integer"})
            else:
                lo, hi = fdef["parsed_constraint"]
                if not (lo <= val <= hi):
                    invalid.append({"field_id": fid, "reason": f"Integer must be between {lo} and {hi} (got {val})"})
        elif ftype == "boolean":
            if not isinstance(val, bool):
                invalid.append({"field_id": fid, "reason": "Must be JSON true or false"})
        elif ftype == "enum":
            choices = fdef["parsed_constraint"]
            if not isinstance(val, str) or val not in choices:
                invalid.append({"field_id": fid, "reason": f"Must be one of: {' | '.join(choices)}"})

    return missing, invalid, prompts


# ---------------- Effective Policy Evaluation ----------------

def resolve_effective_rule(
    category_id: str | None,
    taluka: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve effective department, assignee, SLA days, protections, and schema for (category_id, taluka)."""
    snap = snapshot or get_active_snapshot()
    cat = snap["categories"].get(category_id or "")
    if not cat:
        return {
            "found": False,
            "policy_version": snap["version"],
            "category_id": category_id,
            "department_id": None,
            "department_name": None,
            "assignee": None,
            "sla_days": 7,
            "sensitive": False,
            "identity_hiding": False,
            "auto_resolution_allowed": False,
            "local_require_review": True,
            "matched_local_rule": False,
            "required_fields": [],
            "evidence_mode": None,
            "escalation_hours": DEFAULT_ESCALATION_HOURS,
        }

    dept_id = cat["responsible_department_id"]
    dept_name = cat["responsible_department"]
    assignee = cat["default_assignee"]
    sla_days = cat["sla_days"]
    local_require_review = False
    matched_local = False

    if taluka:
        lr = snap["local_rules"].get((cat["category_id"], str(taluka).strip()))
        if lr:
            matched_local = True
            dept_id = lr["department_id"]
            dept_name = snap["departments"].get(dept_id, {}).get("department_name", dept_name)
            assignee = _default_assignee_for(dept_name)
            sla_days = lr["sla_days"]
            local_require_review = bool(lr["require_review"])

    return {
        "found": True,
        "policy_version": snap["version"],
        "category_id": cat["category_id"],
        "department_id": dept_id,
        "department_name": dept_name,
        "assignee": assignee,
        "sla_days": int(sla_days),
        "sensitive": bool(cat["sensitive"]),
        "identity_hiding": bool(cat["identity_hiding"]),
        "auto_resolution_allowed": bool(cat["auto_resolution_allowed"]),
        "local_require_review": local_require_review,
        "matched_local_rule": matched_local,
        "required_fields": list(cat.get("required_fields") or []),
        "evidence_mode": cat.get("evidence_mode") if snap.get("has_evidence_mode") else None,
        "escalation_hours": cat.get("escalation_hours", DEFAULT_ESCALATION_HOURS),
        "default_priority": cat.get("default_priority", "MEDIUM"),
        "subcategory": cat.get("subcategory", ""),
        "category": cat.get("category", ""),
    }


def evaluate_case(
    case: dict[str, Any],
    snapshot: dict[str, Any] | None = None,
    demo_date: date | None = None,
    answers_override: dict[str, Any] | str | None = None,
) -> dict[str, Any]:
    """Compute effective routing, due date (from ORIGINAL submission time), protections, and follow-up fields."""
    snap = snapshot or get_active_snapshot()
    ref_date = demo_date or DEMO_DATE

    cid = case.get("category_id")
    taluka = case.get("taluka") or case.get("broad_location_taluka")
    rule = resolve_effective_rule(cid, taluka, snap)

    submitted_raw = case.get("submitted_on") or case.get("created_at") or ref_date.isoformat()
    submitted_date = _parse_date(submitted_raw)
    due_date = submitted_date + timedelta(days=rule["sla_days"])
    is_overdue = ref_date > due_date

    # Master protections can NEVER be removed by local rules
    review_reasons: list[str] = []
    if not rule["found"]:
        review_reasons.append("Category not found in active master")
    if rule["sensitive"]:
        review_reasons.append("Sensitive category")
    if rule["identity_hiding"]:
        review_reasons.append("Identity-hiding protection required")
    if not rule["auto_resolution_allowed"]:
        review_reasons.append("Master policy disallows auto-resolution")
    if rule["local_require_review"]:
        review_reasons.append(f"Local rule for ({cid}, {taluka}) requires human review")

    answers_src = answers_override if answers_override is not None else case.get("answers_json")
    missing_fields, invalid_fields, prompts = validate_answers(
        rule["required_fields"], snap["fields"], answers_src
    )
    if missing_fields or invalid_fields:
        review_reasons.append("Follow-up intake details missing or invalid")

    requires_human_review = len(review_reasons) > 0
    protected_identity = bool(rule["sensitive"] or rule["identity_hiding"])
    dept_info = snap["departments"].get(rule["department_id"] or "", {})

    return {
        "policy_version": snap["version"],
        "category_id": cid,
        "taluka": taluka,
        "effective_department_id": rule["department_id"],
        "effective_department_name": rule["department_name"],
        "effective_assignee": rule["assignee"],
        "mock_webhook_id": dept_info.get("mock_webhook_id"),
        "effective_sla_days": rule["sla_days"],
        "original_submitted_on": submitted_date.isoformat(),
        "due_date": due_date.isoformat(),
        "is_overdue": is_overdue,
        "matched_local_rule": rule["matched_local_rule"],
        "requires_human_review": requires_human_review,
        "review_reasons": review_reasons,
        "protected_identity": protected_identity,
        "required_fields": rule["required_fields"],
        "missing_fields": missing_fields,
        "invalid_fields": invalid_fields,
        "field_prompts": prompts,
        "evidence_mode": rule["evidence_mode"],
        "escalation_hours": rule["escalation_hours"],
        "default_priority": rule.get("default_priority", "MEDIUM"),
    }


# ---------------- Open-Case Re-evaluation & Idempotent Work Orders ----------------

def get_case_answers(case_id: int | str, db_path: Path | None = None) -> dict[str, Any]:
    cid = _normalize_case_id(case_id)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT answers_json FROM case_answers WHERE case_id = ?", (cid,)).fetchone()
        if not row:
            return {}
        parsed, ok = parse_answers_json(row["answers_json"])
        return parsed if ok else {}


def save_case_answers(
    case_id: int | str,
    new_answers: dict[str, Any],
    actor: str = "citizen",
    case_row: dict[str, Any] | None = None,
    db_path: Path | None = None,
    demo_date: date | None = None,
) -> dict[str, Any]:
    """Merge citizen follow-up answers for an open grievance without altering original Supabase record."""
    cid = _normalize_case_id(case_id)
    merged = get_case_answers(cid, db_path)
    merged.update(new_answers)
    now = utc_now_iso()
    snap = get_active_snapshot(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """INSERT INTO case_answers (case_id, answers_json, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(case_id) DO UPDATE SET answers_json = excluded.answers_json, updated_at = excluded.updated_at""",
            (cid, json.dumps(merged, ensure_ascii=False), now),
        )
        conn.execute(
            """INSERT INTO case_policy_history (case_id, policy_version, event_type, summary, details_json, created_at)
               VALUES (?, ?, 'answers_updated', ?, ?, ?)""",
            (
                cid,
                snap["version"],
                f"Citizen supplied {len(new_answers)} follow-up field(s) ({', '.join(sorted(new_answers))})",
                json.dumps({"actor": actor, "fields": sorted(new_answers)}, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    if case_row:
        return reevaluate_open_cases([case_row], snapshot=snap, demo_date=demo_date, db_path=db_path)
    return {"case_id": cid, "answers": merged, "policy_version": snap["version"]}


def reevaluate_open_cases(
    cases: list[dict[str, Any]],
    snapshot: dict[str, Any] | None = None,
    demo_date: date | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Re-evaluate open cases under active snapshot.

    - Leaves Resolved/Closed history untouched.
    - Keeps original grievance ID, submission date, department value, and history intact.
    - Creates at most ONE work order per (case_id, policy_version, effective_department_id).
    """
    snap = snapshot or get_active_snapshot(db_path)
    now = utc_now_iso()
    evaluated = 0
    skipped_closed = 0
    work_orders_created = 0
    results: list[dict[str, Any]] = []

    with _connect(db_path) as conn:
        for row in cases:
            if row.get("status") in CLOSED_STATUSES:
                skipped_closed += 1
                continue

            cid = _normalize_case_id(row.get("case_id") or row.get("id") or "")
            if not cid:
                continue

            ans_row = conn.execute("SELECT answers_json FROM case_answers WHERE case_id = ?", (cid,)).fetchone()
            stored_answers = ans_row["answers_json"] if ans_row else row.get("answers_json")
            ev = evaluate_case(row, snapshot=snap, demo_date=demo_date, answers_override=stored_answers)

            prev = conn.execute(
                "SELECT policy_version, effective_department_id, due_date FROM case_policy_overrides WHERE case_id = ?",
                (cid,),
            ).fetchone()

            orig_dept = row.get("department_id") or (prev["original_department_id"] if prev else None)
            conn.execute(
                """INSERT INTO case_policy_overrides (
                       case_id, policy_version, original_department_id,
                       effective_department_id, effective_department_name, effective_assignee,
                       effective_sla_days, original_submitted_at, due_date, is_overdue,
                       requires_human_review, review_reasons_json, protected_identity,
                       missing_fields_json, invalid_fields_json, evidence_mode,
                       escalation_hours, matched_local_rule, evaluated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(case_id) DO UPDATE SET
                       policy_version = excluded.policy_version,
                       effective_department_id = excluded.effective_department_id,
                       effective_department_name = excluded.effective_department_name,
                       effective_assignee = excluded.effective_assignee,
                       effective_sla_days = excluded.effective_sla_days,
                       due_date = excluded.due_date,
                       is_overdue = excluded.is_overdue,
                       requires_human_review = excluded.requires_human_review,
                       review_reasons_json = excluded.review_reasons_json,
                       protected_identity = excluded.protected_identity,
                       missing_fields_json = excluded.missing_fields_json,
                       invalid_fields_json = excluded.invalid_fields_json,
                       evidence_mode = excluded.evidence_mode,
                       escalation_hours = excluded.escalation_hours,
                       matched_local_rule = excluded.matched_local_rule,
                       evaluated_at = excluded.evaluated_at""",
                (
                    cid,
                    snap["version"],
                    orig_dept,
                    ev["effective_department_id"],
                    ev["effective_department_name"],
                    ev["effective_assignee"],
                    ev["effective_sla_days"],
                    ev["original_submitted_on"],
                    ev["due_date"],
                    int(ev["is_overdue"]),
                    int(ev["requires_human_review"]),
                    json.dumps(ev["review_reasons"], ensure_ascii=False),
                    int(ev["protected_identity"]),
                    json.dumps(ev["missing_fields"], ensure_ascii=False),
                    json.dumps(ev["invalid_fields"], ensure_ascii=False),
                    ev["evidence_mode"],
                    ev["escalation_hours"],
                    int(ev["matched_local_rule"]),
                    now,
                ),
            )

            # Only append a re-evaluation history entry when something actually changed
            changed = (
                prev is None
                or prev["policy_version"] != snap["version"]
                or prev["effective_department_id"] != ev["effective_department_id"]
                or prev["due_date"] != ev["due_date"]
            )
            if changed:
                conn.execute(
                    """INSERT INTO case_policy_history
                       (case_id, policy_version, event_type, summary, details_json, created_at)
                       VALUES (?, ?, 'policy_reevaluated', ?, ?, ?)""",
                    (
                        cid,
                        snap["version"],
                        redact_identity(
                            f"{snap['version']}: dept={ev['effective_department_id']} "
                            f"sla={ev['effective_sla_days']}d due={ev['due_date']} "
                            f"missing={ev['missing_fields']}"
                        ),
                        json.dumps(
                            {
                                "prev_dept": prev["effective_department_id"] if prev else orig_dept,
                                "new_dept": ev["effective_department_id"],
                                "prev_due": prev["due_date"] if prev else None,
                                "new_due": ev["due_date"],
                                "missing_fields": ev["missing_fields"],
                                "invalid_fields": ev["invalid_fields"],
                            },
                            ensure_ascii=False,
                        ),
                        now,
                    ),
                )

            # Idempotent work-order creation: UNIQUE(case_id, policy_version, department_id)
            if ev["effective_department_id"]:
                wo_id = f"WO-{snap['version']}-{cid}-{ev['effective_department_id']}"
                cur = conn.execute(
                    """INSERT OR IGNORE INTO work_orders
                       (work_order_id, case_id, policy_version, department_id, department_name, assignee, due_date, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)""",
                    (
                        wo_id,
                        cid,
                        snap["version"],
                        ev["effective_department_id"],
                        ev["effective_department_name"] or "",
                        ev["effective_assignee"] or "",
                        ev["due_date"],
                        now,
                    ),
                )
                if cur.rowcount == 1:
                    work_orders_created += 1

            evaluated += 1
            results.append({"case_id": cid, **ev})
        conn.commit()

    return {
        "policy_version": snap["version"],
        "evaluated": evaluated,
        "skipped_closed": skipped_closed,
        "work_orders_created": work_orders_created,
        "results": results,
    }


def get_case_override(case_id: int | str, db_path: Path | None = None) -> dict[str, Any] | None:
    cid = _normalize_case_id(case_id)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM case_policy_overrides WHERE case_id = ?", (cid,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["review_reasons"] = json.loads(d.pop("review_reasons_json") or "[]")
        d["missing_fields"] = json.loads(d.pop("missing_fields_json") or "[]")
        d["invalid_fields"] = json.loads(d.pop("invalid_fields_json") or "[]")
        d["is_overdue"] = bool(d["is_overdue"])
        d["requires_human_review"] = bool(d["requires_human_review"])
        d["protected_identity"] = bool(d["protected_identity"])
        d["matched_local_rule"] = bool(d["matched_local_rule"])
        return d


def get_case_history(case_id: int | str, db_path: Path | None = None) -> list[dict[str, Any]]:
    cid = _normalize_case_id(case_id)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM case_policy_history WHERE case_id = ? ORDER BY id DESC", (cid,)
        ).fetchall()
        return [dict(r) for r in rows]


def list_work_orders(case_id: int | str | None = None, db_path: Path | None = None) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        if case_id is not None:
            cid = _normalize_case_id(case_id)
            rows = conn.execute(
                "SELECT * FROM work_orders WHERE case_id = ? ORDER BY id DESC", (cid,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM work_orders ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def get_version_log(limit: int = 50, db_path: Path | None = None) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM policy_versions ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


# ---------------- Organizer 24,000-Row Evaluation Runner ----------------

def batch_check_policy_cases(
    version: str,
    limit: int | None = None,
    demo_date: date | None = None,
) -> dict[str, Any]:
    """Run deterministic evaluation over moc_data/HackFusion_Policy_Updates/{version}/policy_cases.csv.

    Zero LLM calls, zero database writes, does NOT deduplicate rows, does NOT load as history.
    """
    snap, errs = load_snapshot(version)
    if snap is None:
        return {"success": False, "version": version, "errors": errs}

    csv_path = UPDATES_DIR / version / "policy_cases.csv"
    if not csv_path.exists():
        return {"success": False, "version": version, "errors": [{"file": csv_path.name, "row": None, "reason": "Missing"}]}

    ref_date = demo_date or DEMO_DATE
    stats = {
        "total": 0,
        "new_count": 0,
        "open_count": 0,
        "local_rule_matches": 0,
        "overdue": 0,
        "human_review": 0,
        "protected_identity": 0,
        "with_missing_fields": 0,
        "with_invalid_fields": 0,
        "errors": 0,
    }
    samples: list[dict[str, Any]] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if limit is not None and stats["total"] >= limit:
                break
            stats["total"] += 1
            if row.get("state") == "NEW":
                stats["new_count"] += 1
            elif row.get("state") == "OPEN":
                stats["open_count"] += 1

            try:
                ev = evaluate_case(row, snapshot=snap, demo_date=ref_date)
                if ev["matched_local_rule"]:
                    stats["local_rule_matches"] += 1
                if ev["is_overdue"]:
                    stats["overdue"] += 1
                if ev["requires_human_review"]:
                    stats["human_review"] += 1
                if ev["protected_identity"]:
                    stats["protected_identity"] += 1
                if ev["missing_fields"]:
                    stats["with_missing_fields"] += 1
                if ev["invalid_fields"]:
                    stats["with_invalid_fields"] += 1
                if len(samples) < 5:
                    samples.append({
                        "test_id": row.get("test_id"),
                        "state": row.get("state"),
                        "category_id": row.get("category_id"),
                        "taluka": row.get("taluka"),
                        "submitted_on": ev["original_submitted_on"],
                        "department_id": ev["effective_department_id"],
                        "sla_days": ev["effective_sla_days"],
                        "due_date": ev["due_date"],
                        "overdue": ev["is_overdue"],
                        "review": ev["requires_human_review"],
                        "protected": ev["protected_identity"],
                        "missing_fields": ev["missing_fields"],
                        "invalid_fields": ev["invalid_fields"],
                        "evidence_mode": ev["evidence_mode"],
                        "escalation_hours": ev["escalation_hours"],
                    })
            except Exception:
                stats["errors"] += 1

    return {
        "success": stats["errors"] == 0,
        "version": version,
        "checksum": snap["checksum"],
        "demo_date": ref_date.isoformat(),
        "stats": stats,
        "samples": samples,
    }
