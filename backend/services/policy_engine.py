"""Extension 1: Live Policy & Schema Update Engine (V1 -> V2 -> V3 -> V4).

Implements the exact HackFusion 4.0 Live Policy Update Lab specification from mock_data/README.txt:
- Atomic snapshot loading & strict validation (rejects duplicate IDs, unknown departments,
  unknown required fields, non-positive deadlines, invalid field types/ranges, unsafe auto-close).
- Zero partial applies: invalid snapshots leave the previous active version intact with exact row errors.
- Idempotent re-activation: activating the same checksum/version twice creates zero duplicates.
- Exact local_rules override per (category_id, taluka); require_review=True adds review, False never
  removes master protections.
- Live open-case re-evaluation preserving original ID, submission date, history, and earlier decisions.
- Strict answers_json validator (text, integer a..b, boolean, enum) and follow-up prompt generation.
- Batch checker for mock_data/V2|V3|V4/policy_cases.csv (zero LLM calls).
"""
import csv
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from backend.services.ext_store import append_case_history, get_conn, utc_now_iso

ROOT = Path(__file__).resolve().parent.parent.parent
V1_DIR = ROOT / "backend" / "data" / "raw"
MOCK_DIR = ROOT / "backend" / "mock_data"
DEMO_DATE = date(2026, 12, 29)
VALID_FIELD_TYPES = {"text", "integer", "boolean", "enum"}
VALID_EVIDENCE_MODES = {"standard", "before_after", "officer_note"}


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    s = str(value or "").strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no", ""):
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _read_csv(path: Path) -> list[tuple[int, dict]]:
    """Return list of (1-based CSV row number including header, row_dict)."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return [(idx, {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()})
                for idx, row in enumerate(reader, start=2)]


def _split_pipe(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in str(value).split("|") if part.strip()]


def parse_escalation_hours(value: str | None) -> tuple[int, int]:
    if not value or not str(value).strip():
        return (24, 12)
    parts = _split_pipe(value)
    if len(parts) != 2:
        raise ValueError(f"Invalid escalation_hours {value!r}: expected 'supervisor|senior'")
    sup, sen = int(parts[0]), int(parts[1])
    if sup <= 0 or sen <= 0:
        raise ValueError(f"escalation_hours must be positive integers, got {value!r}")
    return (sup, sen)


def _snapshot_checksum(snapshot: dict) -> str:
    payload = json.dumps(
        {
            "version": snapshot["version"],
            "departments": snapshot["departments"],
            "categories": snapshot["categories"],
            "local_rules": snapshot["local_rules"],
            "fields": snapshot["fields"],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def load_snapshot_from_dir(version: str, folder: Path, master_override: Path | None = None) -> tuple[dict, list[dict]]:
    """Load and validate a complete policy snapshot directory.
    Returns (snapshot_dict, errors_list). errors_list contains {file, row, key, cause} dicts."""
    errors: list[dict] = []
    dept_path = folder / "department_directory.csv"
    master_path = master_override if master_override else (folder / "grievance_category_master.csv")
    rules_path = folder / "local_rules.csv"
    fields_path = folder / "fields.csv"

    for p in (dept_path, master_path):
        if not p.is_file():
            errors.append({"file": p.name, "row": 0, "key": version, "cause": f"Missing required file: {p.name}"})
    if errors:
        return {"version": version}, errors

    # 1. Departments
    departments: dict[str, dict] = {}
    for row_num, row in _read_csv(dept_path):
        did = row.get("department_id", "")
        if not did:
            errors.append({"file": dept_path.name, "row": row_num, "key": "", "cause": "Missing department_id"})
            continue
        if did in departments:
            errors.append({"file": dept_path.name, "row": row_num, "key": did, "cause": f"Duplicate department_id '{did}'"})
            continue
        departments[did] = row

    # 2. Fields schema (optional in V1)
    fields: dict[str, dict] = {}
    if fields_path.is_file():
        for row_num, row in _read_csv(fields_path):
            fid = row.get("field_id", "")
            ftype = row.get("type", "").lower()
            constraint = row.get("constraint", "")
            if not fid:
                errors.append({"file": fields_path.name, "row": row_num, "key": "", "cause": "Missing field_id"})
                continue
            if fid in fields:
                errors.append({"file": fields_path.name, "row": row_num, "key": fid, "cause": f"Duplicate field_id '{fid}'"})
                continue
            if ftype not in VALID_FIELD_TYPES:
                errors.append({"file": fields_path.name, "row": row_num, "key": fid,
                               "cause": f"Invalid field type '{ftype}' (allowed: {sorted(VALID_FIELD_TYPES)})"})
                continue
            parsed_constraint = None
            if ftype == "integer":
                try:
                    lo_s, hi_s = constraint.split("..")
                    lo, hi = int(lo_s), int(hi_s)
                    if lo > hi:
                        raise ValueError("min > max")
                    parsed_constraint = {"min": lo, "max": hi}
                except Exception:
                    errors.append({"file": fields_path.name, "row": row_num, "key": fid,
                                   "cause": f"Invalid integer constraint '{constraint}' (expected 'min..max')"})
                    continue
            elif ftype == "enum":
                choices = _split_pipe(constraint)
                if not choices:
                    errors.append({"file": fields_path.name, "row": row_num, "key": fid,
                                   "cause": "Enum field must specify choices separated by '|'"})
                    continue
                parsed_constraint = {"choices": choices}

            fields[fid] = {
                "field_id": fid,
                "prompt": row.get("prompt") or fid,
                "type": ftype,
                "constraint": constraint,
                "parsed": parsed_constraint,
            }

    # 3. Category Master
    categories: dict[str, dict] = {}
    master_label = master_path.name
    for row_num, row in _read_csv(master_path):
        cid = row.get("category_id", "")
        if not cid:
            errors.append({"file": master_label, "row": row_num, "key": "", "cause": "Missing category_id"})
            continue
        if cid in categories:
            errors.append({"file": master_label, "row": row_num, "key": cid,
                           "cause": f"Duplicate category_id '{cid}'"})
            continue

        dept_id = row.get("responsible_department_id", "")
        if dept_id not in departments:
            errors.append({"file": master_label, "row": row_num, "key": cid,
                           "cause": f"Unknown responsible_department_id '{dept_id}' (not in department_directory)"})

        try:
            sla_days = int(row.get("sla_days", ""))
            if sla_days <= 0:
                raise ValueError("must be > 0")
        except Exception:
            errors.append({"file": master_label, "row": row_num, "key": cid,
                           "cause": f"Invalid sla_days '{row.get('sla_days')}' (must be positive integer)"})
            sla_days = 1

        try:
            sensitive = _to_bool(row.get("sensitive"))
            identity_hiding = _to_bool(row.get("identity_hiding"))
            auto_allowed = _to_bool(row.get("auto_resolution_allowed"))
        except ValueError as exc:
            errors.append({"file": master_label, "row": row_num, "key": cid, "cause": str(exc)})
            continue

        if (sensitive or identity_hiding) and auto_allowed:
            errors.append({
                "file": master_label,
                "row": row_num,
                "key": cid,
                "cause": f"Unsafe closure rule: protected category '{cid}' (sensitive={sensitive}, "
                         f"identity_hiding={identity_hiding}) cannot have auto_resolution_allowed=True",
            })

        req_fields = _split_pipe(row.get("required_fields"))
        for rf in req_fields:
            if rf not in fields:
                errors.append({
                    "file": master_label,
                    "row": row_num,
                    "key": cid,
                    "cause": f"Unknown required field '{rf}' (not defined in fields.csv)",
                })

        evidence_mode = (row.get("evidence_mode") or "standard").strip().lower()
        if evidence_mode not in VALID_EVIDENCE_MODES:
            errors.append({
                "file": master_label,
                "row": row_num,
                "key": cid,
                "cause": f"Invalid evidence_mode '{evidence_mode}' (allowed: {sorted(VALID_EVIDENCE_MODES)})",
            })

        esc_raw = row.get("escalation_hours")
        try:
            sup_h, sen_h = parse_escalation_hours(esc_raw)
        except Exception as exc:
            errors.append({"file": master_label, "row": row_num, "key": cid, "cause": str(exc)})
            sup_h, sen_h = 24, 12

        categories[cid] = {
            "category_id": cid,
            "category": row.get("category", ""),
            "subcategory": row.get("subcategory", ""),
            "responsible_department_id": dept_id,
            "responsible_department": row.get("responsible_department") or departments.get(dept_id, {}).get("department_name", ""),
            "default_assignee": row.get("default_assignee") or f"{row.get('responsible_department', '')} - Duty Officer (Demo)",
            "sla_days": sla_days,
            "sensitive": sensitive,
            "identity_hiding": identity_hiding,
            "default_priority": (row.get("default_priority") or "MEDIUM").upper(),
            "auto_resolution_allowed": auto_allowed,
            "policy_note": row.get("policy_note", ""),
            "required_fields": req_fields,
            "evidence_mode": evidence_mode,
            "escalation_hours": [sup_h, sen_h],
        }

    # 4. Local Rules (optional in V1)
    local_rules: dict[str, dict] = {}
    if rules_path.is_file():
        for row_num, row in _read_csv(rules_path):
            cid = row.get("category_id", "")
            taluka = row.get("taluka", "")
            dept_id = row.get("department_id", "")
            rule_key = f"{cid}|{taluka}"
            if not cid or not taluka:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key,
                               "cause": "Missing category_id or taluka"})
                continue
            if rule_key in local_rules:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key,
                               "cause": f"Duplicate local rule for ({cid}, {taluka})"})
                continue
            if cid not in categories:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key,
                               "cause": f"Unknown category_id '{cid}' in local_rules.csv"})
            if dept_id not in departments:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key,
                               "cause": f"Unknown department_id '{dept_id}' in local_rules.csv"})
            try:
                sla_days = int(row.get("sla_days", ""))
                if sla_days <= 0:
                    raise ValueError("must be > 0")
            except Exception:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key,
                               "cause": f"Invalid sla_days '{row.get('sla_days')}' in local_rules.csv"})
                sla_days = 1
            try:
                req_rev = _to_bool(row.get("require_review"))
            except ValueError as exc:
                errors.append({"file": rules_path.name, "row": row_num, "key": rule_key, "cause": str(exc)})
                req_rev = True
            local_rules[rule_key] = {
                "category_id": cid,
                "taluka": taluka,
                "department_id": dept_id,
                "sla_days": sla_days,
                "require_review": req_rev,
            }

    snapshot = {
        "version": version,
        "departments": departments,
        "categories": categories,
        "local_rules": local_rules,
        "fields": fields,
    }
    snapshot["checksum"] = _snapshot_checksum(snapshot)
    return snapshot, errors


def validate_answers(required_fields: list[str], fields_def: dict, answers_json) -> tuple[list[str], list[dict], list[str]]:
    """Validate answers_json against active field definitions.
    Returns (missing_fields, invalid_details, follow_up_prompts)."""
    if isinstance(answers_json, str):
        try:
            answers = json.loads(answers_json) if answers_json.strip() else {}
        except Exception:
            return list(required_fields), [{"field": "_json", "reason": "answers_json is not valid JSON"}], [
                "Please re-submit the required details in a valid format."
            ]
    elif isinstance(answers_json, dict):
        answers = answers_json
    else:
        answers = {}

    if not isinstance(answers, dict):
        return list(required_fields), [{"field": "_json", "reason": "answers_json must be a JSON object"}], [
            "Please provide answers as key/value pairs."
        ]

    missing: list[str] = []
    invalid: list[dict] = []
    prompts: list[str] = []

    for fid in required_fields:
        spec = fields_def.get(fid)
        prompt = spec["prompt"] if spec else fid
        if fid not in answers or answers[fid] is None:
            missing.append(fid)
            prompts.append(f"{prompt} ({spec['type']}{', ' + spec['constraint'] if spec and spec.get('constraint') else ''})" if spec else fid)
            continue

        val = answers[fid]
        if not spec:
            continue
        ftype = spec["type"]
        if ftype == "text":
            if not isinstance(val, str) or not val.strip():
                invalid.append({"field": fid, "value": val, "reason": "Must be non-empty text"})
                prompts.append(f"{prompt} (non-empty text required)")
        elif ftype == "integer":
            lo = spec["parsed"]["min"]
            hi = spec["parsed"]["max"]
            # type(val) is int rejects booleans (since isinstance(True, int) is True)
            if type(val) is not int or not (lo <= val <= hi):
                invalid.append({"field": fid, "value": val, "reason": f"Must be whole integer in {lo}..{hi}"})
                prompts.append(f"{prompt} (whole number between {lo} and {hi})")
        elif ftype == "boolean":
            if type(val) is not bool:
                invalid.append({"field": fid, "value": val, "reason": "Must be true or false"})
                prompts.append(f"{prompt} (yes/no)")
        elif ftype == "enum":
            choices = spec["parsed"]["choices"]
            if not isinstance(val, str) or val not in choices:
                invalid.append({"field": fid, "value": val, "reason": f"Must be one of: {'|'.join(choices)}"})
                prompts.append(f"{prompt} (choose one: {', '.join(choices)})")

    return missing, invalid, prompts


def evaluate_case(snapshot: dict, category_id: str, taluka: str, submitted_on: str, answers_json="{}") -> dict:
    """Apply active snapshot rules deterministically to one case."""
    cat = snapshot["categories"].get(category_id)
    if not cat:
        return {
            "category_id": category_id,
            "known": False,
            "effective_department_id": None,
            "effective_department": "Unassigned",
            "effective_owner": "District Grievance Coordination Cell - Duty Officer (Demo)",
            "effective_sla_days": 7,
            "due_date": (date.fromisoformat(str(submitted_on)[:10]) + timedelta(days=7)).isoformat(),
            "requires_human_review": True,
            "review_reason": "Unknown category",
            "sensitive": False,
            "identity_hiding": False,
            "missing_fields": [],
            "invalid_fields": [],
            "follow_up_prompts": [],
            "required_fields": [],
            "evidence_mode": "standard",
            "escalation_hours": [24, 12],
            "local_rule_matched": False,
        }

    rule_key = f"{category_id}|{taluka}"
    local = snapshot["local_rules"].get(rule_key)
    dept_id = local["department_id"] if local else cat["responsible_department_id"]
    sla_days = int(local["sla_days"]) if local else int(cat["sla_days"])
    dept = snapshot["departments"].get(dept_id, {})
    dept_name = dept.get("department_name") or cat["responsible_department"]
    owner = f"{dept_name} - Duty Officer (Demo)"

    master_review = bool(cat["sensitive"] or cat["identity_hiding"] or (not cat["auto_resolution_allowed"]))
    local_review = bool(local and local.get("require_review"))
    requires_review = master_review or local_review

    reasons = []
    if cat["sensitive"]:
        reasons.append("Sensitive category")
    if cat["identity_hiding"]:
        reasons.append("Identity hiding required")
    if not cat["auto_resolution_allowed"]:
        reasons.append("Master policy requires human review")
    if local_review:
        reasons.append(f"Local rule ({taluka}) requires human review")

    sub_date = date.fromisoformat(str(submitted_on)[:10])
    due_date = (sub_date + timedelta(days=sla_days)).isoformat()
    missing, invalid, prompts = validate_answers(cat["required_fields"], snapshot["fields"], answers_json)

    return {
        "category_id": category_id,
        "subcategory": cat["subcategory"],
        "known": True,
        "effective_department_id": dept_id,
        "effective_department": dept_name,
        "effective_owner": owner,
        "effective_sla_days": sla_days,
        "due_date": due_date,
        "requires_human_review": requires_review,
        "review_reason": "; ".join(reasons) if reasons else "Eligible for routine routing (human closure required)",
        "sensitive": bool(cat["sensitive"]),
        "identity_hiding": bool(cat["identity_hiding"]),
        "required_fields": list(cat["required_fields"]),
        "missing_fields": missing,
        "invalid_fields": invalid,
        "follow_up_prompts": prompts,
        "evidence_mode": cat["evidence_mode"],
        "escalation_hours": list(cat["escalation_hours"]),
        "local_rule_matched": bool(local),
        "mock_webhook_id": dept.get("mock_webhook_id", ""),
    }


def get_active_snapshot(db_path: Path | None = None) -> dict:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT snapshot_json FROM policy_state WHERE id = 1").fetchone()
        if row:
            return json.loads(row["snapshot_json"])
        # Auto-bootstrap V1 from original CSVs
        snapshot, errors = load_snapshot_from_dir("V1", V1_DIR)
        if errors:
            raise RuntimeError(f"Failed to load V1 snapshot: {errors}")
        now = utc_now_iso()
        conn.execute(
            "INSERT OR REPLACE INTO policy_state (id, active_version, snapshot_json, checksum, activated_at, activated_by) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            ("V1", json.dumps(snapshot, ensure_ascii=False), snapshot["checksum"], now, "system-init"),
        )
        conn.execute(
            "INSERT INTO policy_log (version, action, status, actor, checksum, summary, errors_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("V1", "bootstrap", "activated", "system-init", snapshot["checksum"],
             f"Initial V1 loaded: {len(snapshot['departments'])} depts, {len(snapshot['categories'])} categories.",
             "[]", now),
        )
        conn.commit()
        return snapshot
    finally:
        conn.close()


def get_policy_log(db_path: Path | None = None, limit: int = 30) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM policy_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["errors"] = json.loads(d.pop("errors_json") or "[]")
            out.append(d)
        return out
    finally:
        conn.close()


def reevaluate_open_cases(conn, snapshot: dict, actor: str) -> list[dict]:
    """Re-evaluate all open ext_cases under the newly active snapshot.
    Leaves Resolved/Closed history intact. Preserves original_submitted_on, ID, and history."""
    rows = conn.execute(
        "SELECT * FROM ext_cases WHERE status IN ('Submitted', 'In Progress', 'Reopened')"
    ).fetchall()
    diffs = []
    now = utc_now_iso()
    for r in rows:
        case = dict(r)
        eval_res = evaluate_case(
            snapshot,
            case["category_id"],
            case["taluka"],
            case["original_submitted_on"],
            case["answers_json"],
        )
        old_summary = {
            "policy_version": case["policy_version"],
            "department": f"{case['effective_department_id']} ({case['effective_department']})",
            "sla_days": case["effective_sla_days"],
            "due_date": case["due_date"],
            "review": bool(case["requires_human_review"]),
            "missing_fields": json.loads(case["missing_fields_json"] or "[]"),
            "invalid_fields": json.loads(case["invalid_fields_json"] or "[]"),
            "evidence_mode": case["evidence_mode"],
            "escalation_hours": [case["supervisor_hours"], case["senior_hours"]],
        }
        sup_h, sen_h = eval_res["escalation_hours"]
        conn.execute(
            """
            UPDATE ext_cases SET
                policy_version = ?,
                effective_department_id = ?,
                effective_department = ?,
                effective_owner = ?,
                effective_sla_days = ?,
                due_date = ?,
                requires_human_review = ?,
                review_reason = ?,
                sensitive = ?,
                identity_hiding = ?,
                evidence_mode = ?,
                supervisor_hours = ?,
                senior_hours = ?,
                missing_fields_json = ?,
                invalid_fields_json = ?,
                updated_at = ?
            WHERE case_id = ?
            """,
            (
                snapshot["version"],
                eval_res["effective_department_id"],
                eval_res["effective_department"],
                eval_res["effective_owner"],
                eval_res["effective_sla_days"],
                eval_res["due_date"],
                int(eval_res["requires_human_review"]),
                eval_res["review_reason"],
                int(eval_res["sensitive"]),
                int(eval_res["identity_hiding"]),
                eval_res["evidence_mode"],
                sup_h,
                sen_h,
                json.dumps(eval_res["missing_fields"], ensure_ascii=False),
                json.dumps(eval_res["invalid_fields"], ensure_ascii=False),
                now,
                case["case_id"],
            ),
        )
        new_summary = {
            "policy_version": snapshot["version"],
            "department": f"{eval_res['effective_department_id']} ({eval_res['effective_department']})",
            "sla_days": eval_res["effective_sla_days"],
            "due_date": eval_res["due_date"],
            "review": eval_res["requires_human_review"],
            "missing_fields": eval_res["missing_fields"],
            "invalid_fields": eval_res["invalid_fields"],
            "evidence_mode": eval_res["evidence_mode"],
            "escalation_hours": eval_res["escalation_hours"],
        }
        changed = old_summary != new_summary
        if changed:
            append_case_history(conn, case["case_id"], {
                "event": f"Policy re-evaluated ({case['policy_version']} -> {snapshot['version']})",
                "actor": actor,
                "details": f"Dept: {old_summary['department']} -> {new_summary['department']}; "
                           f"Due: {old_summary['due_date']} -> {new_summary['due_date']}; "
                           f"Missing fields: {new_summary['missing_fields']}",
            })
        diffs.append({"case_id": case["case_id"], "changed": changed, "before": old_summary, "after": new_summary})
    return diffs


def activate_snapshot(
    version: str,
    folder: Path,
    actor: str = "admin",
    master_override: Path | None = None,
    db_path: Path | None = None,
) -> dict:
    """Validate and atomically activate a snapshot (V1/V2/V3/V4 or invalid test).
    Never partially applies. Re-applying an identical active snapshot is an idempotent no-op."""
    # Ensure V1 exists first
    current = get_active_snapshot(db_path)
    snapshot, errors = load_snapshot_from_dir(version, folder, master_override=master_override)
    now = utc_now_iso()

    conn = get_conn(db_path)
    try:
        if errors:
            summary = f"Rejected {version} ({master_override.name if master_override else folder.name}): {len(errors)} error(s). Kept {current['version']} active."
            conn.execute(
                "INSERT INTO policy_log (version, action, status, actor, checksum, summary, errors_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (version, "activate", "rejected", actor, snapshot.get("checksum", ""),
                 summary, json.dumps(errors, ensure_ascii=False), now),
            )
            conn.commit()
            return {
                "success": False,
                "active_version": current["version"],
                "attempted_version": version,
                "already_active": False,
                "errors": errors,
                "summary": summary,
                "reevaluated": [],
            }

        # Idempotent repeat import check
        if current["checksum"] == snapshot["checksum"] and current["version"] == snapshot["version"]:
            summary = f"No-op: {version} (checksum {snapshot['checksum']}) is already active. Zero duplicate work orders created."
            conn.execute(
                "INSERT INTO policy_log (version, action, status, actor, checksum, summary, errors_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (version, "re-import", "skipped_idempotent", actor, snapshot["checksum"], summary, "[]", now),
            )
            conn.commit()
            return {
                "success": True,
                "active_version": current["version"],
                "attempted_version": version,
                "already_active": True,
                "errors": [],
                "summary": summary,
                "reevaluated": [],
            }

        # Atomic transaction: swap active snapshot and re-evaluate open cases
        conn.execute(
            "INSERT OR REPLACE INTO policy_state (id, active_version, snapshot_json, checksum, activated_at, activated_by) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (version, json.dumps(snapshot, ensure_ascii=False), snapshot["checksum"], now, actor),
        )
        diffs = reevaluate_open_cases(conn, snapshot, actor)
        changed_count = sum(1 for d in diffs if d["changed"])
        summary = (
            f"Activated {version} (from {current['version']}). "
            f"{len(snapshot['departments'])} depts, {len(snapshot['categories'])} categories, "
            f"{len(snapshot['local_rules'])} local rules, {len(snapshot['fields'])} schema fields. "
            f"Re-evaluated {len(diffs)} open case(s) ({changed_count} changed)."
        )
        conn.execute(
            "INSERT INTO policy_log (version, action, status, actor, checksum, summary, errors_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (version, "activate", "activated", actor, snapshot["checksum"], summary, "[]", now),
        )
        conn.commit()
        return {
            "success": True,
            "active_version": version,
            "previous_version": current["version"],
            "already_active": False,
            "errors": [],
            "summary": summary,
            "reevaluated": diffs,
            "snapshot": snapshot,
        }
    finally:
        conn.close()


def batch_check_policy_cases(version: str, limit: int | None = None) -> dict:
    """Evaluate mock_data/<version>/policy_cases.csv against the snapshot deterministically (no LLM calls)."""
    folder = MOCK_DIR / version
    cases_path = folder / "policy_cases.csv"
    snapshot, errors = load_snapshot_from_dir(version, folder)
    if errors:
        return {"error": errors}

    dept_counts = Counter()
    state_counts = Counter()
    evidence_counts = Counter()
    esc_counts = Counter()
    overdue = review = protected = has_missing = has_invalid = total = 0
    samples = []

    with cases_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total += 1
            ev = evaluate_case(snapshot, row["category_id"], row["taluka"], row["submitted_on"], row["answers_json"])
            dept_counts[ev["effective_department_id"]] += 1
            state_counts[row["state"]] += 1
            evidence_counts[ev["evidence_mode"]] += 1
            esc_counts[f"{ev['escalation_hours'][0]}|{ev['escalation_hours'][1]}"] += 1
            if date.fromisoformat(ev["due_date"]) < DEMO_DATE:
                overdue += 1
            if ev["requires_human_review"]:
                review += 1
            if ev["sensitive"] or ev["identity_hiding"]:
                protected += 1
            if ev["missing_fields"]:
                has_missing += 1
            if ev["invalid_fields"]:
                has_invalid += 1
            if len(samples) < 5:
                samples.append({
                    "test_id": row["test_id"],
                    "state": row["state"],
                    "category_id": row["category_id"],
                    "taluka": row["taluka"],
                    "submitted_on": row["submitted_on"],
                    "dept": f"{ev['effective_department_id']} ({ev['effective_department']})",
                    "due_date": ev["due_date"],
                    "review": ev["requires_human_review"],
                    "missing": ev["missing_fields"],
                    "invalid": [x["field"] for x in ev["invalid_fields"]],
                    "evidence_mode": ev["evidence_mode"],
                })
            if limit and total >= limit:
                break

    return {
        "version": version,
        "demo_date": DEMO_DATE.isoformat(),
        "total_checked": total,
        "states": dict(state_counts),
        "overdue_count": overdue,
        "human_review_count": review,
        "protected_count": protected,
        "missing_fields_count": has_missing,
        "invalid_fields_count": has_invalid,
        "evidence_modes": dict(evidence_counts),
        "escalation_windows": dict(esc_counts),
        "top_departments": dept_counts.most_common(8),
        "samples": samples,
    }


def list_available_versions() -> dict[str, Path]:
    return {
        "V1": V1_DIR,
        "V2": MOCK_DIR / "V2",
        "V3": MOCK_DIR / "V3",
        "V4": MOCK_DIR / "V4",
    }


def list_invalid_v3_files() -> list[Path]:
    inv_dir = MOCK_DIR / "invalid_V3"
    if not inv_dir.is_dir():
        return []
    return sorted(inv_dir.glob("*.csv"))
