"""Cluster alerts: 3 or more different citizens, same problem, same locality and district, within 7 days.

Independent from the single-complaint alert (notify.message_for): a cluster alert never changes a
complaint's own priority, and each cluster is announced only once (see grievances.already_alerted).
"""
from datetime import datetime, timezone

from src.databases.grievances import (
    already_alerted,
    department_grievances,
    load_categories,
    record_alert,
)
from src.services.grouping import find_incidents
from src.services.notify import cluster_message, send_alert
from src.services.predict import predict_open, prediction_message
from src.services.sla import sla_message, state


def alert_clusters(incidents: list, department: str, send=None) -> list:
    """Send one WhatsApp message for every cluster not announced yet.
    Returns [{"key", "ids", "sent", "info"}] for the clusters that were tried."""
    send = send or (lambda text: send_alert(text, department))  # goes to this department's people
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
    send = send or (lambda text: send_alert(text, department))  # goes to this department's people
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


def alert_predictions(rows: list, department: str, model: dict, categories: dict | None = None, send=None, now=None) -> list:
    """Predictive escalation: ONE message for complaints that are probably going to miss their deadline but have not missed it yet.
    Each complaint is announced once (cluster_alerts key "predict:<id>"). It warns only; priority and status are untouched."""
    send = send or (lambda text: send_alert(text, department))
    categories = categories if categories is not None else load_categories()
    now = now or datetime.now(timezone.utc)
    fresh = []
    for item in predict_open(rows, categories, model, now):
        if item["level"] != "likely":
            continue
        r = item["row"]
        mark = {"key": f"predict:{r['id']}", "ids": [r["id"]], "people": 1, "category_id": r["category_id"],
                "locality": r["locality"], "district": r.get("district")}
        if not already_alerted(mark):
            fresh.append((item, mark))
    if not fresh:
        return []
    sent, info = send(prediction_message([i for i, _ in fresh], department, categories))
    if sent:
        for _, mark in fresh:
            record_alert(mark)
    return [{"stage": "predicted", "ids": [i["row"]["id"] for i, _ in fresh], "sent": sent, "info": info}]