"""Check every department for complaints close to (or past) their SLA deadline and send the WhatsApp alerts.
Each complaint is announced only once per stage, so it is safe to run as often as you like.

Run from the project root:   python scripts/check_sla.py
To run it by itself every 30 minutes (so nobody has to open the dashboard), schedule this command with
Windows Task Scheduler (or cron on Linux / a GitHub Actions schedule)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.databases.config import supabase  # noqa: E402
from backend.databases.grievances import OFFICER_COLUMNS, load_categories, load_departments  # noqa: E402
from backend.services.alerts import alert_sla  # noqa: E402


def main():
    names = {department_id: name for name, department_id in load_departments().items()}
    rows = (supabase.table("grievances").select(OFFICER_COLUMNS)
            .in_("status", ["Submitted", "In Progress"]).execute().data)
    categories = load_categories()
    print(f"{len(rows)} open complaints")
    for department_id, name in names.items():
        mine = [r for r in rows if r["department_id"] == department_id]
        if not mine:
            continue
        for result in alert_sla(mine, name, categories):
            print(f"{name}: {result['stage']} {['GRV-%06d' % n for n in result['ids']]} "
                  f"-> {'sent' if result['sent'] else 'NOT sent: ' + str(result['info'])}")
    print("Done.")


if __name__ == "__main__":
    main()