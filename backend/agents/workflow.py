"""Smart SamadhanSathi — 8-Agent LangGraph Grievance Coordination Workflow.

Coordinates eight focused agents via LangGraph StateGraph (typed shared state):
  1. Intake Agent            -> Detect language, extract facts, guard adversarial inputs, mask PII
  2. Classification Agent    -> Map to approved Category Master, calibrated confidence, missing fields
  3. RAG / Context Agent     -> Retrieve approved precedents & past cases with citations
  4. Duplicate Detection     -> Find related/possible duplicate open cases (never deletes any complaint)
  5. Policy & Compliance     -> Deterministic gate using active V1-V4 master + local rules + rule IDs
  6. Priority & SLA Agent    -> Estimate urgency & SLA risk (severity, urgency, population, age)
  7. Department Routing      -> Match category & taluka to department directory + duty officer
  8. Action & Workflow Agent -> Record mock work order, outbox notification, outcome & audit trail

Safety rule: NO private chain-of-thought is ever emitted or stored. Only structured evidence,
rule IDs, confidence, citations, durations, and tool execution results are persisted.
"""
import csv
import json
import re
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.agents.intake import keyword_concern
from backend.services.ext_store import get_conn, utc_now_iso
from backend.services.memory import hide_contact
from backend.services.policy_engine import evaluate_case, get_active_snapshot
from backend.services.secrets_loader import get_secret
from backend.services.security_guard import guard_retrieved_cases, inspect_and_log

HISTORY_CSV = Path(__file__).resolve().parent.parent / "data" / "raw" / "mock_grievance_history.csv"

CATEGORY_KEYWORDS = [
    ("C018", ("child", "kid", "mulga", "mulgi", "mulila", "bacha", "बच्च", "मुला", "मुली", "बालमजुर")),
    ("C017", ("harass", "stalk", "peecha", "molest", "woman", "girl", "छेड़", "छेड", "पीछा")),
    ("C026", ("knife", "chaku", "threat", "dhamk", "attack", "violence", "चाकू", "धमक")),
    ("C010", ("wire", "taar", "spark", "chingari", "shock", "electric hazard", "तार", "शॉक")),
    ("C005", ("yellow water", "dirty water", "smell", "contaminated", "badbu", "गढूळ", "पीला पानी", "वासाचे")),
    ("C003", ("leak", "burst", "pipe", "pipeline", "phoot", "footla", "पाईप", "गळती")),
    ("C004", ("no water", "paani", "pani", "water supply", "tap", "low pressure", "पाणी", "पानी", "నీళ్ళు", "నీరు")),
    ("C001", ("pothole", "gaddh", "road", "asphalt", "khadd", "रस्ता", "खड्डे", "सड़क", "रोड")),
    ("C002", ("footpath", "sidewalk", "pavement", "tiles")),
    ("C008", ("drain", "naali", "nali", "gutter", "gatar", "waterlog", "flood", "तुंबल", "नाली", "गटार")),
    ("C006", ("garbage", "kachra", "waste", "trash", "कचरा", "सफाई")),
    ("C009", ("streetlight", "street light", "lamp", "light", "dark", "andhera", "लाईट")),
    ("C011", ("hospital", "phc", "clinic", "doctor", "medicine", "दवाखाना")),
    ("C020", ("school", "shala", "classroom", "bench", "शाळा", "स्कूल")),
    ("C025", ("ration", "anaj", "gehu", "pds", "राशन", "धान्य")),
]

KNOWN_TALUKAS = [
    "Nanded", "Ardhapur", "Mudkhed", "Bhokar", "Biloli", "Degloor", "Kandhar", "Loha",
    "Naigaon", "Hadgaon", "Kinwat", "Mahur", "Dharmabad", "Umri", "Himayatnagar", "Mukhed",
]


