"""Case Memory (RAG): find similar past cases in the Mock Grievance History.

Plain retrieval, no AI decision. The results are supporting evidence for the officer only.
They never change a category, priority, policy decision or status.
"""
import re

import numpy as np
import streamlit as st
from google import genai
from google.genai import types

from src.databases.config import supabase

EMBED_MODEL = "gemini-embedding-001"
DIMENSIONS = 768  # must match vector(768) in case_memory.sql

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?(?:\d[\s-]?){9}\d(?!\d)")


def hide_contact(text) -> str:
    """Remove phone numbers and emails typed inside a complaint."""
    return PHONE.sub("[phone hidden]", EMAIL.sub("[email hidden]", text or ""))


def history_text(row: dict) -> str:
    """The text that represents one past case. The build script and the search use the same recipe."""
    return f"{row['subcategory']}. {row['complaint_text']} Location: {row['broad_location_locality']}"


def embed(texts: list, task: str) -> list:
    """Turn texts into unit-length vectors. task: RETRIEVAL_DOCUMENT (history) or RETRIEVAL_QUERY (a new complaint)."""
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    res = client.models.embed_content(
        model=EMBED_MODEL, contents=texts,
        config=types.EmbedContentConfig(task_type=task, output_dimensionality=DIMENSIONS),
    )
    vectors = np.array([e.values for e in res.embeddings], dtype=float)
    return (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).tolist()  # shortened vectors need normalising


def days_to_resolve(row: dict):
    try:
        from datetime import date
        return (date.fromisoformat(row["resolution_date"]) - date.fromisoformat(row["submission_date"])).days
    except (TypeError, ValueError, KeyError):
        return None


def find_similar(problem: str, description: str, department_id: str | None = None, k: int = 3, embedder=embed) -> list:
    """Top-k similar past cases, best first. Returns [] if anything fails, so it never blocks the app.
    Sensitive cases keep their text hidden."""
    query = f"{problem}. {hide_contact(description)}".strip()
    if len(query) < 5:
        return []
    try:
        vector = embedder([query], "RETRIEVAL_QUERY")[0]
        rows = supabase.rpc("match_case_memory", {"query_embedding": vector, "match_count": k,
                                                  "only_department": department_id}).execute().data
    except Exception:
        return []
    for row in rows:
        row["days_to_resolve"] = days_to_resolve(row)
        if row["sensitive"] or row["identity_hiding"]:
            row["complaint_text"] = None
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def find_similar_cached(problem: str, description: str, department_id: str | None, k: int = 3) -> list:
    """Same as find_similar, remembered for an hour so reopening a complaint costs nothing."""
    return find_similar(problem, description, department_id, k)