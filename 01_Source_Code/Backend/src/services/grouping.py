"""Group similar complaints into one incident."""
from datetime import datetime, timedelta

MIN_PEOPLE = 3
WINDOW = timedelta(days=7)


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def find_incidents(rows: list) -> list:
    """Similar = same problem type, same locality and district, filed within 7 days, still open.
    An incident needs 3 different citizens, so one person repeating does not count."""
    groups = {}
    for r in rows:
        if r["status"] in ("Submitted", "In Progress") and r["category_id"] and r["locality"]:
            groups.setdefault((r["category_id"], r.get("district"), r["locality"].strip().lower()), []).append(r)

    incidents = []
    for items in groups.values():
        items.sort(key=lambda r: _time(r["created_at"]), reverse=True)
        newest = _time(items[0]["created_at"])
        recent = [r for r in items if newest - _time(r["created_at"]) <= WINDOW]
        people = len({r["citizen_id"] for r in recent})
        if people >= MIN_PEOPLE:
            incidents.append({"key": "|".join(str(part) for part in (recent[0]["category_id"], recent[0].get("district"),
                                                                      recent[0]["locality"].strip().lower())),
                              "category_id": recent[0]["category_id"], "locality": recent[0]["locality"], "district": recent[0].get("district"),
                              "people": people, "ids": sorted(r["id"] for r in recent)})
    return sorted(incidents, key=lambda i: i["people"], reverse=True)