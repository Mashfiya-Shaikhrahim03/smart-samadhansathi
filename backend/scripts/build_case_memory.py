"""One-time job: build the Case Memory index.

Reads every row of mock_grievance_history, turns it into a vector with Gemini and saves it in
case_memory. Safe to stop and run again: rows that are already done are skipped.

Run from the project root (where .streamlit/secrets.toml is), after running case_memory.sql in Supabase:
    python scripts/build_case_memory.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.databases.config import supabase  # noqa: E402
from backend.services.memory import embed, history_text  # noqa: E402

BATCH = 50


def all_rows(table: str, columns: str) -> list:
    rows, start = [], 0
    while True:
        page = supabase.table(table).select(columns).range(start, start + 999).execute().data
        rows += page
        if len(page) < 1000:
            return rows
        start += 1000


def with_retry(task, tries=6):
    for attempt in range(tries):
        try:
            return task()
        except Exception as e:  # rate limit or a short network problem
            if "secrets has no key" in str(e) or "API key" in str(e) or "API_KEY_INVALID" in str(e):
                raise SystemExit(f"Stopped: {e}\nAdd a valid GEMINI_API_KEY to .streamlit/secrets.toml, then run again.")
            wait = 35 if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e) else 5 * (attempt + 1)  # free tier: ~100 per minute
            print(f"  problem ({str(e)[:80]}). waiting {wait}s and trying again")
            time.sleep(wait)
    raise SystemExit("Stopped. Run the script again to continue where it stopped.")


def main():
    history = all_rows("mock_grievance_history", "grievance_id, subcategory, complaint_text, broad_location_locality")
    done = {r["grievance_id"] for r in all_rows("case_memory", "grievance_id")}
    todo = [r for r in history if r["grievance_id"] not in done]
    print(f"{len(history)} past cases, {len(done)} already done, {len(todo)} to do")

    for start in range(0, len(todo), BATCH):
        part = todo[start:start + BATCH]
        vectors = with_retry(lambda: embed([history_text(r) for r in part], "RETRIEVAL_DOCUMENT"))
        rows = [{"grievance_id": r["grievance_id"], "embedding": v} for r, v in zip(part, vectors)]
        with_retry(lambda: supabase.table("case_memory").upsert(rows).execute())
        print(f"  saved {min(start + BATCH, len(todo))} of {len(todo)}")
        time.sleep(35)  # stays under the free limit of about 100 embeddings per minute

    total = len(all_rows("case_memory", "grievance_id"))
    print(f"Done. case_memory now has {total} of {len(history)} cases.")


if __name__ == "__main__":
    main()