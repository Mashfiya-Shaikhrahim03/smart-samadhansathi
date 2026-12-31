"""Policy agent: may this case be handled automatically, or must a person review it?

Plain code, not AI, so the rules cannot be talked around by a complaint's wording.
The active Grievance Category Master + local taluka rules are the source of truth.
"""
from src.services.policy_engine import resolve_effective_rule, validate_answers

THRESHOLD = 0.80


def decide(draft: dict, categories: dict, policy_snapshot: dict | None = None) -> dict:
    category = categories.get(draft.get("category_id")) or {}
    try:
        confidence = float(draft.get("confidence"))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = confidence if 0 <= confidence <= 1 else 0.0

    # Resolve local (category_id, taluka) override when a snapshot is available
    eff = (
        resolve_effective_rule(draft.get("category_id"), draft.get("taluka"), policy_snapshot)
        if policy_snapshot is not None
        else None
    )
    local_requires_review = bool(eff and eff["local_require_review"])

    missing_fields: list[str] = []
    invalid_fields: list[dict] = []
    if policy_snapshot is not None and eff and eff["required_fields"]:
        missing_fields, invalid_fields, _ = validate_answers(
            eff["required_fields"], policy_snapshot["fields"], draft.get("answers_json")
        )

    # (rule, passed, reason if it fails). Every rule must pass for automatic handling.
    checks = [
        ("category found", bool(category), "Category is unclear"),
        ("not sensitive", bool(category) and not category.get("sensitive"), "Sensitive case"),
        ("no identity hiding", bool(category) and not category.get("identity_hiding"),
         "Citizen identity must be protected"),
        ("allowed by master sheet", bool(category.get("auto_resolution_allowed")),
         "Category sheet does not allow automatic handling"),
        ("low or medium urgency", draft.get("urgency") in ("LOW", "MEDIUM"),
         "High or critical urgency"),
        (f"confidence at least {THRESHOLD}", confidence >= THRESHOLD,
         f"Confidence {confidence:.2f} is below {THRESHOLD}"),
    ]
    if local_requires_review:
        checks.append(("local rule allows automation", False, "Local taluka rule requires human review"))
    if missing_fields or invalid_fields:
        checks.append(("required schema fields complete", False, "Required follow-up details missing or invalid"))

    failed = [reason for _, passed, reason in checks if not passed]
    return {
        "decision": "HUMAN_REVIEW" if failed else "AUTO_RESOLVE",
        "reason": "; ".join(failed) if failed else "Safe, routine case allowed by the category sheet",
        "confidence": confidence,
        "checks": {rule: passed for rule, passed, _ in checks},
        "policy_version": eff["policy_version"] if eff else None,
        "effective_department_id": eff["department_id"] if eff else category.get("responsible_department_id"),
        "effective_department": eff["department_name"] if eff else category.get("responsible_department"),
        "effective_sla_days": eff["sla_days"] if eff else category.get("sla_days", 7),
        "evidence_mode": eff["evidence_mode"] if eff else category.get("evidence_mode"),
        "escalation_hours": eff["escalation_hours"] if eff else category.get("escalation_hours"),
        "missing_fields": missing_fields,
        "invalid_fields": invalid_fields,
        "matched_local_rule": bool(eff and eff["matched_local_rule"]),
    }


def apply(draft: dict, verdict: dict) -> dict:
    """Add the decision to the complaint. The AI never marks a case Resolved or Closed."""
    result = {**draft, "decision": verdict["decision"], "decision_reason": verdict["reason"],
              "confidence": verdict["confidence"], "status": "Submitted", "resolution_text": None}
    if verdict.get("effective_department_id"):
        result["effective_department_id"] = verdict["effective_department_id"]
    if verdict.get("effective_department"):
        result["effective_department"] = verdict["effective_department"]
    if verdict.get("policy_version"):
        result["policy_version"] = verdict["policy_version"]
    if verdict["decision"] == "AUTO_RESOLVE":
        result["status"] = "In Progress"
        dept_label = verdict.get("effective_department") or draft.get("department")
        result["resolution_text"] = (
            f"Accepted automatically. A work request was sent to the {dept_label}. "
            "It will be closed only after you confirm the problem is solved."
        )
    return result