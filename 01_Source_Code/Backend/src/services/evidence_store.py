"""Where evidence results and photo fingerprints are kept for now: one small JSON file, data/evidence_index.json.
(Only fingerprints are kept, never the photos. The file is on the server, not in Supabase, so no SQL is needed.)"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

PATH = Path(os.environ.get("EVIDENCE_INDEX", "data/evidence_index.json"))


def _load(path=None) -> dict:
    path = Path(path or PATH)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"photos": [], "checks": {}}


def _save(data: dict, path=None):
    path = Path(path or PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def earlier_photos(case: str, path=None) -> list:
    """Fingerprints of photos used on OTHER cases."""
    return [p for p in _load(path)["photos"] if p["case"] != case]


def save_check(case: str, result: dict, path=None):
    """Remember the result and the fingerprints of the AFTER/BEFORE photos of this case. A new check replaces the old one for the case."""
    data = _load(path)
    data["photos"] = [p for p in data["photos"] if p["case"] != case]
    for kind, fp in (result.get("fingerprints") or {}).items():
        data["photos"].append({"case": case, "kind": kind, "sha256": fp["sha256"], "dhash": fp["dhash"]})
    data["checks"][case] = {"verdict": result["verdict"], "summary": result["summary"], "checks": result["checks"],
                            "changes": result.get("changes", ""), "mode": result.get("mode"),
                            "checked_at": datetime.now(timezone.utc).isoformat(), "review": None}
    _save(data, path)


def get_check(case: str, path=None) -> dict | None:
    return _load(path)["checks"].get(case)


def review(case: str, reviewer: str, decision: str, comment: str = "", path=None) -> bool:
    """A person decides: 'accepted', 'rejected' or 'more_evidence'. Returns False if there is no check for the case."""
    data = _load(path)
    entry = data["checks"].get(case)
    if not entry:
        return False
    entry["review"] = {"by": reviewer, "decision": decision, "comment": comment.strip(),
                       "at": datetime.now(timezone.utc).isoformat()}
    _save(data, path)
    return True


def accepted(case: str, path=None) -> bool:
    entry = get_check(case, path)
    return bool(entry and entry["review"] and entry["review"]["decision"] == "accepted")


def waiting_for_review(path=None) -> list:
    return [c for c, e in _load(path)["checks"].items() if not e["review"]]