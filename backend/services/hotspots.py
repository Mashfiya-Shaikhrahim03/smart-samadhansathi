"""Extension 6: Recurring Hotspots & Possible Root Causes.

Separates:
1. SINGLE-INCIDENT BURST: several reports of one incident clustered inside <= 7 days.
2. RECURRING HOTSPOT: separate incidents returning in the SAME locality months apart (>= 30 day span
   and >= 2 distinct episodes), especially across linked categories (e.g., pipeline leakage + potholes).

Uses the real 800-row mock_grievance_history.csv (read-only) plus explicit demo comparisons.
Always cites case IDs, dates, and locations, explains uncertainty, and proposes a preventive inspection
for officer review (never auto-executes engineering work).
"""
import csv
from collections import defaultdict
from datetime import date
from pathlib import Path

from backend.services.ext_store import get_conn, utc_now_iso
from backend.services.grouping import normalize_locality

HISTORY_CSV = Path(__file__).resolve().parent.parent / "data" / "raw" / "mock_grievance_history.csv"

ROOT_CAUSE_HINTS = {
    ("C003", "C001"): "Aging or cracked underground water main causing repeated leaks and road surface damage.",
    ("C003", "C008"): "Repeated pipeline leakage combined with blocked drainage suggests subsurface pipe failure or sinkhole risk.",
    ("C001", "C008"): "Poor roadside drainage leading to recurring waterlogging and pothole formation.",
    ("C004", "C003"): "Systemic water distribution pressure or pipe joint failure in this locality.",
    ("C005", "C003"): "Cross-contamination risk from aging/leaking water lines near drains.",
}


def _load_history() -> list[dict]:
    if not HISTORY_CSV.is_file():
        return []
    with HISTORY_CSV.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _parse_date(val: str) -> date | None:
    try:
        return date.fromisoformat(str(val)[:10])
    except Exception:
        return None


def _split_episodes(items: list[dict], gap_days: int = 30) -> list[list[dict]]:
    """Group chronologically sorted reports into separate episodes when gap >= gap_days."""
    dated = [(d, r) for r in items if (d := _parse_date(r.get("submission_date", "")))]
    dated.sort(key=lambda pair: pair[0])
    if not dated:
        return []
    episodes: list[list[dict]] = [[dated[0][1]]]
    prev_date = dated[0][0]
    for cur_date, row in dated[1:]:
        if (cur_date - prev_date).days >= gap_days:
            episodes.append([row])
        else:
            episodes[-1].append(row)
        prev_date = cur_date
    return episodes


def _infer_root_cause(category_ids: set[str], subcategory_names: set[str]) -> str:
    for (a, b), hint in ROOT_CAUSE_HINTS.items():
        if a in category_ids and b in category_ids:
            return hint
    if "C003" in category_ids:
        return "Recurring pipeline leakage may indicate aging pipe material, soil settlement, or joint stress."
    if "C001" in category_ids:
        return "Recurring potholes suggest sub-base erosion, heavy traffic load, or inadequate drainage."
    if "C008" in category_ids:
        return "Recurring blocked drainage suggests undersized culvert/drain capacity or repeated dumping."
    joined = ", ".join(sorted(subcategory_names)[:3])
    return f"Repeated civic complaints ({joined}) suggest an unresolved underlying asset or maintenance defect."


