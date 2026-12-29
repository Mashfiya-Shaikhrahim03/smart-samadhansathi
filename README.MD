# JanMitra AI · Smart SamadhanSathi

**Listens clearly. Understands carefully. Routes responsibly.**  
*Team SPARTANS · HackFusion 4.0 · Government of Maharashtra (Nanded District Demo)*

A multilingual, **8-agent LangGraph** grievance redressal **Civic Command Center** built with a **FastAPI** modular monolith backend and a **Black & Cream editorial single-page web application** — with **all 7 required HackFusion 4.0 extensions** implemented end to end.

---

## Project Structure (Strictly 2 Project Folders: `backend/` and `frontend/`)

```
SAMADHAN_SATHI/
├── app.py                        # Launches FastAPI + Black & Cream SPA on http://localhost:8000
├── requirements.txt
├── README.md
├── .gitignore
├── backend/
│   ├── api/main.py               # Versioned REST API (/api/v1/*) + SPA static server
│   ├── agents/
│   │   ├── workflow.py           # 8-agent LangGraph StateGraph (typed shared state)
│   │   ├── intake.py             # Conversational multilingual intake + safety backstop
│   │   └── policy.py             # Deterministic policy gate
│   ├── databases/                # Supabase auth, grievances, officers, chats
│   ├── services/                 # All 7 extension engines + RAG, duplicates, alerts, tracing
│   ├── data/                     # raw/ CSVs (20 depts, 30 categories, 800 history rows)
│   ├── mock_data/                # HackFusion 4.0 V2/V3/V4 + invalid_V3 snapshots
│   ├── sql/                      # 01_base_schema.sql .. 07_hackfusion_extensions.sql
│   ├── scripts/                  # RAG index builder, SLA cron, Telegram setup
│   ├── tests/                    # test_extensions.py, test_policy.py, eval CSVs
│   └── evaluate.py
└── frontend/
    ├── index.html                # Semantic SPA shell (Libre Baskerville + Inter + JetBrains Mono + Chart.js)
    ├── styles.css                # Architectural Obsidian Black (#0F0F0E) & Warm Cream (#F6F1E7) system
    └── js/
        ├── app.js                # SPA router + persistent navbar + language switcher
        ├── api.js                # REST client, toasts & semantic badges
        ├── i18n.js               # English, मराठी, हिंदी, తెలుగు translations
        └── views/
            ├── home.js           # Hero + animated Citizen / Staff -> Officer|Admin Shutter Login
            ├── citizen.js        # Conversational chat, voice mic, draft confirmation, tracker, offline queue
            ├── officer.js        # Command center queue, KPI strip, slide-over case detail drawer
            ├── observability.js  # 8-agent LangGraph visual trace explorer + Langfuse status
            ├── admin.js          # Chart.js analytics, officer approvals, security log, work orders/outbox
            └── extensions.js     # Interactive 7-extension HackFusion 4.0 Demo Lab
```

---

## Quick Start (Local)

```powershell
# Activate your virtual environment (e.g. hack\)
python -m pip install -r requirements.txt

# Launch the full-stack JanMitra AI server (FastAPI + Black & Cream SPA)
python app.py
```

Open **http://localhost:8000** in your browser.  
API interactive docs: **http://localhost:8000/docs**

---

## All 8 LangGraph Agents (`backend/agents/workflow.py`)
1. **Intake Agent** — Language detection (EN/MR/HI/TE), location extraction, prompt-injection shield & PII redaction.
2. **Classification Agent** — Category Master mapping, safety keyword override, calibrated confidence & missing fields.
3. **RAG / Context Agent** — Precedent retrieval with exact source citations (`mock_grievance_history.csv` / pgvector); skips external lookup for protected cases.
4. **Duplicate Detection Agent** — Links related open complaints without merging or deleting individual citizen IDs.
5. **Policy & Compliance Gate** — Deterministic gate enforcing active `V1–V4` rules, `sensitive`, `identity_hiding`, local taluka rules, and machine-readable `rule_ids`.
6. **Priority & SLA Agent** — Estimates urgency & SLA risk from severity, safety sensitivity, affected population, and active SLA rules (never raw complaint count alone).
7. **Department Routing Agent** — Matches category + taluka to the department directory & duty officer.
8. **Action & Workflow Agent** — Creates mock work orders, queues masked notifications in the local outbox, and persists the full audit trail. *(No private chain-of-thought is ever exposed.)*