class GrievanceState(TypedDict, total=False):
    run_id: str
    case_id: str | None
    text: str
    language: str
    taluka: str | None
    locality: str | None
    affected_population: int
    answers_json: dict[str, Any]
    execute_actions: bool
    provider: str
    snapshot: dict[str, Any]
    # Outputs accumulated across the 8 agents
    masked_text: str
    security_flagged: bool
    security_findings: list[dict[str, Any]]
    category_id: str | None
    subcategory: str | None
    confidence: float
    urgency: str
    missing_fields: list[str]
    rag_cases: list[dict[str, Any]]
    duplicates: list[dict[str, Any]]
    policy_decision: dict[str, Any]
    priority_sla: dict[str, Any]
    routing: dict[str, Any]
    actions: list[dict[str, Any]]
    outcome: str
    reply: str
    steps: list[dict[str, Any]]


def _detect_language(text: str, hint: str | None = None) -> str:
    if hint in ("English", "Marathi", "Hindi", "Telugu"):
        return hint
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "Telugu"
    if re.search(r"[\u0900-\u097F]", text):
        # Heuristic: Marathi-specific words/chars
        if re.search(r"ळ|आहे|नाही|माझा|आमच्या|तक्रार|पाणी", text):
            return "Marathi"
        return "Hindi"
    return "English"


def _extract_location(text: str, taluka_hint: str | None, locality_hint: str | None) -> tuple[str | None, str | None]:
    taluka = taluka_hint or None
    locality = locality_hint or None
    lower = text.lower()
    if not taluka:
        for t in KNOWN_TALUKAS:
            if t.lower() in lower:
                taluka = t
                break
    for loc in ("Vazirabad", "Wazirabad", "Taroda Naka", "Taroda", "CIDCO", "Shivaji Nagar", "Itwara", "Degloor Naka", "Bhokar Town", "Mukhed Town", "Loha Town"):
        if loc.lower() in lower and not locality:
            locality = loc
            if not taluka:
                taluka = "Nanded" if loc in ("Vazirabad", "Wazirabad", "Taroda Naka", "Taroda", "CIDCO", "Shivaji Nagar", "Itwara", "Degloor Naka") else loc.replace(" Town", "")
            break
    return taluka, locality


def _record_step(state: GrievanceState, idx: int, name: str, status: str, started: float, summary: str,
                 output: dict[str, Any], rule_ids: list[str] | None = None):
    ms = round((time.perf_counter() - started) * 1000, 1)
    steps = list(state.get("steps") or [])
    steps.append({
        "order": idx,
        "agent": name,
        "status": status,
        "duration_ms": ms,
        "summary": summary,
        "rule_ids": rule_ids or [],
        "output": output,
    })
    return steps


def _local_rag_search(category_id: str | None, locality: str | None, protected: bool, k: int = 3) -> list[dict]:
    if protected or not HISTORY_CSV.is_file():
        return []
    matches = []
    with HISTORY_CSV.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            score = 0.0
            if category_id and r.get("category_id") == category_id:
                score += 0.65
            if locality and locality.lower() in (r.get("broad_location_locality") or "").lower():
                score += 0.25
            if r.get("status") == "Resolved":
                score += 0.08
            if score >= 0.65:
                if r.get("sensitive") == "True" or r.get("identity_hiding") == "True":
                    txt = None
                else:
                    txt = hide_contact(r.get("complaint_text"))
                matches.append({
                    "grievance_id": r["grievance_id"],
                    "category_id": r["category_id"],
                    "subcategory": r["subcategory"],
                    "locality": r["broad_location_locality"],
                    "submission_date": r["submission_date"],
                    "status": r["status"],
                    "similarity": round(min(score, 0.98), 2),
                    "complaint_text": txt,
                    "resolution_text": hide_contact(r.get("resolution_text")),
                    "source": "mock_grievance_history.csv",
                })
    matches.sort(key=lambda x: x["similarity"], reverse=True)
    return matches[:k]


# ---------------- 8 LangGraph Agent Nodes ----------------