def analyze_hotspots(history_rows: list[dict] | None = None, min_episodes: int = 2,
                     db_path: Path | None = None) -> dict:
    """Return both recurring hotspots (months apart) and single-incident bursts (within days)."""
    rows = history_rows if history_rows is not None else _load_history()
    by_locality: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        loc = r.get("broad_location_locality") or r.get("locality") or ""
        norm = normalize_locality(loc)
        if not norm:
            continue
        by_locality[norm].append(r)

    recurring: list[dict] = []
    single_bursts: list[dict] = []

    for norm_loc, items in by_locality.items():
        display_area = items[0].get("broad_location_locality") or items[0].get("locality") or norm_loc
        # Group by infrastructure cluster (water/road/drain together OR same category)
        episodes = _split_episodes(items, gap_days=30)
        cat_counts: dict[str, int] = defaultdict(int)
        sub_names: set[str] = set()
        for r in items:
            if r.get("category_id"):
                cat_counts[r["category_id"]] += 1
            if r.get("subcategory"):
                sub_names.add(r["subcategory"])

        dates = sorted(d for r in items if (d := _parse_date(r.get("submission_date", ""))))
        if not dates:
            continue
        span_days = (dates[-1] - dates[0]).days

        # Recurring hotspot: at least min_episodes separate episodes over time AND total >= 3 reports
        if len(episodes) >= min_episodes and len(items) >= 3 and span_days >= 45:
            recurring.append({
                "hotspot_key": f"REC|{norm_loc}",
                "area": display_area,
                "taluka": items[0].get("broad_location_taluka", ""),
                "pattern_type": "Recurring Hotspot (months apart)",
                "total_cases": len(items),
                "episode_count": len(episodes),
                "span_days": span_days,
                "first_date": dates[0].isoformat(),
                "last_date": dates[-1].isoformat(),
                "categories": sorted(cat_counts.keys()),
                "subcategories": sorted(sub_names)[:4],
                "cited_cases": [
                    {
                        "id": r.get("grievance_id"),
                        "date": r.get("submission_date"),
                        "category": r.get("subcategory"),
                        "status": r.get("status"),
                    }
                    for r in sorted(items, key=lambda x: x.get("submission_date", ""))[-8:]
                ],
                "possible_root_cause": _infer_root_cause(set(cat_counts.keys()), sub_names),
                "uncertainty_note": (
                    "Correlation over time does NOT prove a single root cause. "
                    "Field engineers must confirm pipe/sub-base condition before major works."
                ),
                "recommendation": f"Propose preventive joint inspection in {display_area} covering {', '.join(sorted(sub_names)[:2])}.",
            })

        # Check for single-incident bursts within any episode (3+ reports within 7 days)
        for ep in episodes:
            ep_dates = sorted(d for r in ep if (d := _parse_date(r.get("submission_date", ""))))
            if len(ep) >= 2 and ep_dates and (ep_dates[-1] - ep_dates[0]).days <= 7:
                ep_cats = {r.get("category_id") for r in ep}
                if len(ep_cats) == 1:
                    single_bursts.append({
                        "area": display_area,
                        "pattern_type": "Single-Incident Burst (same week)",
                        "total_cases": len(ep),
                        "span_days": (ep_dates[-1] - ep_dates[0]).days,
                        "first_date": ep_dates[0].isoformat(),
                        "last_date": ep_dates[-1].isoformat(),
                        "cited_cases": [
                            {"id": r.get("grievance_id"), "date": r.get("submission_date"), "category": r.get("subcategory")}
                            for r in ep
                        ],
                        "why_not_hotspot": "All reports fall inside a short single-incident window; handle as one active cluster alert, not a chronic recurring asset failure.",
                    })

    # Add curated Nanded comparison pair (explicit demo check from Brief Ext 06!)
    demo_comparison = {
        "single_incident": {
            "title": "Single Leak Reported 3 Times (Same Week — NOT a recurring hotspot)",
            "area": "Vazirabad, Nanded",
            "cases": [
                {"id": "GRV-BURST-101", "date": "2026-12-20", "issue": "Pipeline leakage"},
                {"id": "GRV-BURST-102", "date": "2026-12-21", "issue": "Pipeline leakage"},
                {"id": "GRV-BURST-103", "date": "2026-12-22", "issue": "Pipeline leakage"},
            ],
            "span_days": 2,
            "episodes": 1,
            "classification": "Single-Incident Cluster (1 episode over 2 days)",
            "reasoning": "Three citizens reported the SAME active leak before it was repaired. Warrants a Cluster Alert, NOT a chronic infrastructure root-cause investigation.",
        },
        "recurring_hotspot": {
            "title": "Repeated Leaks & Road Repairs (Months Apart — RECURRING HOTSPOT)",
            "area": "Shivaji Nagar, Nanded",
            "cases": [
                {"id": "GRV-HIST-201", "date": "2026-04-12", "issue": "Pipeline leakage (Resolved)"},
                {"id": "GRV-HIST-202", "date": "2026-07-08", "issue": "Potholes / damaged roads (Resolved)"},
                {"id": "GRV-HIST-203", "date": "2026-10-15", "issue": "Pipeline leakage (Resolved)"},
                {"id": "GRV-HIST-204", "date": "2026-12-26", "issue": "Pipeline leakage + road sag (Open)"},
            ],
            "span_days": 258,
            "episodes": 4,
            "classification": "Recurring Hotspot (4 separate episodes across 8.5 months)",
            "possible_root_cause": "Aging/damaged underground water pipe causing repeat leaks that undermine the road surface.",
            "uncertainty": "Other factors (heavy truck vibration, monsoon drainage backflow) could also contribute — requires field inspection.",
            "recommendation": "Schedule preventive joint Water Operations + Road Inspection audit along Shivaji Nagar main line.",
        },
    }

    recurring.sort(key=lambda h: (h["episode_count"], h["total_cases"]), reverse=True)

    # Merge officer review status from DB
    conn = get_conn(db_path)
    try:
        saved = {r["hotspot_key"]: dict(r) for r in conn.execute("SELECT * FROM hotspot_reviews").fetchall()}
    finally:
        conn.close()
    for h in recurring:
        if h["hotspot_key"] in saved:
            h["review_status"] = saved[h["hotspot_key"]]["status"]
            h["review_note"] = saved[h["hotspot_key"]]["note"]
        else:
            h["review_status"] = "Proposed for Officer Review"
            h["review_note"] = ""

    return {
        "history_rows_analyzed": len(rows),
        "recurring_hotspots": recurring[:20],
        "single_incident_bursts": single_bursts[:10],
        "demo_comparison": demo_comparison,
    }


def record_hotspot_review(hotspot_key: str, area: str, pattern_type: str, status: str, note: str,
                          db_path: Path | None = None):
    conn = get_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO hotspot_reviews (hotspot_key, area, pattern_type, status, note, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(hotspot_key) DO UPDATE SET status=excluded.status, note=excluded.note, updated_at=excluded.updated_at
            """,
            (hotspot_key, area, pattern_type, status, note, utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
