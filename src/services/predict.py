"""Predictive intelligence: which open complaints will probably miss their deadline, and which problems will probably come back.

Plain statistics on the Mock Grievance History, no black box. Every score comes with the reasons, so an officer (or a judge) can check it.
It only warns. It never changes a complaint's priority, department or status.

Breach: among past cases of the same category (and taluka when there are enough), look only at those that were still unresolved after
the same number of days as this case. How many of them ended up later than the SLA?  p = (late + 1) / (still unresolved + 2).
Past cases that are still open today are left out (we do not know how they end), so the numbers are based on cases with a known result.
Two small, stated adjustments: nobody has started yet after half of the SLA (+10%), and the department already has many open cases (+5%).
"""
from datetime import date, datetime, timedelta

MIN_POOL = 8        # smallest group of similar past cases we trust
LIKELY = 0.70       # at or above: "likely to breach" alert
WATCH = 0.55        # at or above: "watch"
MIN_ELAPSED = 0.25  # no prediction before a quarter of the SLA has passed (at the start it is only the average)
BACKLOG = 8         # open cases in the department that count as "busy"
INCIDENT_GAP = 7    # reports within 7 days of each other are one incident
RECUR_DAYS = 365


def _day(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if "T" in str(value) else date.fromisoformat(str(value))


def build_model(history: list, today: date) -> dict:
    """history rows: category_id, department_id, taluka, submission_date, resolution_date (or None), sla_days.
    Returns a list of cases with their length in days: done=True when resolved, otherwise the age so far (still open)."""
    cases = []
    for h in history:
        start, end = _day(h["submission_date"]), _day(h.get("resolution_date"))
        if start is None:
            continue
        done = end is not None
        cases.append({"category_id": h["category_id"], "department_id": h.get("department_id"), "taluka": h.get("taluka"),
                      "sla": int(h.get("sla_days") or 7), "done": done,
                      "days": (end - start).days if done else (today - start).days})
    return {"cases": cases}


def _pool(model, category_id, taluka, department_id):
    c = model["cases"]
    for label, rows in (("same category and taluka", [x for x in c if x["category_id"] == category_id and x["taluka"] == taluka]),
                        ("same category", [x for x in c if x["category_id"] == category_id]),
                        ("same department", [x for x in c if department_id and x["department_id"] == department_id]),
                        ("all past cases", c)):
        if len(rows) >= MIN_POOL:
            return label, rows
    return "all past cases", c


def _late_and_open(rows, elapsed):
    """(still unresolved after `elapsed` days, of those how many ended up later than their SLA). Unknown cases are left out."""
    still = late = 0
    for x in rows:
        if x["done"]:
            if x["days"] > elapsed:
                still += 1
                late += x["days"] > x["sla"]
    return still, late


def breach_risk(model: dict, row: dict, sla_days: int, elapsed_days: float, backlog: int = 0) -> dict:
    """row: category_id, taluka, department_id, status. Returns {"p", "level", "reasons", "n", "basis"}."""
    label, rows = _pool(model, row["category_id"], row.get("taluka"), row.get("department_id"))
    still, late = _late_and_open(rows, int(elapsed_days))
    if still < 3:                                    # too few comparable cases: fall back to all of the group
        still, late = _late_and_open(rows, 0)
    p = (late + 1) / (still + 2)
    reasons = [f"{late} of {still} similar past cases ({label}) that were still unresolved after {int(elapsed_days)} day(s) ended up later than their deadline"]
    fraction = elapsed_days / sla_days if sla_days else 1
    if row.get("status") == "Submitted" and fraction >= 0.5:
        p += 0.10
        reasons.append(f"{fraction:.0%} of the {sla_days}-day deadline has passed and nobody has started (+10%)")
    if backlog >= BACKLOG:
        p += 0.05
        reasons.append(f"the department already has {backlog} open cases (+5%)")
    p = round(min(p, 0.99), 2)
    level = "likely" if p >= LIKELY else "watch" if p >= WATCH else "low"
    return {"p": p, "level": level, "reasons": reasons, "n": still, "basis": label}


def predict_open(rows: list, categories: dict, model: dict, now: datetime) -> list:
    """Open complaints that will probably miss the deadline but have not missed it yet, most risky first.
    rows: grievances (id, category_id, department_id, taluka, status, created_at, effective_sla_days)."""
    open_rows = [r for r in rows if r["status"] in ("Submitted", "In Progress")]
    backlog = {}
    for r in open_rows:
        backlog[r.get("department_id")] = backlog.get(r.get("department_id"), 0) + 1
    out = []
    for r in open_rows:
        sla = r.get("effective_sla_days") or (categories.get(r["category_id"]) or {}).get("sla_days") or 7
        created = r["created_at"]
        created = datetime.fromisoformat(created.replace("Z", "+00:00")) if isinstance(created, str) else created
        elapsed = (now - created).total_seconds() / 86400
        if elapsed >= sla or elapsed < sla * MIN_ELAPSED:    # already late (the normal SLA alert handles it) or too early
            continue
        found = breach_risk(model, r, sla, elapsed, backlog.get(r.get("department_id"), 0))
        if found["level"] != "low":
            out.append({"row": r, "sla": sla, "left_days": round(sla - elapsed, 1), **found})
    return sorted(out, key=lambda x: -x["p"])


def prediction_message(items: list, department: str, categories: dict) -> str:
    """One Telegram message. No citizen details."""
    lines = [f"🔮 PREDICTED SLA BREACH: act before the deadline ({len(items)} complaint{'s' if len(items) > 1 else ''})",
             f"Department: {department}"]
    for x in items[:10]:
        r = x["row"]
        problem = (categories.get(r["category_id"]) or {}).get("subcategory") or "Complaint"
        lines.append(f"• GRV-{r['id']:06d} {problem}, {r.get('locality') or ''}: {x['p']:.0%} chance of missing the deadline, "
                     f"{max(x['left_days'], 0):.1f} day(s) left")
        lines.append(f"   why: {x['reasons'][0]}")
    if len(items) > 10:
        lines.append(f"and {len(items) - 10} more")
    lines.append("This is a prediction from past cases, not a missed deadline. Please assign or speed these up today.")
    return "\n".join(lines)


# ---------- recurrence ----------
def incidents(rows: list) -> list:
    """Group reports of one (category, locality) into incidents: reports within INCIDENT_GAP days of each other are ONE incident.
    rows: id, category_id, locality, date. Returns [{"category_id","locality","start","ids"}] oldest first."""
    groups = {}
    for r in sorted(rows, key=lambda r: r["date"]):
        groups.setdefault((r["category_id"], r["locality"]), []).append(r)
    out = []
    for (cat, loc), items in groups.items():
        current = None
        for r in items:
            if current and (r["date"] - current["end"]).days <= INCIDENT_GAP:
                current["ids"].append(r["id"]); current["end"] = r["date"]
            else:
                current = {"category_id": cat, "locality": loc, "start": r["date"], "end": r["date"], "ids": [r["id"]]}
                out.append(current)
    return sorted(out, key=lambda i: i["start"])


def recurrence(rows: list, today: date, categories: dict | None = None) -> list:
    """Problems that keep coming back in the same place: 2 or more separate incidents within the last year.
    3 or more = 'recurring', 2 = 'possible'. Several reports of ONE incident are not recurrence.
    Returns [{"category_id","locality","level","incidents":[{"start","ids"}],"text"}]."""
    categories = categories or {}
    by_key = {}
    for i in incidents(rows):
        if (today - i["start"]).days <= RECUR_DAYS:
            by_key.setdefault((i["category_id"], i["locality"]), []).append(i)
    out = []
    for (cat, loc), items in by_key.items():
        if len(items) < 2:
            continue
        level = "recurring" if len(items) >= 3 else "possible"
        name = (categories.get(cat) or {}).get("subcategory") or cat
        spans = "; ".join(f"{i['start']:%d %b %Y} ({', '.join('GRV-' + str(x) if not str(x).startswith('GRV') else str(x) for x in i['ids'][:4])})" for i in items)
        sure = ("Several separate incidents over months point to an underlying cause." if level == "recurring"
                else "Two incidents could be chance; one more would confirm a pattern.")
        out.append({"category_id": cat, "locality": loc, "level": level, "count": len(items), "incidents": items,
                    "text": f"{name} in {loc}: {len(items)} separate incidents: {spans}. {sure} "
                            "Suggestion for officer review: a preventive inspection of the site. Nothing has been ordered automatically."})
    return sorted(out, key=lambda x: -x["count"])


def backtest(model_rows: list, at_fraction: float = 0.4, folds: int = 5) -> dict:
    """How good are the predictions? Hide each resolved case in turn (5 folds), predict at 40% of its SLA, compare with what happened."""
    resolved = [h for h in model_rows if h.get("resolution_date")]
    today = max(_day(h["submission_date"]) for h in model_rows)
    hits = flagged = flagged_late = late_total = 0
    for k in range(folds):
        test = [h for i, h in enumerate(resolved) if i % folds == k]
        train = [h for h in model_rows if h not in test]
        model = build_model(train, today)
        for h in test:
            sla = int(h["sla_days"])
            elapsed = sla * at_fraction
            actual_days = (_day(h["resolution_date"]) - _day(h["submission_date"])).days
            if actual_days <= elapsed:          # was already done at that moment: nothing to predict
                continue
            r = breach_risk(model, {"category_id": h["category_id"], "taluka": h["taluka"], "department_id": h["department_id"],
                                    "status": "In Progress"}, sla, elapsed)
            late = actual_days > sla
            late_total += late
            hit = (r["level"] != "low") == late
            hits += hit
            flagged += r["level"] != "low"
            flagged_late += (r["level"] != "low") and late
    n = sum(1 for h in resolved if (_day(h["resolution_date"]) - _day(h["submission_date"])).days > int(h["sla_days"]) * at_fraction)
    return {"tested": n, "correct": hits, "accuracy": round(hits / n, 2) if n else None,
            "flagged": flagged, "flagged_that_were_late": flagged_late,
            "precision": round(flagged_late / flagged, 2) if flagged else None,
            "recall": round(flagged_late / late_total, 2) if late_total else None}