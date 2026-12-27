# Database setup (Supabase)

Run these files **in order** in the Supabase SQL Editor of a new project. Each one is safe to run again.

| Order | File | What it does |
|---|---|---|
| 1 | `01_base_schema.sql` | Tables for accounts, complaints, chats and the reference data; row level security; private `complaint-files` bucket |
| 2 | `02_officer_approval.sql` | Officer ID and approval status, officer policy, the official officer list (with two DEMO records) |
| 3 | `03_enforce_officer_approval.sql` | Trigger so only the backend can change role or approval, and approval needs a directory match |
| 4 | `04_allow_admin_role.sql` | Allows the `admin` account type |
| 5 | `05_cluster_alerts.sql` | Remembers which cluster and SLA alerts were already sent |
| 6 | `06_case_memory.sql` | pgvector table and `match_case_memory` function for the RAG search |

## Load the hackathon dataset (between steps 1 and 6)

`01` creates `department_directory`, `grievance_category_master` and `mock_grievance_history` **empty**.
Import the dataset files into them (Table Editor, then Import data from CSV), in this order:
departments, then categories, then the 800 history rows.

Then build the RAG index (needs `GEMINI_API_KEY`; it pauses to respect the free limit and can be stopped and restarted):

```
python scripts/build_case_memory.py
```

## Notes
- The DEMO officer records in `02` (`DEMO-WAT-001`, `DEMO-ELE-001`) are for testing. Delete them and add real ones from the admin page ("Official officer list") before real use.
- The app's backend uses the `service_role` key, which bypasses row level security, and filters by department in code.
- Files 01 to 05 were tested on a blank PostgreSQL 16 database. File 06 needs the pgvector extension, which Supabase provides; it is the same file already applied to the live project.