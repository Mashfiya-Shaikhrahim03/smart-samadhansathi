"""Extension 6 (extra): Cross-department root-cause hypothesis analysis.

Finds localities where multiple departments experience repeated problems across
separate dates (e.g., Water Supply + Roads and Infrastructure in the same area),
cites exact case IDs/dates/localities, states uncertainty, and proposes a
preventive inspection for human officer review only.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any


def _to_date(val: Any) -> date | None:
    if isinstance(val, date):
        return val
    if not val:
        return None
    s = str(val).strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None


def _hypothesis_for(sectors: set[str], locality: str) -> tuple[str, str]:
    s_low = {s.lower() for s in sectors}
    has_water = any("water" in s or "drain" in s or "sewer" in s for s in s_low)
    has_road = any("road" in s or "footpath" in s or "public works" in s for s in s_low)
    has_elec = any("electric" in s or "street light" in s or "lighting" in s for s in s_low)
    if has_water and has_road:
        return (
            f"Possible underground pipeline or drainage failure repeatedly damaging road surface in {locality}.",
            "Joint Water Supply + Public Works preventive inspection before next road resurfacing.",
        )
    if has_water and has_elec:
        return (
            f"Possible water seepage affecting underground electrical/streetlight infrastructure in {locality}.",
            "Joint Water Supply + Electricity safety inspection of affected conduits/poles.",
        )
    if has_road and has_elec:
        return (
            f"Possible corridor excavation/civil work disturbing both road surface and street lighting in {locality}.",
            "Coordinated Public Works + Electricity corridor inspection.",
        )
    return (
        f"Repeated multi-department issues observed in {locality} ({', '.join(sorted(sectors))}).",
        f"Joint preventive inspection across {', '.join(sorted(sectors))} for officer review.",
    )


def find_cross_department_hypotheses(
    rows: list[dict[str, Any]],
    categories: dict[str, dict[str, Any]] | None = None,
    min_span_days: int = 14,
    min_cases: int = 3,
) -> list[dict[str, Any]]:
    """Detect recurring cross-department hotspots separated from single-incident bursts."""
    cats = categories or {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in rows:
        loc = (r.get("locality") or r.get("broad_location_locality") or "").strip()
        if not loc:
            continue
        cid = r.get("category_id")
        cat = cats.get(cid) or {}
        sector = (
            r.get("category")
            or cat.get("category")
            or r.get("responsible_department")
            or cat.get("responsible_department")
            or r.get("department_id")
            or "Unknown"
        )
        dt = _to_date(r.get("date") or r.get("submission_date") or r.get("created_at"))
        if not dt:
            continue
        gid = str(r.get("grievance_id") or r.get("id") or "?")
        grouped[loc].append({"id": gid, "date": dt, "sector": str(sector), "locality": loc, "taluka": r.get("taluka") or r.get("broad_location_taluka") or ""})

    hypotheses: list[dict[str, Any]] = []
    for loc, items in grouped.items():
        sectors = {x["sector"] for x in items}
        if len(sectors) < 2 or len(items) < min_cases:
            continue
        dates = sorted(x["date"] for x in items)
        span_days = (dates[-1] - dates[0]).days
        if span_days < min_span_days:
            # Single-week burst across departments — not counted as recurring multi-month root cause
            continue
        hyp, proposal = _hypothesis_for(sectors, loc)
        items_sorted = sorted(items, key=lambda x: x["date"])
        hypotheses.append({
            "locality": loc,
            "sectors": sorted(sectors),
            "case_count": len(items_sorted),
            "span_days": span_days,
            "first_date": dates[0].isoformat(),
            "last_date": dates[-1].isoformat(),
            "cited_cases": [
                {"id": x["id"], "date": x["date"].isoformat(), "sector": x["sector"], "locality": x["locality"]}
                for x in items_sorted[:10]
            ],
            "hypothesis": hyp,
            "uncertainty": (
                "Uncertainty: Co-occurring reports over time indicate correlation, not proven causation. "
                "Requires on-site officer verification before assigning corrective work."
            ),
            "recommended_action": proposal,
            "review_status": "Proposed for officer review only (no automatic action taken)",
        })

    hypotheses.sort(key=lambda h: (len(h["sectors"]), h["case_count"], h["span_days"]), reverse=True)
    return hypotheses
