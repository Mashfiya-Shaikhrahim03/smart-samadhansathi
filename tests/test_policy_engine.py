"""Tests for Extension 1 live policy engine using the actual organizer-supplied CSVs."""
from datetime import date
from pathlib import Path

from src.services.policy_engine import (
    DEMO_DATE,
    activate_version,
    batch_check_policy_cases,
    evaluate_case,
    get_active_version,
    get_case_history,
    get_case_override,
    get_version_log,
    list_available_versions,
    list_invalid_v3_files,
    list_work_orders,
    load_snapshot,
    save_case_answers,
    validate_answers,
    validate_invalid_v3_master,
)


def test_available_versions_and_invalid_files():
    assert list_available_versions() == ["V1", "V2", "V3", "V4"]
    assert list_invalid_v3_files() == [
        "duplicate_id.csv",
        "unknown_department.csv",
        "unknown_field.csv",
        "unsafe_closure.csv",
    ]


def test_live_sequence_v1_v2_v3_v4_and_open_case_preservation(tmp_path: Path):
    db = tmp_path / "runtime.db"
    assert get_active_version(db) == "V1"

    open_case = {
        "id": 101,
        "category_id": "C001",
        "department_id": "D001",
        "taluka": "Nanded",
        "locality": "Taroda Naka",
        "status": "Submitted",
        "created_at": "2026-12-26T09:30:00+00:00",
    }
    closed_case = {
        "id": 102,
        "category_id": "C001",
        "department_id": "D001",
        "taluka": "Nanded",
        "locality": "CIDCO",
        "status": "Closed",
        "created_at": "2026-12-20T09:30:00+00:00",
    }

    # Activate V1 baseline evaluation
    r1 = activate_version("V1", open_cases=[open_case, closed_case], db_path=db, demo_date=DEMO_DATE)
    assert r1["success"]
    assert r1["reevaluation"]["evaluated"] == 1
    assert r1["reevaluation"]["skipped_closed"] == 1
    ov1 = get_case_override("GRV-000101", db)
    assert ov1["effective_department_id"] == "D001"
    assert ov1["effective_sla_days"] == 5
    assert ov1["due_date"] == "2026-12-31"
    assert get_case_override("GRV-000102", db) is None

    # Activate V2 live: C001 moves D001 -> D021, SLA 5 -> 4 days from ORIGINAL submission date (2026-12-26 -> 2026-12-30)
    r2 = activate_version("V2", open_cases=[open_case, closed_case], db_path=db, demo_date=DEMO_DATE)
    assert r2["success"]
    ov2 = get_case_override("GRV-000101", db)
    assert ov2["original_department_id"] == "D001"  # original preserved
    assert ov2["effective_department_id"] == "D021"
    assert ov2["effective_sla_days"] == 4
    assert ov2["original_submitted_at"] == "2026-12-26"
    assert ov2["due_date"] == "2026-12-30"
    assert "landmark" in ov2["missing_fields"]
    wo_after_v2 = len(list_work_orders("GRV-000101", db))
    assert wo_after_v2 == 2  # WO-V1-D001 + WO-V2-D021

    # Idempotent repeat activation of V2 MUST NOT create duplicate work orders
    r2_dup = activate_version("V2", open_cases=[open_case, closed_case], db_path=db, demo_date=DEMO_DATE)
    assert r2_dup["success"] and r2_dup["idempotent"] is True
    assert r2_dup["reevaluation"]["work_orders_created"] == 0
    assert len(list_work_orders("GRV-000101", db)) == wo_after_v2

    # Citizen answers only the missing field ('landmark')
    save_case_answers("GRV-000101", {"landmark": "Near Taroda Naka Bus Stop"}, case_row=open_case, db_path=db, demo_date=DEMO_DATE)
    ov2_answered = get_case_override("GRV-000101", db)
    assert ov2_answered["missing_fields"] == []

    # Reject ALL 4 invalid_V3 master files atomically while V2 stays active!
    expected_keywords = {
        "duplicate_id.csv": ("52", "Duplicate"),
        "unknown_department.csv": ("9", "D999"),
        "unknown_field.csv": ("8", "floor_number"),
        "unsafe_closure.csv": ("18", "Unsafe closure"),
    }
    for fn, (row_str, cause_str) in expected_keywords.items():
        res = validate_invalid_v3_master(fn, db_path=db)
        assert not res["success"], f"{fn} should be rejected"
        assert res["active_version"] == "V2", f"{fn} changed active policy!"
        assert get_active_version(db) == "V2"
        assert row_str in res["message"] and cause_str in res["message"], f"Unexpected msg for {fn}: {res['message']}"

    # Activate valid V3: citizen already provided landmark, so ONLY 'access_blocked' is asked!
    r3 = activate_version("V3", open_cases=[open_case], db_path=db, demo_date=DEMO_DATE)
    assert r3["success"]
    ov3 = get_case_override("GRV-000101", db)
    assert ov3["effective_sla_days"] == 2
    assert ov3["due_date"] == "2026-12-28"  # from original 2026-12-26 -> now overdue vs 2026-12-29!
    assert ov3["is_overdue"] is True
    assert ov3["missing_fields"] == ["access_blocked"]
    assert ov3["evidence_mode"] == "before_after"

    # Activate valid V4: escalation_hours becomes 12|6, days_seen added
    r4 = activate_version("V4", open_cases=[open_case], db_path=db, demo_date=DEMO_DATE)
    assert r4["success"]
    ov4 = get_case_override("GRV-000101", db)
    assert ov4["effective_sla_days"] == 3
    assert ov4["due_date"] == "2026-12-29"
    assert ov4["is_overdue"] is False
    assert ov4["missing_fields"] == ["access_blocked", "days_seen"]
    assert ov4["escalation_hours"] == "12|6"

    # History & version log preserved
    hist = get_case_history("GRV-000101", db)
    assert len(hist) >= 4
    vlog = get_version_log(db_path=db)
    assert sum(1 for v in vlog if v["status"] == "rejected") == 4


