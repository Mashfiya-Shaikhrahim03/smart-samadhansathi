"""Cluster and SLA alerts: route to the responsible department and announce each trigger once."""
from backend.databases.grievances import (
    already_alerted,
    department_grievances,
    load_categories,
    record_alert,
)
from backend.services.grouping import find_incidents
from backend.services.notify import cluster_message, send_alert
from backend.services.sla import sla_message, state


def _send_with_dept(send, message: str, department: str):
    if send is None:
        return send_alert(message, department=department)
    return send(message)


def alert_clusters(incidents: list, department: str, send=None) -> list:
    """Send one alert for every cluster not announced yet.
    Returns [{"key", "ids", "sent", "info"}] for the clusters that were tried."""
    categories = load_categories()
    results = []
    for incident in incidents:
        if already_alerted(incident):
            continue
        problem = (categories.get(incident["category_id"]) or {}).get("subcategory") or "Same problem"
        sent, info = _send_with_dept(send, cluster_message(incident, problem, department), department)
        if sent:
            record_alert(incident)
        results.append({"key": incident["key"], "ids": incident["ids"], "sent": sent, "info": info})
    return results


def check_department(department_id: str, department: str, send=None) -> list:
    """Look at all open complaints of a department (used right after a complaint is saved)."""
    incidents = find_incidents(department_grievances(department_id))
    return alert_clusters(incidents, department, send)


def alert_sla(rows: list, department: str, categories: dict | None = None, send=None, now=None) -> list:
    """Proactive SLA escalation: one message for complaints close to deadline, one for breached.
    Each complaint is announced once per stage."""
    categories = categories if categories is not None else load_categories()
    stages = {"at_risk": [], "breached": []}
    for row in rows:
        found = state(row, categories, now)
        if found:
            stages[found[0]].append((row, found[1]))

    results = []
    for kind, label in (("at_risk", "sla-warning"), ("breached", "sla-breach")):
        fresh = []
        for row, span in stages[kind]:
            mark = {
                "key": f"{label}:{row['id']}",
                "ids": [row["id"]],
                "people": 1,
                "category_id": row["category_id"],
                "locality": row["locality"],
                "district": row.get("district"),
            }
            if not already_alerted(mark):
                fresh.append((row, span, mark))
        if not fresh:
            continue
        sent, info = _send_with_dept(
            send,
            sla_message(kind, [(r, sp) for r, sp, _ in fresh], department, categories),
            department,
        )
        if sent:
            for _, _, mark in fresh:
                record_alert(mark)
        results.append({"stage": kind, "ids": [r["id"] for r, _, _ in fresh], "sent": sent, "info": info})
    return results