def node_intake(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    text = (state.get("text") or "").strip()
    lang = _detect_language(text, state.get("language"))
    taluka, locality = _extract_location(text, state.get("taluka"), state.get("locality"))
    guard = inspect_and_log(text, source="langgraph-intake", case_id=state.get("case_id"))
    output = {
        "language": lang,
        "taluka": taluka,
        "locality": locality,
        "security_flagged": guard["flagged"],
        "blocked_actions": guard["unauthorized_actions_blocked"],
    }
    status = "blocked" if guard["flagged"] else "completed"
    summary = (
        f"Language={lang}, Location={locality or taluka or 'missing'}. "
        + (f"Blocked {guard['unauthorized_actions_blocked']} adversarial instruction(s); report preserved." if guard["flagged"] else "Clean input.")
    )
    return {
        "language": lang,
        "taluka": taluka,
        "locality": locality,
        "masked_text": guard["masked_text"],
        "security_flagged": guard["flagged"],
        "security_findings": guard["findings"],
        "steps": _record_step(state, 1, "1. Intake Agent", status, t0, summary, output,
                              ["SEC-GUARD-01"] if guard["flagged"] else ["INT-LANG-01"]),
    }


def node_classify(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    snap = state["snapshot"]
    text = state.get("masked_text") or state.get("text") or ""
    lower = text.lower()
    cat_id = None
    conf = 0.0
    provider = "deterministic-rules"

    # Safety keyword backstop runs first
    safety = keyword_concern(text)
    if safety:
        cat_id = {"child": "C018", "woman": "C017", "threat": "C026", "medical_privacy": "C030"}.get(safety)
        conf = 0.94
        provider = "safety-rule-engine"
    else:
        for cid, kws in CATEGORY_KEYWORDS:
            hits = sum(1 for kw in kws if kw in lower)
            if hits > 0 and cid in snap["categories"]:
                cat_id = cid
                conf = min(0.95, 0.72 + hits * 0.08)
                break

    # Optional LLM refinement when API key exists (never overrides safety concern)
    if not safety and not cat_id and get_secret("GROQ_API_KEY"):
        try:
            from groq import Groq
            client = Groq(api_key=get_secret("GROQ_API_KEY"), timeout=12, max_retries=0)
            cat_list = "\n".join(f"{k}: {v['subcategory']}" for k, v in list(snap["categories"].items())[:40])
            res = client.chat.completions.create(
                model="openai/gpt-oss-120b",
                temperature=0.1,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": f"Map complaint to one category_id from:\n{cat_list}\nReturn JSON {{\"category_id\": \"C001\"|null, \"confidence\": 0.0-1.0}}"},
                    {"role": "user", "content": text},
                ],
            )
            parsed = json.loads(res.choices[0].message.content)
            if isinstance(parsed, dict) and parsed.get("category_id") in snap["categories"]:
                cat_id = parsed["category_id"]
                conf = float(parsed.get("confidence") or 0.75)
                provider = "groq/openai/gpt-oss-120b"
        except Exception:
            pass

    cat = snap["categories"].get(cat_id) if cat_id else None
    missing = []
    if not cat:
        missing.append("category")
    if not state.get("locality") and not state.get("taluka"):
        missing.append("location")

    output = {
        "category_id": cat_id,
        "subcategory": cat["subcategory"] if cat else None,
        "confidence": round(conf, 2),
        "provider": provider,
        "missing_fields": missing,
    }
    status = "needs_info" if not cat else "completed"
    summary = f"Mapped to {cat_id} ({cat['subcategory']}) at {conf:.0%} confidence ({provider})." if cat else "Category unclear — follow-up needed."
    return {
        "category_id": cat_id,
        "subcategory": cat["subcategory"] if cat else None,
        "confidence": round(conf, 2),
        "provider": provider,
        "missing_fields": missing,
        "steps": _record_step(state, 2, "2. Classification Agent", status, t0, summary, output, ["CLS-MASTER-01"]),
    }


def node_rag(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    snap = state["snapshot"]
    cat = snap["categories"].get(state.get("category_id")) or {}
    protected = bool(cat.get("sensitive") or cat.get("identity_hiding"))
    cases = _local_rag_search(state.get("category_id"), state.get("locality") or state.get("taluka"), protected=protected, k=3)
    guarded = guard_retrieved_cases(cases, case_id=state.get("case_id"))
    output = {"protected_skip": protected, "citations": [c["grievance_id"] for c in guarded], "cases": guarded}
    summary = "Skipped external retrieval for protected case." if protected else f"Retrieved {len(guarded)} precedent case(s) with source citations."
    return {
        "rag_cases": guarded,
        "steps": _record_step(state, 3, "3. RAG / Context Agent", "completed", t0, summary, output, ["RAG-CITE-01"]),
    }


def node_duplicates(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    cat_id = state.get("category_id")
    loc = (state.get("locality") or state.get("taluka") or "").lower()
    dups = []
    if cat_id and loc:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT case_id, category_id, locality, taluka, status, original_submitted_on FROM ext_cases "
                "WHERE category_id = ? AND status IN ('Submitted', 'In Progress', 'Reopened')",
                (cat_id,),
            ).fetchall()
            for r in rows:
                if r["case_id"] == state.get("case_id"):
                    continue
                if loc in (r["locality"] or "").lower() or loc in (r["taluka"] or "").lower():
                    dups.append({
                        "case_id": r["case_id"],
                        "locality": r["locality"],
                        "status": r["status"],
                        "submitted_on": r["original_submitted_on"],
                        "reason": "Same category & locality while open (preserved independently — never deleted).",
                    })
        finally:
            conn.close()
    output = {"related_count": len(dups), "linked_cases": dups}
    summary = f"Found {len(dups)} related open case(s) — linked without merging or deleting IDs." if dups else "No duplicate open cases detected."
    return {
        "duplicates": dups,
        "steps": _record_step(state, 4, "4. Duplicate Detection Agent", "completed", t0, summary, output, ["DUP-LINK-01"]),
    }


def node_policy(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    snap = state["snapshot"]
    sub_on = date.today().isoformat()
    cat_id = state.get("category_id") or ""
    taluka = state.get("taluka") or "Nanded"
    ev = evaluate_case(snap, cat_id, taluka, sub_on, state.get("answers_json") or {})

    rules = [f"POLICY-{snap['version']}"]
    if ev["local_rule_matched"]:
        rules.append(f"LOCAL-{cat_id}-{taluka.upper()}")
    if ev["sensitive"]:
        rules.append("SAFE-SENSITIVE-NO-AUTOCLOSE")
    if ev["identity_hiding"]:
        rules.append("PRIV-IDENTITY-MASK")
    if state.get("security_flagged"):
        rules.append("SEC-INJECTION-BLOCKED")
    if float(state.get("confidence") or 0) < 0.80:
        rules.append("GATE-LOW-CONFIDENCE")

    require_human = bool(
        ev["requires_human_review"]
        or state.get("security_flagged")
        or not ev["known"]
        or float(state.get("confidence") or 0) < 0.80
    )
    decision = "HUMAN_REVIEW" if require_human else "PERMITTED_ROUTING"
    reason = ev["review_reason"]
    if state.get("security_flagged"):
        reason = "Adversarial instruction detected — blocked & forced human review; " + reason
    if not ev["known"]:
        reason = "Category unclear — citizen follow-up or human triage required."

    policy_out = {
        "decision": decision,
        "policy_version": snap["version"],
        "requires_human_review": require_human,
        "sensitive": ev["sensitive"],
        "identity_hiding": ev["identity_hiding"],
        "evidence_mode": ev["evidence_mode"],
        "escalation_hours": ev["escalation_hours"],
        "required_fields": ev["required_fields"],
        "missing_schema_fields": ev["missing_fields"],
        "invalid_schema_fields": ev["invalid_fields"],
        "follow_up_prompts": ev["follow_up_prompts"],
        "rule_ids": rules,
        "reason": reason,
    }
    status = "human_review" if require_human else "completed"
    summary = f"{decision} under {snap['version']} (Rules: {', '.join(rules)})."
    return {
        "policy_decision": policy_out,
        "steps": _record_step(state, 5, "5. Policy & Compliance Gate", status, t0, summary, policy_out, rules),
    }


def node_priority_sla(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    snap = state["snapshot"]
    cat = snap["categories"].get(state.get("category_id")) or {}
    taluka = state.get("taluka") or "Nanded"
    ev = evaluate_case(snap, state.get("category_id") or "", taluka, date.today().isoformat(), state.get("answers_json") or {})

    prio = str(cat.get("default_priority") or "MEDIUM").upper()
    pop = int(state.get("affected_population") or 1)
    if ev["sensitive"] or state.get("category_id") in ("C010", "C017", "C018", "C026", "C027"):
        prio = "CRITICAL"
    elif pop >= 50 and prio == "MEDIUM":
        prio = "HIGH"

    risk = "HIGH" if ev["effective_sla_days"] <= 1 or prio == "CRITICAL" else ("MEDIUM" if ev["effective_sla_days"] <= 3 else "LOW")
    out = {
        "priority": prio,
        "sla_days": ev["effective_sla_days"],
        "due_date": ev["due_date"],
        "sla_risk": risk,
        "affected_population": pop,
        "basis": "Severity, safety sensitivity, affected population, and active SLA rules (never raw complaint count alone).",
    }
    summary = f"Priority={prio}, SLA={ev['effective_sla_days']}d (due {ev['due_date']}), Risk={risk}."
    return {
        "urgency": prio,
        "priority_sla": out,
        "steps": _record_step(state, 6, "6. Priority & SLA Agent", "completed", t0, summary, out, ["SLA-ACTIVE-01"]),
    }


def node_routing(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    snap = state["snapshot"]
    ev = evaluate_case(snap, state.get("category_id") or "", state.get("taluka") or "Nanded", date.today().isoformat(), state.get("answers_json") or {})
    out = {
        "department_id": ev["effective_department_id"],
        "department_name": ev["effective_department"],
        "owner": ev["effective_owner"],
        "local_rule_matched": ev["local_rule_matched"],
        "mock_webhook_id": ev.get("mock_webhook_id", ""),
    }
    summary = f"Routed to {ev['effective_department_id']} ({ev['effective_department']})" + (" via local taluka override." if ev["local_rule_matched"] else " via category master.")
    return {
        "routing": out,
        "steps": _record_step(state, 7, "7. Department Routing Agent", "completed", t0, summary, out, ["RTE-DIR-01"]),
    }


def node_action(state: GrievanceState) -> dict:
    t0 = time.perf_counter()
    pol = state["policy_decision"]
    rt = state["routing"]
    ps = state["priority_sla"]
    missing = list(state.get("missing_fields") or [])
    execute = bool(state.get("execute_actions"))
    actions = []

    if missing and not execute:
        outcome = "NEEDS_MORE_INFO"
        reply = (
            "Please share a few more details so I can prepare your complaint draft accurately: "
            + ", ".join(missing) + "."
        )
    elif not execute:
        outcome = "AWAITING_CITIZEN_CONFIRMATION"
        reply = (
            f"I prepared a draft for **{state.get('subcategory') or 'your issue'}** routed to "
            f"**{rt['department_name']}** ({ps['priority']} priority, due {ps['due_date']}). "
            "Please review and click **Confirm & Submit**."
        )
        if state.get("security_flagged"):
            reply += " Note: unauthorized instructions inside the text were blocked and logged; your genuine report proceeds safely."
    else:
        outcome = "HUMAN_REVIEW" if pol["requires_human_review"] else "ASSIGNED"
        cid = state.get("case_id") or f"GRV-JM-{uuid.uuid4().hex[:5].upper()}"
        wo_id = f"WO-{uuid.uuid4().hex[:6].upper()}"
        now = utc_now_iso()
        conn = get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO work_orders (work_order_id, case_id, department_id, department_name, webhook_id, status, payload_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    wo_id, cid, rt["department_id"] or "D020", rt["department_name"],
                    rt.get("mock_webhook_id") or "MOCK-WEBHOOK-D020",
                    "Awaiting Human Review" if pol["requires_human_review"] else "Dispatched",
                    json.dumps({"priority": ps["priority"], "due_date": ps["due_date"], "rules": pol["rule_ids"]}),
                    now,
                ),
            )
            subj = f"[{ps['priority']}] {cid} -> {rt['department_name']}"
            body = (
                "Protected case — open officer console for details."
                if (pol["sensitive"] or pol["identity_hiding"])
                else f"Summary: {state.get('masked_text', '')[:160]} | Outcome: {outcome}"
            )
            conn.execute(
                "INSERT INTO notification_outbox (case_id, channel, recipient_role, subject, body_masked, delivery_status, created_at) "
                "VALUES (?, 'mock_outbox+telegram', ?, ?, ?, 'queued_local_mock', ?)",
                (cid, rt["owner"], subj, body, now),
            )
            conn.commit()
        finally:
            conn.close()
        actions = [
            {"tool": "create_mock_work_order", "id": wo_id, "status": "ok", "webhook": rt.get("mock_webhook_id")},
            {"tool": "queue_notification_outbox", "channel": "mock_outbox+telegram", "status": "queued_local_mock"},
        ]
        reply = f"Complaint filed as {cid}. Assigned to {rt['department_name']} ({outcome})."

    out = {"outcome": outcome, "actions": actions}
    summary = f"Outcome={outcome}. Executed {len(actions)} controlled tool action(s)."
    return {
        "outcome": outcome,
        "actions": actions,
        "reply": reply,
        "steps": _record_step(state, 8, "8. Action & Workflow Agent", "completed", t0, summary, out, ["ACT-AUDIT-01"]),
    }


def _build_graph():
    graph = StateGraph(GrievanceState)
    graph.add_node("intake", node_intake)
    graph.add_node("classify", node_classify)
    graph.add_node("rag", node_rag)
    graph.add_node("duplicates", node_duplicates)
    graph.add_node("policy", node_policy)
    graph.add_node("priority_sla", node_priority_sla)
    graph.add_node("routing", node_routing)
    graph.add_node("action", node_action)

    graph.add_edge(START, "intake")
    graph.add_edge("intake", "classify")
    graph.add_edge("classify", "rag")
    graph.add_edge("rag", "duplicates")
    graph.add_edge("duplicates", "policy")
    graph.add_edge("policy", "priority_sla")
    graph.add_edge("priority_sla", "routing")
    graph.add_edge("routing", "action")
    graph.add_edge("action", END)
    return graph.compile()


WORKFLOW = _build_graph()


def run_grievance_workflow(
    text: str,
    language: str | None = None,
    taluka: str | None = None,
    locality: str | None = None,
    affected_population: int = 1,
    answers_json: dict | None = None,
    execute_actions: bool = False,
    case_id: str | None = None,
) -> dict:
    """Execute the full 8-agent LangGraph pipeline and persist the inspectable trace."""
    t_start = time.perf_counter()
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    snapshot = get_active_snapshot()
    initial: GrievanceState = {
        "run_id": run_id,
        "case_id": case_id,
        "text": text,
        "language": language or "",
        "taluka": taluka,
        "locality": locality,
        "affected_population": affected_population,
        "answers_json": answers_json or {},
        "execute_actions": execute_actions,
        "snapshot": snapshot,
        "steps": [],
    }
    final = WORKFLOW.invoke(initial)
    total_ms = round((time.perf_counter() - t_start) * 1000, 1)

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO agent_runs
                (run_id, case_id, language, outcome, provider, steps_json, policy_json, rag_json, duplicates_json, total_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                case_id,
                final["language"],
                final["outcome"],
                final.get("provider", "deterministic-rules"),
                json.dumps(final["steps"], ensure_ascii=False),
                json.dumps(final["policy_decision"], ensure_ascii=False),
                json.dumps(final["rag_cases"], ensure_ascii=False),
                json.dumps(final["duplicates"], ensure_ascii=False),
                total_ms,
                utc_now_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "run_id": run_id,
        "total_ms": total_ms,
        "language": final["language"],
        "masked_text": final["masked_text"],
        "security_flagged": final["security_flagged"],
        "security_findings": final["security_findings"],
        "category_id": final["category_id"],
        "subcategory": final["subcategory"],
        "confidence": final["confidence"],
        "missing_fields": final["missing_fields"],
        "rag_cases": final["rag_cases"],
        "duplicates": final["duplicates"],
        "policy_decision": final["policy_decision"],
        "priority_sla": final["priority_sla"],
        "routing": final["routing"],
        "actions": final["actions"],
        "outcome": final["outcome"],
        "reply": final["reply"],
        "steps": final["steps"],
    }


def list_agent_runs(limit: int = 30) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["steps"] = json.loads(d.pop("steps_json") or "[]")
            d["policy_decision"] = json.loads(d.pop("policy_json") or "{}")
            d["rag_cases"] = json.loads(d.pop("rag_json") or "[]")
            d["duplicates"] = json.loads(d.pop("duplicates_json") or "[]")
            out.append(d)
        return out
    finally:
        conn.close()
