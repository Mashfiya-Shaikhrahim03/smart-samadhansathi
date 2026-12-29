"""Entrypoint launcher for JanMitra AI / Smart SamadhanSathi (FastAPI + Modern Black & Cream SPA).

Run locally:
    python app.py
or:
    python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("backend.api.main:app", host="127.0.0.1", port=8000, reload=True)
