# Smart SamadhanSathi — Team Smart SamadhanSathi (HackFusion 4.0)

**Problem Statement:** Grievance Redressal · Maharashtra (Nanded District Demo)  
**Tagline:** Multilingual AI-Assisted Grievance Portal with Live Policy & Schema Updates

## Repository Structure (HackFusion 4.0 Submission Format)

| Folder | Contents |
|---|---|
| `01_Source_Code/Frontend/` | Streamlit entry point (`app.py`), `src/screens/` (Home, Citizen, Officer, Admin, Evidence Panel), `src/utils/` |
| `01_Source_Code/Backend/` | `src/agents/`, `src/services/` (all 7 extensions, RAG, duplicates, SLA, alerts, tracing), `src/databases/`, `scripts/`, `evaluate.py` |
| `01_Source_Code/Database/` | `sql/00_read_me_first.md` through `06_case_memory.sql` + optional RLS-hardened `07_extensions_schema.sql` (not required to run) |
| `01_Source_Code/Other_Files/` | `.streamlit/secrets.toml.example`, `requirements.txt`, `.gitignore`, `evaluation_results.csv`, `READINESS_REPORT.md`, `RUN_FROM_STRUCTURE.md` |
| `02_Documentation/` | `README.md`, `Project_Overview.pdf`, `Architecture_Diagram.png` |
| `03_Demo/Screenshots/` | 8 live screenshots: Home, Citizen Draft, Officer Dashboard, Admin Live Policy, Demo Tools, Telegram Alert & Langfuse Traces *(embedded in `03_Demo/Screenshots/README.md`)* |
| `04_Test_Cases/` | `Test_Cases.pdf` + `Sample_Test_Data/` (test suites, CSVs, `sample_photos/`, organizer `moc_data/`) |
| `05_Presentation/` | `Project_Presentation.pptx` |
| `06_Setup_Instructions/` | `Installation_Guide.md`, `Requirements.txt`, `Environment_Configuration.md` |

## All 7 HackFusion 4.0 Extensions Implemented

1. **Live Policy & Schema Changes** (`policy_engine.py`, Admin **Live policy updates** tab): V1 → V2 → V3 → V4 atomic swap, all 4 `invalid_V3` rejections, idempotent work orders, skippable `landmark`/`enum` follow-ups, 24,000/24,000 evaluation rows (0 errors).
2. **Prompt Injection & Adversarial Guard** (`security_guard.py`, `tracing.py`): English/Hindi/Marathi injection detection, RAG poisoning guard, officer warning banners, timeline logging, Langfuse PII masking.
3. **Department Dependencies & Hand-Off Loops** (`tasks.py`): Burst-pipe parallel/blocked linked tasks under one ID, closure lock, `A → B → A` loop breaker escalating to Senior Officer.
4. **Field Verification & Anti-Spoofing** (`evidence.py`, `evidence_store.py`, `evidence_panel.py`): Reused/cropped/GPS/time/blur checks; blocks `Resolved` for `before_after` categories until a human reviewer accepts.
5. **Silent Citizens & Poor Connectivity** (`offline_queue.py`): Resumable drafts, `"Simulate offline"` idempotent retry queue, `48h` (`12h` urgent, max 3) reminders, silence never closes a case.
6. **Recurring Hotspots & Root Causes** (`predict.py`, `history.py`, `root_cause.py`): Separates single-week bursts from recurring incidents; cross-department root-cause hypotheses for officer review only.
7. **Reopening & Escalating Missed Deadlines** (`escalation.py`, Admin **Demo tools** tab): Citizen `"Not solved"` reopens same ID; simulated clock escalates Duty → Supervisor → Senior → `human_intervention` using policy `escalation_hours`.

## Quick Verification Summary
- **`pytest tests/test_extensions_suite.py tests/test_policy_engine.py`** → **11/11 passed** (3.93s)
- **`python -m tests.test_policy`** → **11/11 passed**
- **`py_compile` across all `.py` files** → **46/46 passed (0 errors)**
- **Safety:** Zero AI/automatic code paths can set a case to `Resolved` or `Closed`; `citizen_id`, phone, email, Aadhaar, and PAN are protected.
- **No secrets committed.** `.streamlit/secrets.toml` and runtime SQLite DBs are strictly excluded.

## Limitations & External Credentials
- Tested on Python 3.14; should run on Python 3.11+.
- Automated browser click-through tests were not run (no browser automation MCP in environment); live Telegram delivery was mocked in unit tests.
- Specialist cells (`D021–D028`) are tracked in local SQLite (`data/policy_runtime.db`) until added to Supabase's `department_directory`.
- Requires Supabase, Groq, Gemini, Telegram, and optionally Langfuse/Twilio credentials in `.streamlit/secrets.toml` (see `06_Setup_Instructions/Environment_Configuration.md`).
