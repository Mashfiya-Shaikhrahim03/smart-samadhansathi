# """Langfuse tracing. All steps of one complaint go into one trace."""
# import streamlit as st
# from langfuse import Langfuse


# @st.cache_resource
# def langfuse():
#     return Langfuse(
#         public_key=st.secrets["LANGFUSE_PUBLIC_KEY"],
#         secret_key=st.secrets["LANGFUSE_SECRET_KEY"],
#         host=st.secrets["LANGFUSE_HOST"],
#     )


# def new_trace_id() -> str:
#     return langfuse().create_trace_id()


# def step(trace_id: str, name: str, kind: str = "span", **data):
#     """Use as: with step(trace_id, "intake", "agent", input=...) as s: ..."""
#     return langfuse().start_as_current_observation(
#         trace_context={"trace_id": trace_id}, name=name, as_type=kind, **data
#     )


# def public_link(trace_id: str):
#     try:
#         return langfuse().get_trace_url(trace_id=trace_id)
#     except Exception:
#         return None

"""Langfuse tracing. All steps of one complaint go into one trace."""
import streamlit as st
from langfuse import Langfuse


@st.cache_resource
def langfuse():
    return Langfuse(
        public_key=st.secrets["LANGFUSE_PUBLIC_KEY"],
        secret_key=st.secrets["LANGFUSE_SECRET_KEY"],
        host=st.secrets["LANGFUSE_HOST"],
    )


def new_trace_id() -> str:
    return langfuse().create_trace_id()


def step(trace_id: str, name: str, kind: str = "span", **data):
    """Use as: with step(trace_id, "intake", "agent", input=...) as s: ...
    Masks phone numbers, emails, Aadhaar, and PAN before sending data to Langfuse."""
    from src.services.security_guard import mask_for_trace
    safe_data = mask_for_trace(data)
    return langfuse().start_as_current_observation(
        trace_context={"trace_id": trace_id}, name=name, as_type=kind, **safe_data
    )


def public_link(trace_id: str):
    try:
        return langfuse().get_trace_url(trace_id=trace_id)
    except Exception:
        return None
