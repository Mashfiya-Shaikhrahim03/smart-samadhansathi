"""Case Memory (RAG): find similar past cases in the Mock Grievance History.

Plain retrieval, no AI decision. The results are supporting evidence for the officer only.
They never change a category, priority, policy decision or status.
"""
import re

import numpy as np
import streamlit as st
from google import genai
from google.genai import types

EMBED_MODEL = "gemini-embedding-001"
DIMENSIONS = 768  # must match vector(768) in backend/sql/06_case_memory.sql

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?(?:\d[\s-]?){9}\d(?!\d)")


def hide_contact(text) -> str:
    """Remove emails, Aadhaar, PAN, and phone numbers typed inside a complaint."""
    cleaned = text or ""
    cleaned = EMAIL.sub("[email hidden]", cleaned)
    cleaned = AADHAAR.sub("[id hidden]", cleaned)
    cleaned = PAN.sub("[pan hidden]", cleaned)
    cleaned = PHONE.sub("[phone hidden]", cleaned)
    return cleaned


def history_text(row: dict) -> str:
    """The text that represents one past case. The build script and the search use the same recipe."""
    return f"{row['subcategory']}. {row['complaint_text']} Location: {row['broad_location_locality']}"


@st.cache_resource
def _gemini_embed_client():
    return genai.Client(api_key=st.secrets["GEMINI_API_KEY"])


def embed(texts: list, task: str) -> list:
    """Turn texts into unit-length vectors. task: RETRIEVAL_DOCUMENT, RETRIEVAL_QUERY, or SEMANTIC_SIMILARITY."""
    client = _gemini_embed_client()
    res = client.models.embed_content(
        model=EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task, output_dimensionality=DIMENSIONS),
    )
    vectors = np.array([e.values for e in res.embeddings], dtype=float)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (vectors / norms).tolist()


def days_to_resolve(row: dict):
    try:
        from datetime import date
        return (date.fromisoformat(row["resolution_date"]) - date.fromisoformat(row["submission_date"])).days
    except (TypeError, ValueError, KeyError):
        return None


def find_similar(problem: str, description: str, department_id: str | None = None, k: int = 3,
                 embedder=embed, sensitive: bool = False) -> list:
    """Top-k similar past cases, best first. Returns [] if anything fails or case is sensitive.
    Sensitive/identity-hiding cases never send complaint text to the external embedding API."""
    if sensitive:
        return []
    query = f"{problem}. {hide_contact(description)}".strip()
    if len(query) < 5:
        return []
    try:
        from backend.databases.config import supabase
        vector = embedder([query], "RETRIEVAL_QUERY")[0]
        rows = supabase.rpc("match_case_memory", {"query_embedding": vector, "match_count": k,
                                                  "only_department": department_id}).execute().data
    except Exception:
        return []
    for row in rows:
        row["days_to_resolve"] = days_to_resolve(row)
        if row.get("sensitive") or row.get("identity_hiding"):
            row["complaint_text"] = None
        else:
            row["complaint_text"] = hide_contact(row.get("complaint_text"))
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def find_similar_cached(problem: str, description: str, department_id: str | None,
                        k: int = 3, sensitive: bool = False) -> list:
    """Same as find_similar, remembered for an hour so reopening a complaint costs nothing."""
    return find_similar(problem, description, department_id, k, sensitive=sensitive)
