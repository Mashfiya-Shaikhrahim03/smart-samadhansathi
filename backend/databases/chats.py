"""Saved conversations of a citizen."""
from datetime import datetime, timezone

from backend.databases.config import supabase


def save_chat(chat_id: str, citizen_id: str, messages: list, draft: dict | None,
              trace_id: str, grievance_id: int | None = None):
    first = next((m["text"] for m in messages if m["role"] == "citizen"), "New chat")
    supabase.table("chats").upsert({
        "id": chat_id,
        "citizen_id": citizen_id,
        "title": first.replace("\n", " ")[:35],
        "messages": messages,
        "draft": draft,
        "trace_id": trace_id,
        "grievance_id": grievance_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).execute()


def my_chats(citizen_id: str) -> list:
    return (
        supabase.table("chats")
        .select("*")
        .eq("citizen_id", citizen_id)  # the service key skips RLS, so filter here
        .order("updated_at", desc=True)
        .limit(20)
        .execute()
        .data
    )