"""Officer work tracker. Deadline = filed date + sla_days from the active policy or category master."""
from datetime import datetime, timedelta, timezone


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def deadline(row: dict, categories: dict) -> datetime:
    if row.get("due_date"):
        try:
            due = row["due_date"]
            if len(str(due)) == 10:
                return _time(f"{due}T23:59:59+00:00")
            return _time(str(due))
        except Exception:
            pass
    days = row.get("sla_days")
    if days is None:
        days = (categories.get(row.get("category_id")) or {}).get("sla_days") or 7
    return _time(row["created_at"]) + timedelta(days=int(days))


def _effective_resolved_time(row: dict):
    """Prefer officer_resolved_at when present so slow citizen confirmation never penalizes officer SLA."""
    return row.get("officer_resolved_at") or row.get("resolved_at")


def is_overdue(row: dict, categories: dict, now: datetime | None = None) -> bool:
    """Open past its deadline, or resolved after it."""
    resolved = _effective_resolved_time(row)
    end = _time(resolved) if resolved else (now or datetime.now(timezone.utc))
    return end > deadline(row, categories)


def summary(rows: list, categories: dict, now: datetime | None = None) -> dict:
    done = [r for r in rows if _effective_resolved_time(r)]
    on_time = [r for r in done if not is_overdue(r, categories, now=now)]
    days = [
        max(0.0, (_time(_effective_resolved_time(r)) - _time(r["created_at"])).total_seconds() / 86400)
        for r in done
    ]
    return {
        "Received": len(rows),
        "Waiting": sum(r["status"] == "Submitted" for r in rows),
        "In progress": sum(r["status"] == "In Progress" for r in rows),
        "Resolved": len(done),
        "Overdue": sum(not _effective_resolved_time(r) and is_overdue(r, categories, now=now) for r in rows),
        "On time %": round(100 * len(on_time) / len(done)) if done else None,
        "Average days": round(sum(days) / len(days), 1) if days else None,
    }


def by_officer(rows: list, names: dict, categories: dict, now: datetime | None = None) -> list:
    table = []
    for officer_id, name in names.items():
        mine = [r for r in rows if r.get("handled_by") == officer_id]
        s = summary(mine, categories, now=now)
        table.append({
            "Officer": name,
            "Handled": s["Received"],
            "In progress": s["In progress"],
            "Resolved": s["Resolved"],
            "Overdue": s["Overdue"],
            "On time %": s["On time %"],
            "Average days": s["Average days"],
        })
    return table
