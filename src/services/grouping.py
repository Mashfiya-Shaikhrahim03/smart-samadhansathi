"""Group similar complaints into one incident (same issue, same place, within 7 days, 3+ citizens)."""
import re
from datetime import datetime, timedelta, timezone

MIN_PEOPLE = 3
WINDOW = timedelta(days=7)


def normalize_locality(value: str | None) -> str:
    text = (value or "").strip().lower()
    text = re.sub(r"\btown\b", "", text)
    text = text.replace("w", "v")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_incidents(rows: list) -> list:
    """Similar = same problem type, same locality and district, filed within 7 days, still open.
    An incident needs 3 different citizens, so one person repeating does not count.
    Uses a sliding 7-day window so an unrelated later report does not hide an active cluster."""
    groups = {}
    for r in rows:
        if r["status"] in ("Submitted", "In Progress") and r.get("category_id") and r.get("locality"):
            loc = normalize_locality(r["locality"])
            district = (r.get("district") or "").strip().lower()
            if not loc:
                continue
            # Do not merge missing-district reports across different unknown places
            key = (r["category_id"], district or f"__missing_{r['id']}__" if not r.get("district") else district, loc)
            if r.get("district"):
                key = (r["category_id"], district, loc)
            else:
                key = (r["category_id"], "__no_district__", loc)
            groups.setdefault(key, []).append(r)

    incidents = []
    for (cat_id, district, norm_loc), items in groups.items():
        if district == "__no_district__":
            # Skip cross-district false merging when district is unknown
            continue
        items.sort(key=lambda r: _time(r["created_at"]), reverse=True)
        best_window = None
        for anchor in items:
            anchor_time = _time(anchor["created_at"])
            window = [r for r in items if timedelta(0) <= anchor_time - _time(r["created_at"]) <= WINDOW]
            people = len({r["citizen_id"] for r in window})
            if people >= MIN_PEOPLE:
                if best_window is None or people > best_window[0] or (
                    people == best_window[0] and len(window) > len(best_window[1])
                ):
                    best_window = (people, window)
        if best_window:
            people, recent = best_window
            sample = recent[0]
            incidents.append({
                "key": f"{cat_id}|{district}|{norm_loc}",
                "category_id": cat_id,
                "locality": sample["locality"],
                "district": sample.get("district"),
                "people": people,
                "ids": sorted(r["id"] for r in recent),
            })
    return sorted(incidents, key=lambda i: i["people"], reverse=True)
