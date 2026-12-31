"""Mock Grievance History, read once and kept for 10 minutes, for the predictions."""
from datetime import datetime, timezone

import streamlit as st

from src.databases.config import supabase
from src.services.predict import build_model

COLUMNS = ("grievance_id, category_id, department_id, broad_location_taluka, broad_location_locality, "
           "submission_date, resolution_date, sla_days")


@st.cache_data(ttl=600)
def history_rows() -> list:
    rows = supabase.table("mock_grievance_history").select(COLUMNS).execute().data
    return [{**r, "taluka": r["broad_location_taluka"], "locality": r["broad_location_locality"]} for r in rows]


def model():
    return build_model(history_rows(), datetime.now(timezone.utc).date())