def test_strict_schema_validation_v2_v3_v4():
    v2, _ = load_snapshot("V2")
    v3, _ = load_snapshot("V3")
    v4, _ = load_snapshot("V4")

    # impact expands to include 'district' in V3
    _, inv_v2, _ = validate_answers(["impact"], v2["fields"], {"impact": "district"})
    _, inv_v3, _ = validate_answers(["impact"], v3["fields"], {"impact": "district"})
    assert len(inv_v2) == 1 and inv_v3 == []

    # affected_sites narrows from 1..500 (V3) to 1..100 (V4)
    _, inv_site_v3, _ = validate_answers(["affected_sites"], v3["fields"], {"affected_sites": 250})
    _, inv_site_v4, _ = validate_answers(["affected_sites"], v4["fields"], {"affected_sites": 250})
    assert inv_site_v3 == [] and len(inv_site_v4) == 1

    # boolean must be JSON bool, not string "true" or int 1
    _, inv_bool_str, _ = validate_answers(["recurring"], v2["fields"], {"recurring": "true"})
    _, inv_bool_int, _ = validate_answers(["recurring"], v2["fields"], {"recurring": 1})
    _, inv_int_bool, _ = validate_answers(["affected_sites"], v2["fields"], {"affected_sites": True})
    assert len(inv_bool_str) == 1 and len(inv_bool_int) == 1 and len(inv_int_bool) == 1


def test_complete_24000_row_evaluation_dataset():
    total_rows = 0
    for version in ("V2", "V3", "V4"):
        res = batch_check_policy_cases(version, demo_date=date(2026, 12, 29))
        assert res["success"], f"Batch check failed for {version}: {res}"
        st = res["stats"]
        assert st["total"] == 8000, f"Expected 8000 rows for {version}, got {st['total']}"
        assert st["errors"] == 0, f"Errors in {version}: {st['errors']}"
        assert st["new_count"] + st["open_count"] == 8000
        assert st["local_rule_matches"] > 0
        total_rows += st["total"]
    assert total_rows == 24000
