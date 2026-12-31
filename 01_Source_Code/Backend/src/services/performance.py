# """Officer work tracker. Deadline = filed date + sla_days from the category master."""
# from datetime import datetime, timedelta, timezone


# def _time(value: str) -> datetime:
#     return datetime.fromisoformat(value.replace("Z", "+00:00"))


# def deadline(row: dict, categories: dict) -> datetime:
#     days = (categories.get(row["category_id"]) or {}).get("sla_days") or 7
#     return _time(row["created_at"]) + timedelta(days=days)


# def is_overdue(row: dict, categories: dict) -> bool:
#     """Open past its deadline, or resolved after it."""
#     end = _time(row["resolved_at"]) if row.get("resolved_at") else datetime.now(timezone.utc)
#     return end > deadline(row, categories)


# def summary(rows: list, categories: dict) -> dict:
#     done = [r for r in rows if r.get("resolved_at")]
#     on_time = [r for r in done if not is_overdue(r, categories)]
#     days = [(_time(r["resolved_at"]) - _time(r["created_at"])).total_seconds() / 86400 for r in done]
#     return {
#         "Received": len(rows),
#         "Waiting": sum(r["status"] == "Submitted" for r in rows),
#         "In progress": sum(r["status"] == "In Progress" for r in rows),
#         "Resolved": len(done),
#         "Overdue": sum(not r.get("resolved_at") and is_overdue(r, categories) for r in rows),
#         "On time %": round(100 * len(on_time) / len(done)) if done else None,
#         "Average days": round(sum(days) / len(days), 1) if days else None,
#     }


# def by_officer(rows: list, names: dict, categories: dict) -> list:
#     table = []
#     for officer_id, name in names.items():
#         mine = [r for r in rows if r.get("handled_by") == officer_id]
#         s = summary(mine, categories)
#         table.append({"Officer": name, "Handled": s["Received"], "In progress": s["In progress"],
#                       "Resolved": s["Resolved"], "Overdue": s["Overdue"],
#                       "On time %": s["On time %"], "Average days": s["Average days"]})
#     return table
"""Officer work tracker. Deadline = filed date + sla_days from the category master."""
from datetime import datetime, timedelta, timezone


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def effective_sla_days(row: dict, categories: dict) -> int:
    """Effective SLA days: local (category_id, taluka) override when active, else category master default."""
    cat_days = (categories.get(row.get("category_id")) or {}).get("sla_days")
    try:
        from src.services.policy_engine import get_active_snapshot, resolve_effective_rule
        snap = get_active_snapshot()
        rule = resolve_effective_rule(row.get("category_id"), row.get("taluka"), snap)
        if rule["found"] and row.get("category_id") in snap["categories"]:
            return int(rule["sla_days"])
    except Exception:
        pass
    return int(cat_days or 7)


def deadline(row: dict, categories: dict) -> datetime:
    """Deadline = ORIGINAL created_at submission time + effective SLA days."""
    days = effective_sla_days(row, categories)
    return _time(row["created_at"]) + timedelta(days=days)


def is_overdue(row: dict, categories: dict, now: datetime | None = None) -> bool:
    """Open past its deadline, or resolved after it (uses simulated clock when present)."""
    if row.get("resolved_at"):
        end = _time(row["resolved_at"])
    elif now is not None:
        end = now
    else:
        try:
            from src.services.escalation import now_utc
            end = now_utc()
        except Exception:
            end = datetime.now(timezone.utc)
    return end > deadline(row, categories)


def summary(rows: list, categories: dict) -> dict:
    done = [r for r in rows if r.get("resolved_at")]
    on_time = [r for r in done if not is_overdue(r, categories)]
    days = [(_time(r["resolved_at"]) - _time(r["created_at"])).total_seconds() / 86400 for r in done]
    return {
        "Received": len(rows),
        "Waiting": sum(r["status"] == "Submitted" for r in rows),
        "In progress": sum(r["status"] == "In Progress" for r in rows),
        "Resolved": len(done),
        "Overdue": sum(not r.get("resolved_at") and is_overdue(r, categories) for r in rows),
        "On time %": round(100 * len(on_time) / len(done)) if done else None,
        "Average days": round(sum(days) / len(days), 1) if days else None,
    }


def by_officer(rows: list, names: dict, categories: dict) -> list:
    table = []
    for officer_id, name in names.items():
        mine = [r for r in rows if r.get("handled_by") == officer_id]
        s = summary(mine, categories)
        table.append({"Officer": name, "Handled": s["Received"], "In progress": s["In progress"],
                      "Resolved": s["Resolved"], "Overdue": s["Overdue"],
                      "On time %": s["On time %"], "Average days": s["Average days"]})
    return table