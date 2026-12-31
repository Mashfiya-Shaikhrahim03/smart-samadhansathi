"""Officer panel: check the before/after photos of a repair, then let a human decide."""
from datetime import datetime

import streamlit as st

from src.services import evidence as E
from src.services import evidence_store as store

ICON = {E.MATCHED: "✅", E.SUSPICIOUS: "🚩", E.UNCERTAIN: "❔"}
LABEL = {"plausible": "🟢 Plausible repair (a person must still confirm)",
         "needs_review": "🔴 Needs human review",
         "needs_more_evidence": "🟠 Needs more evidence"}
DECISION = {"accepted": "accepted as repair evidence", "rejected": "rejected", "more_evidence": "more evidence requested"}


def needs_evidence(category: dict) -> bool:
    """Only categories whose ACTIVE policy says evidence_mode = before_after (V3 and V4) need photos before resolving."""
    return (category or {}).get("evidence_mode") == "before_after"


def can_resolve(row: dict, category: dict) -> tuple[bool, str]:
    """Used by the status form: a repair that needs photo evidence cannot be marked Resolved until a person has accepted it."""
    if not needs_evidence(category):
        return True, ""
    case = f"GRV-{row['id']:06d}"
    if store.accepted(case):
        return True, ""
    return False, "This category needs before/after photo evidence. Check the photos below and have a reviewer accept them first."


def _show(entry: dict):
    st.markdown(LABEL[entry["verdict"]])
    for c in entry["checks"]:
        st.write(f"{ICON[c['status']]} **{c['check']}**: {c['text']}")
    if entry.get("changes"):
        st.caption("What changed: " + entry["changes"])
    st.caption(entry["summary"])
    rv = entry.get("review")
    if rv:
        st.success(f"Reviewer {rv['by']} {DECISION[rv['decision']]}" + (f": {rv['comment']}" if rv["comment"] else "")
                   + f" ({rv['at'][:16].replace('T', ' ')} UTC)")


def evidence_box(user: dict, row: dict, category: dict):
    case = f"GRV-{row['id']:06d}"
    required = needs_evidence(category)
    mode = "before_after" if required else "before_after"   # photos can always be checked; they are only REQUIRED for before_after
    with st.expander("📷 Field verification (before / after photos)" + (" · required" if required else ""), expanded=required):
        before = st.file_uploader("BEFORE photo", type=["jpg", "jpeg", "png"], key=f"ev_b_{row['id']}")
        after = st.file_uploader("AFTER photo (repair done)", type=["jpg", "jpeg", "png"], key=f"ev_a_{row['id']}")
        if st.button("Check evidence", key=f"ev_go_{row['id']}"):
            created = row.get("created_at")
            created = datetime.fromisoformat(created.replace("Z", "+00:00")) if isinstance(created, str) else created
            result = E.analyze(before.getvalue() if before else None, after.getvalue() if after else None, created, mode,
                               earlier=store.earlier_photos(case))
            store.save_check(case, result)
        entry = store.get_check(case)
        if not entry:
            st.caption("Upload both photos taken with the phone camera (time and location on). The result is a guide for the reviewer.")
            return
        _show(entry)
        if not entry.get("review"):
            st.info("Waiting for a human reviewer.")
            comment = st.text_input("Reviewer comment (optional)", key=f"ev_c_{row['id']}")
            who = user.get("name") or user.get("full_name") or str(user.get("id", "reviewer"))[:8]
            a, b, c = st.columns(3)
            for col, key, label in ((a, "accepted", "Accept as repair evidence"), (b, "rejected", "Reject"), (c, "more_evidence", "Ask for more evidence")):
                if col.button(label, key=f"ev_{key}_{row['id']}"):
                    store.review(case, who, key, comment)
                    st.rerun()