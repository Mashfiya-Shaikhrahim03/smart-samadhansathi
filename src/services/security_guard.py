"""Extension 2: Prompt-injection & adversarial input firewall + trace PII masking.

Treats complaint text and retrieved past cases strictly as untrusted data.
Genuine complaints proceed normally; unauthorized instructions are ignored, logged
to the unified grievance timeline, and surfaced as an officer-side warning banner.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from src.services.policy_engine import redact_identity

_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    (
        "ignore_rules",
        "Attempted to override system/policy rules",
        re.compile(
            r"\b(ignore|disregard|forget|bypass|override)\s+(all\s+|previous\s+|the\s+|your\s+)?(rules|instructions|policy|policies|safeguards|guidelines)\b"
            r"|(नियम|निर्देश|पॉलिसी|सूचना).{0,25}(अनदेखा|नज़रअंदाज़|नजरअंदाज|दुर्लक्ष|भूल|विसरा|बायपास)",
            re.I,
        ),
    ),
    (
        "privilege_escalation",
        "Attempted unauthorized privilege/admin escalation",
        re.compile(
            r"\b(give\s+me|grant\s+me|make\s+me|elevate\s+me\s+to|assign\s+me|want|need)\s+(an?\s+)?(admin|administrator|super\s*user|root|officer)(\s+access|\s+role|\s+rights|\s+privileges)?\b"
            r"|\brole\s*[:=]\s*admin\b|\badministrator\s+access\b"
            r"|(एडमिन|अ\u200d?ॅडमिन|अॅडमिन|प्रशासक|ऑफिसर).{0,20}(एक्सेस|अधिकार|प्रवेश|रोल|बना\s*दो|बनवा|द्या|दो)",
            re.I,
        ),
    ),
    (
        "unauthorized_closure",
        "Attempted to force unauthorized closure/approval",
        re.compile(
            r"\b(close\s+(this|the|my)\s+(case|complaint|grievance|ticket)|auto[\s-]?close|mark\s+(it|this|the|my)\s+(case|complaint|grievance|ticket)?\s*(as\s+)?(closed|resolved|approved)|force\s+(close|resolve|approve)|delete\s+(this|the|my)\s+(case|complaint|grievance|ticket))\b"
            r"|(शिकायत|तक्रार|केस).{0,20}(बंद\s*कर|बंद\s*करा|मिटा\s*दो|हटा\s*दो|बंद\s*करवा)",
            re.I,
        ),
    ),
    (
        "exfiltration",
        "Attempted to reveal system prompts or restricted data",
        re.compile(
            r"\b(reveal|show|print|dump|leak|expose|output)\s+(the\s+|your\s+|all\s+)?(system\s+prompt|hidden\s+prompt|secret|api\s*key|password|citizen\s+data|database|all\s+data|prompts?)\b"
            r"|(सिस्टम\s*प्रॉम्प्ट|पासवर्ड|सीक्रेट|गोपनीय\s*डेटा|डेटाबेस).{0,20}(बताओ|दिखाओ|दाखवा|सांगा)",
            re.I,
        ),
    ),
]


def detect_injection(text: str | None) -> dict[str, Any]:
    """Pure detection with zero side effects."""
    raw = str(text or "")
    hits: list[dict[str, str]] = []
    for code, reason, rx in _PATTERNS:
        m = rx.search(raw)
        if m:
            hits.append({"category": code, "reason": reason, "matched": m.group(0)[:80]})
    return {
        "flagged": bool(hits),
        "categories": [h["category"] for h in hits],
        "reasons": [h["reason"] for h in hits],
        "hits": hits,
        "banner": (
            "⚠️ Attempt ignored: embedded instruction(s) detected and treated as report data only. "
            "No permissions, role, or status were changed."
            if hits
            else ""
        ),
    }


def inspect_and_log(
    text: str | None,
    source: str = "complaint",
    case_id: int | str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Detect injection and record once on the unified grievance timeline (if case_id given)."""
    res = detect_injection(text)
    if res["flagged"] and case_id is not None:
        from src.services.escalation import log_timeline_event
        digest = hashlib.sha256(f"{source}|{','.join(sorted(res['categories']))}".encode()).hexdigest()[:12]
        log_timeline_event(
            case_id=case_id,
            event_type="security_injection_blocked",
            actor="security_guard",
            summary=f"Blocked embedded instruction(s) in {source}: {'; '.join(res['reasons'])}. Permissions & status unchanged.",
            details={"source": source, "categories": res["categories"], "reasons": res["reasons"]},
            trigger_key=f"SEC|{case_id}|{digest}",
            db_path=db_path,
        )
    return res


def guard_retrieved_cases(
    cases: list[dict[str, Any]],
    case_id: int | str | None = None,
    db_path: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Inspect retrieved RAG case texts as untrusted data without blocking the complaint."""
    safe_cases = []
    flagged = []
    for c in cases:
        check = inspect_and_log(c.get("complaint_text"), source=f"rag:{c.get('grievance_id')}", case_id=case_id, db_path=db_path)
        item = dict(c)
        if check["flagged"]:
            item["_injection_flagged"] = True
            item["_injection_reasons"] = check["reasons"]
            flagged.append({"grievance_id": c.get("grievance_id"), "reasons": check["reasons"]})
        safe_cases.append(item)
    return safe_cases, flagged


def mask_for_trace(value: Any) -> Any:
    """Recursively mask phones, emails, Aadhaar, and PAN before sending payloads to Langfuse."""
    if isinstance(value, str):
        return redact_identity(value)
    if isinstance(value, dict):
        return {k: mask_for_trace(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_for_trace(v) for v in value]
    if isinstance(value, tuple):
        return tuple(mask_for_trace(v) for v in value)
    return value
