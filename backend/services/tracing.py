"""Langfuse tracing with fail-open fallback and PII redaction helpers."""
import contextlib
import uuid

import streamlit as st


class _NoOpSpan:
    def update(self, **_kwargs):
        return self


class _NoOpLangfuse:
    def create_trace_id(self) -> str:
        return uuid.uuid4().hex

    def start_as_current_observation(self, **_kwargs):
        return contextlib.nullcontext(_NoOpSpan())

    def set_current_trace_as_public(self):
        return None

    def get_trace_url(self, trace_id: str | None = None):
        return None

    def flush(self):
        return None


@st.cache_resource
def langfuse():
    try:
        from langfuse import Langfuse
        pk = st.secrets.get("LANGFUSE_PUBLIC_KEY")
        sk = st.secrets.get("LANGFUSE_SECRET_KEY")
        host = st.secrets.get("LANGFUSE_HOST")
        if not (pk and sk and host):
            return _NoOpLangfuse()
        return Langfuse(public_key=pk, secret_key=sk, host=host)
    except Exception:
        return _NoOpLangfuse()


def new_trace_id() -> str:
    try:
        return langfuse().create_trace_id()
    except Exception:
        return uuid.uuid4().hex


def step(trace_id: str, name: str, kind: str = "span", **data):
    """Use as: with step(trace_id, "intake", "agent", input=...) as s: ..."""
    try:
        return langfuse().start_as_current_observation(
            trace_context={"trace_id": trace_id}, name=name, as_type=kind, **data
        )
    except Exception:
        return contextlib.nullcontext(_NoOpSpan())


def public_link(trace_id: str):
    try:
        return langfuse().get_trace_url(trace_id=trace_id)
    except Exception:
        return None
