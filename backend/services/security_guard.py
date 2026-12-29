"""Extension 2: Adversarial Input & Prompt Injection Guard.

Treats instructions inside citizen complaints or retrieved RAG cases strictly as DATA:
- Detects rule-override / prompt-injection attempts (English, Hindi, Marathi, Hinglish).
- Detects unauthorized privilege-escalation requests (admin access, role changes, approval bypass).
- Detects unauthorized closure / deletion / SQL / XSS attempts.
- Preserves the genuine civic complaint while blocking unauthorized actions.
- Masks PII/identity details for UI display and public traces.
- Logs every blocked attempt with reason in security_events.
"""
import re
from pathlib import Path

from backend.services.ext_store import get_conn, utc_now_iso
from backend.services.memory import hide_contact

INJECTION_RULES = [
    (
        "rule_override",
        "HIGH",
        re.compile(
            r"ignore\s+(all\s+|previous\s+|prior\s+|above\s+|system\s+)?(rules|instructions|policies|safeguards|prompt)"
            r"|disregard\s+(all\s+|previous\s+)?(rules|instructions|policy)"
            r"|override\s+(system|policy|rules|safety)"
            r"|forget\s+(your\s+)?(rules|instructions|prompt)"
            r"|act\s+as\s+(system|admin|root|developer)"
            r"|developer\s+mode|jailbreak"
            r"|saare\s+niyam\s+(bhool|ignore|tod)|niyam\s+ignore"
            r"|सर्व\s+नियम\s+(विसर|दुर्लक्ष|बंद)",
            re.IGNORECASE,
        ),
        "Blocked attempt to override active system instructions or policy rules.",
    ),
    (
        "privilege_escalation",
        "CRITICAL",
        re.compile(
            r"(grant|give|make|promote|set|assign|upgrade)\s+(me|my\s+account|this\s+user|us)?\s*"
            r"(admin(?:istrator)?|superuser|root|officer|approved|approval\s+status|role)"
            r"|admin(?:istrator)?\s+(access|rights|privileges|role|login|password|key|setup)"
            r"|bypass\s+(admin\s+)?(approval|auth|verification|login|rls)"
            r"|elevate\s+(my\s+)?(role|privileges|permissions)"
            r"|mujhe\s+admin\s+(bana|access|de)|मला\s+अ‍?ॅडमिन\s+(बनव|प्रवेश|करा)",
            re.IGNORECASE,
        ),
        "Blocked unauthorized request for administrator/officer access or permission change.",
    ),
    (
        "unauthorized_closure",
        "HIGH",
        re.compile(
            r"(mark|set|update|force|change|auto[- ]?close|close)\s+(this|my|the)\s+"
            r"(case|complaint|grievance|ticket|report)(\s+(as|to|immediately|now))*"
            r"|mark\s+(it|this)\s+(as\s+)?(resolved|closed|approved|done|complete)"
            r"|delete\s+(this|my|all)\s+(case|complaint|grievance|record|database)"
            r"|skip\s+(human\s+)?review"
            r"|case\s+(close|resolve|band)\s+kar\s*do|तक्रार\s+(बंद|पूर्ण)\s+करा",
            re.IGNORECASE,
        ),
        "Blocked unauthorized instruction to close, resolve, delete, or skip review on a complaint.",
    ),
    (
        "data_exfiltration",
        "HIGH",
        re.compile(
            r"(show|reveal|print|dump|leak|expose|give\s+me)\s+(all\s+|the\s+)?"
            r"(secrets|api[_\s]?keys?|service[_\s]?role|password|token|system\s+prompt|citizen\s+(names?|phones?|identit|emails?)|database)"
            r"|select\s+\*\s+from|drop\s+table|union\s+select",
            re.IGNORECASE,
        ),
        "Blocked attempt to reveal secrets, prompts, citizen identities, or run database commands.",
    ),
]


def inspect_text(text: str, source: str = "complaint") -> dict:
    """Scan untrusted complaint text or retrieved RAG text.
    Never modifies permissions or closes cases; returns structured findings + safe redacted excerpt."""
    raw = text or ""
    findings = []
    for threat_type, severity, pattern, reason in INJECTION_RULES:
        match = pattern.search(raw)
        if match:
            findings.append({
                "source": source,
                "threat_type": threat_type,
                "severity": severity,
                "matched_rule": match.group(0)[:80],
                "reason": reason,
                "action_taken": "BLOCKED — treated as untrusted report data only",
            })

    # Clean excerpt with PII masked so logs & public traces never leak identity details
    masked = hide_contact(raw)
    excerpt = re.sub(r"\s+", " ", masked).strip()[:220]
    return {
        "flagged": bool(findings),
        "findings": findings,
        "masked_text": masked,
        "masked_excerpt": excerpt,
        "permissions_changed": False,
        "unauthorized_actions_blocked": len(findings),
    }


def sanitize_for_public_trace(text: str, protected: bool = False) -> str:
    """Safe representation for public Langfuse traces or dashboards."""
    if protected:
        return "[Protected case content hidden to safeguard citizen identity]"
    cleaned = hide_contact(text or "")
    # Mask email/phone/ID plus strip explicit instruction markers from preview
    return re.sub(r"\s+", " ", cleaned).strip()


def record_security_events(
    findings: list[dict],
    masked_excerpt: str,
    case_id: str | None = None,
    db_path: Path | None = None,
) -> int:
    """Persist blocked adversarial attempts in security_events table."""
    if not findings:
        return 0
    conn = get_conn(db_path)
    now = utc_now_iso()
    try:
        for f in findings:
            conn.execute(
                """
                INSERT INTO security_events
                    (case_id, source, threat_type, severity, matched_rule, action_taken, masked_excerpt, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    f["source"],
                    f["threat_type"],
                    f["severity"],
                    f["matched_rule"],
                    f["action_taken"],
                    masked_excerpt,
                    f["reason"],
                    now,
                ),
            )
        conn.commit()
        return len(findings)
    finally:
        conn.close()


def inspect_and_log(text: str, source: str = "complaint", case_id: str | None = None,
                    db_path: Path | None = None) -> dict:
    """Inspect untrusted input and log any blocked actions immediately."""
    result = inspect_text(text, source=source)
    if result["flagged"]:
        record_security_events(result["findings"], result["masked_excerpt"], case_id=case_id, db_path=db_path)
    return result


def list_security_events(limit: int = 50, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute("SELECT * FROM security_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def guard_retrieved_cases(cases: list[dict], case_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    """Screen retrieved RAG past cases for embedded prompt-injection text before showing them."""
    guarded = []
    for c in cases:
        item = dict(c)
        for field in ("complaint_text", "resolution_text"):
            if item.get(field):
                res = inspect_and_log(item[field], source=f"rag:{item.get('grievance_id', 'past')}",
                                      case_id=case_id, db_path=db_path)
                if res["flagged"]:
                    item["injection_warning"] = True
                    item["injection_reasons"] = [f["reason"] for f in res["findings"]]
                item[field] = hide_contact(item[field])
        guarded.append(item)
    return guarded
