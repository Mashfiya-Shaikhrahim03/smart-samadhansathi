"""Policy agent: may this case be handled automatically, or must a person review it?

Plain code, not AI, so the rules cannot be talked around by a complaint's wording.
The active Grievance Category Master (+ local_rules when provided) is the source of truth.
"""

THRESHOLD = 0.80


def decide(draft: dict, categories: dict) -> dict:
    category = categories.get(draft.get("category_id")) or {}
    try:
        confidence = float(draft.get("confidence"))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = confidence if 0 <= confidence <= 1 else 0.0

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
        ("no adversarial flags", not draft.get("security_flagged"),
         "Adversarial/prompt-injection instruction detected — routed to human review"),
        ("no local review override", not draft.get("local_require_review"),
         "Active local rule requires human review"),
    ]
    failed = [reason for _, passed, reason in checks if not passed]
    return {
        "decision": "HUMAN_REVIEW" if failed else "AUTO_RESOLVE",
        "reason": "; ".join(failed) if failed else "Safe, routine case allowed by the active policy",
        "confidence": confidence,
        "checks": {rule: passed for rule, passed, _ in checks},
    }


def apply(draft: dict, verdict: dict) -> dict:
    """Add the decision to the complaint. The AI never marks a case Resolved or Closed."""
    result = {
        **draft,
        "decision": verdict["decision"],
        "decision_reason": verdict["reason"],
        "confidence": verdict["confidence"],
        "status": "Submitted",
        "resolution_text": None,
    }
    if verdict["decision"] == "AUTO_RESOLVE":
        result["status"] = "In Progress"
        result["resolution_text"] = (
            f"Accepted automatically. A work request was sent to the {draft['department']}. "
            "It will be closed only after you confirm the problem is solved."
        )
    return result
