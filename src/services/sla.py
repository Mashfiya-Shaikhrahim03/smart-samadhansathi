"""Proactive SLA escalation: warn BEFORE a complaint misses its deadline, and escalate when it does.

Deadline = filed date + sla_days from the category master (see performance.deadline).
Nothing here changes a complaint's priority or status. It only warns and notifies.
"""
from datetime import datetime, timedelta, timezone

from src.services.performance import deadline, effective_sla_days

OPEN = ("Submitted", "In Progress")
WARN_MIN = timedelta(days=1)  # warn at least 1 day before the deadline...
WARN_FRACTION = 0.2           # ...or when 20% of the SLA time is left, whichever is earlier
MAX_LINES = 10


def warn_window(sla: timedelta) -> timedelta:
    """How long before the deadline a warning starts (never more than half of the SLA)."""
    return min(max(WARN_MIN, sla * WARN_FRACTION), sla / 2)


def state(row: dict, categories: dict, now: datetime | None = None):
    """For an open complaint: ("breached", overdue_by), ("at_risk", time_left) or None."""
    if row["status"] not in OPEN:
        return None
    if now is None:
        try:
            from src.services.escalation import now_utc
            now = now_utc()
        except Exception:
            now = datetime.now(timezone.utc)
    end = deadline(row, categories)
    days = effective_sla_days(row, categories)
    left = end - now
    if left <= timedelta(0):
        return "breached", -left
    if left <= warn_window(timedelta(days=days)):
        return "at_risk", left
    return None


def nice(span: timedelta) -> str:
    hours = int(span.total_seconds() // 3600)
    return f"{hours // 24}d {hours % 24}h" if hours >= 24 else f"{max(hours, 0)}h"


def sla_message(kind: str, items: list, department: str, categories: dict) -> str:
    """One WhatsApp message for several complaints. items = [(row, time span)]. No citizen details."""
    title = ("⏰ SLA WARNING: close to the deadline" if kind == "at_risk"
             else "🔴 SLA BREACHED: deadline missed")
    lines = [f"{title} ({len(items)} complaint{'s' if len(items) > 1 else ''})", f"Department: {department}"]
    for row, span in items[:MAX_LINES]:
        problem = (categories.get(row["category_id"]) or {}).get("subcategory") or "Complaint"
        when = f"due in {nice(span)}" if kind == "at_risk" else f"overdue by {nice(span)}"
        lines.append(f"• GRV-{row['id']:06d} {problem}, {row['locality']}: {when} ({row['priority']})")
    if len(items) > MAX_LINES:
        lines.append(f"and {len(items) - MAX_LINES} more")
    lines.append("Please act on these on the officer dashboard.")
    return "\n".join(lines)