# Installation Guide — Smart SamadhanSathi

## Prerequisites
- **Python 3.11+** (tested on **Python 3.14.3**)
- **Git**
- Accounts/keys for Supabase, Groq, Gemini, Telegram (and optionally Langfuse & Twilio)

## Step 1: Prepare Runnable App Directory
See `01_Source_Code/Other_Files/RUN_FROM_STRUCTURE.md` to combine `Frontend/`, `Backend/`, `Database/sql/`, and sample data into one folder (`run_app/`).

## Step 2: Create Virtual Environment & Install Dependencies
```powershell
cd run_app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Step 3: Configure Secrets (Never Commit!)
Copy `01_Source_Code/Other_Files/.streamlit/secrets.toml.example` to `run_app/.streamlit/secrets.toml` and fill in your credentials as described in `Environment_Configuration.md`.

## Step 4: Database Setup (Optional New Extensions Schema)
- Base Supabase schema scripts are in `01_Source_Code/Database/sql/` (`00_read_me_first.md` → `06_case_memory.sql`).
- `07_extensions_schema.sql` is **optional** (RLS-hardened mirror DDL). The app runs without executing it using local SQLite (`data/policy_runtime.db`).

## Step 5: Run the Application
```powershell
streamlit run app.py
```
- Citizen & Officer portal: `http://localhost:8501`
- Admin portal: `http://localhost:8501/admin`

## Step 6: Run Automated Tests
```powershell
python -m pytest tests/test_extensions_suite.py tests/test_policy_engine.py -p no:cacheprovider -v
python -m tests.test_policy
```