---

## All 7 Required HackFusion 4.0 Extensions (`/extensions`)
1. **Live Policy & Schema Changes (`V1 → V2 → V3 → V4`)** — Zero-restart atomic activation, rejects all 4 `invalid_V3/*.csv` errors with exact row & cause, idempotent re-import, live re-evaluation of `GRV-HF-001`, follow-up schema form, and zero-LLM batch validation of all 24,000 `policy_cases.csv` rows.
2. **Adversarial Inputs & Prompt Injection** — Blocks rule overrides, admin-access escalation, unauthorized closure, and data exfiltration across both complaints and retrieved RAG cases; masks phone, email, Aadhaar, and PAN.
3. **Department Dependencies & Hand-off Loops** — Linked parallel/blocked task DAG under `GRV-HF-003`, transfer audit history, `A → B → A` loop breaker escalating to Senior Officer, and parent-case closure lock.
4. **Field Verification & Anti-Spoofing** — Pure Pillow + NumPy 64-bit dHash reuse check, multi-scale cropped-copy detection, change-region analysis, and EXIF timestamp/GPS/editor checks; missing metadata never proves cheating; AI never auto-proves repair.
5. **Silent Citizens & Poor Connectivity** — Unfinished draft save/resume, offline idempotent submission queue (retry always creates exactly 1 grievance ID), reminders & urgent human-attention flags; silence never closes a case.
6. **Recurring Hotspots & Possible Root Causes** — Separates single-week bursts from chronic multi-month recurrences across 800 real history rows, cites case IDs/dates, explains uncertainty, and proposes preventive inspections.
7. **Reopening & Escalating Missed Deadlines** — Citizen dispute reopens the same ID (`GRV-HF-007`), simulated clock advances `Duty Officer → Supervisor → Senior Officer → Human Intervention`, each trigger processed once.

---

## Key REST API Endpoints (`/api/v1/*`)
- `GET /api/v1/health` · `GET /api/v1/departments`
- `POST /api/v1/auth/login` · `POST /api/v1/auth/register`
- `POST /api/v1/intake/messages` · `POST /api/v1/intake/transcribe`
- `POST /api/v1/grievances` · `GET /api/v1/grievances/{id}` · `GET /api/v1/grievances/{id}/timeline`
- `POST /api/v1/grievances/{id}/actions` · `POST /api/v1/grievances/{id}/confirm` · `POST /api/v1/grievances/{id}/disputes` · `POST /api/v1/grievances/{id}/escalate`
- `GET /api/v1/officer/queue` · `GET /api/v1/admin/analytics` · `GET /api/v1/agents/runs`
- `/api/v1/policy/*` · `/api/v1/security/*` · `/api/v1/tasks/*` · `/api/v1/verification/*` · `/api/v1/offline/*` · `/api/v1/hotspots/*` · `/api/v1/escalations/*`

---

## Verified Test Results
- FastAPI `TestClient` smoke test: Health, SPA static assets, 8-agent LangGraph pipeline with prompt-injection block, and all 7 extension APIs → **passed**
- `python -m pytest backend/tests/test_extensions.py -v` → **9/9 passed** (includes all 24,000 `policy_cases.csv` rows & all 4 `invalid_V3` files)
- `python -m backend.tests.test_policy` → **11/11 passed**

## Limitations & Transparent Notice
- All datasets, webhooks, notifications, and demo accounts are **synthetic demo data (Nanded district)** — no real people are contacted.
- Node.js/npm is not required in this environment; the frontend is a zero-build modern ES-module SPA served directly by FastAPI.
- Demo buttons on the Home shutter are clearly labelled local demo sessions; real authentication uses Supabase Auth when configured in `.streamlit/secrets.toml`.
- Real Langfuse trace links depend on your configured Langfuse Cloud project visibility (no public URL is ever fabricated).
