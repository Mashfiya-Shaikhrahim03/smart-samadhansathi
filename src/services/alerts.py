"""Cluster alerts: 3 or more different citizens, same problem, same locality and district, within 7 days.

Independent from the single-complaint alert (notify.message_for): a cluster alert never changes a
complaint's own priority, and each cluster is announced only once (see grievances.already_alerted).
"""
from src.databases.grievances import (
    already_alerted,
    department_grievances,
    load_categories,
    record_alert,
)
from src.services.grouping import find_incidents
from src.services.notify import cluster_message, send_alert
from src.services.sla import sla_message, state


def alert_clusters(incidents: list, department: str, send=None) -> list:
    """Send one WhatsApp message for every cluster not announced yet.
    Returns [{"key", "ids", "sent", "info"}] for the clusters that were tried."""
    send = send or send_alert
    categories = load_categories()
    results = []
    for incident in incidents:
        if already_alerted(incident):
            continue
        problem = (categories.get(incident["category_id"]) or {}).get("subcategory") or "Same problem"
        sent, info = send(cluster_message(incident, problem, department))
        if sent:
            record_alert(incident)  # a failed message is tried again at the next check
        results.append({"key": incident["key"], "ids": incident["ids"], "sent": sent, "info": info})
    return results


def check_department(department_id: str, department: str, send=None) -> list:
    """Look at all complaints of a department (used right after a complaint is saved)."""
    incidents = find_incidents(department_grievances(department_id))
    return alert_clusters(incidents, department, send)


def alert_sla(rows: list, department: str, categories: dict | None = None, send=None, now=None) -> list:
    """Proactive SLA escalation. One WhatsApp message for complaints that just got close to their deadline,
    and one for complaints that just missed it. Each complaint is announced once per stage.
    The announcement is remembered in cluster_alerts (key "sla-warning:<id>" / "sla-breach:<id>")."""
    send = send or send_alert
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
            mark = {"key": f"{label}:{row['id']}", "ids": [row["id"]], "people": 1,
                    "category_id": row["category_id"], "locality": row["locality"], "district": row.get("district")}
            if not already_alerted(mark):
                fresh.append((row, span, mark))
        if not fresh:
            continue
        sent, info = send(sla_message(kind, [(r, sp) for r, sp, _ in fresh], department, categories))
        if sent:
            for _, _, mark in fresh:
                record_alert(mark)  # a failed message is tried again at the next check
        results.append({"stage": kind, "ids": [r["id"] for r, _, _ in fresh], "sent": sent, "info": info})
    return results