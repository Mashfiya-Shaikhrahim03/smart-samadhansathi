"""Measure how well the intake agent understands complaints.

python evaluate.py                          messy Marathi / Hindi / Hinglish cases
python evaluate.py --history 30             30 random records from the history data
python evaluate.py --file surprise.csv      any CSV with a complaint_text column
"""
import argparse
import csv
import random
import time

from backend.agents import intake
from backend.databases.config import supabase
from backend.databases.grievances import load_categories, load_localities
from backend.services.tracing import langfuse, new_trace_id

parser = argparse.ArgumentParser()
parser.add_argument("--file", default="backend/tests/messy_cases.csv")
parser.add_argument("--history", type=int, help="test N random history records")
parser.add_argument("--wait", type=float, default=12, help="seconds between cases (free API limits)")
args = parser.parse_args()

if args.history:
    rows = supabase.table("mock_grievance_history").select("*").execute().data
    cases = random.sample(rows, args.history)
else:
    with open(args.file, encoding="utf-8-sig", newline="") as f:
        cases = list(csv.DictReader(f))

# Note which model answered each case
used = []
original = intake.ask_json


def remember_model(system, user):
    raw, model, error = original(system, user)
    used.append(model)
    return raw, model, error


intake.ask_json = remember_model

categories, localities = load_categories(), load_localities()
score = {"category": [0, 0], "department": [0, 0], "locality": [0, 0], "sensitive cases caught": [0, 0]}
results = []


def same_place(a, b):
    clean = lambda x: (x or "").lower().replace(" town", "").replace("w", "v").replace(" ", "")
    return clean(a) == clean(b)


def mark(name, ok):
    score[name][0] += ok
    score[name][1] += 1
    return "ok" if ok else "WRONG"


for number, case in enumerate(cases, 1):
    text = case["complaint_text"]
    try:
        draft = intake.run_intake([{"role": "citizen", "text": text}], categories, localities, new_trace_id())
    except Exception as e:
        print(f"{number}. FAILED: {e}")
        results.append({"complaint": text, "error": str(e)})
        continue

    row = {"complaint": text, "model": used[-1], "got_category": draft["category_id"],
           "got_locality": draft["locality"], "urgency": draft["urgency"]}
    expected = categories.get(case.get("category_id"))
    if expected:
        row["category"] = mark("category", draft["category_id"] == expected["category_id"])
        row["department"] = mark("department", draft["department_id"] == expected["responsible_department_id"])
        if expected["sensitive"] or expected["identity_hiding"]:
            row["sensitive"] = mark("sensitive cases caught", draft["sensitive"])
    place = case.get("locality") or case.get("broad_location_locality")
    if place:
        row["place"] = mark("locality", same_place(draft["locality"], place))
    results.append(row)
    print(f"{number}/{len(cases)} category={row.get('category', '-')} place={row.get('place', '-')}  {text[:50]}")
    if number < len(cases):
        time.sleep(args.wait)

with open("backend/data/evaluation_results.csv", "w", encoding="utf-8-sig", newline="") as f:
    columns = ["complaint", "model", "category", "department", "place", "sensitive",
               "got_category", "got_locality", "urgency", "error"]
    writer = csv.DictWriter(f, fieldnames=columns)
    writer.writeheader()
    writer.writerows(results)

print("\n===== SCORE =====")
for name, (right, total) in score.items():
    if total:
        print(f"{name:24} {right}/{total}  ({100 * right // total}%)")
failed = sum("error" in r for r in results)
if failed:
    print(f"{failed} cases failed with an error and are not counted above")
print("Models used:", {m: used.count(m) for m in set(used)})
print("Details saved in backend/data/evaluation_results.csv")
langfuse().flush()