"""Possible duplicates by MEANING + place + time.

Two open complaints are possible duplicates when they are in the same locality and district, were filed within
7 days of each other and their texts mean nearly the same thing (embedding similarity). This works even when the
AI picked different categories for them. Nothing is merged or hidden: each complaint keeps its own Grievance ID.
"""
from datetime import datetime, timedelta

from src.services.memory import embed, hide_contact

OPEN = ("Submitted", "In Progress")
SIMILARITY = 0.92       # tuned with scripts/test_duplicates.py on real Gemini scores (10 pairs, 4 languages):
                        # same issue 0.93-0.98 (one Hinglish pair 0.89), different issues up to 0.91
TASK = "SEMANTIC_SIMILARITY"  # the embedding mode that separated the pairs best
WINDOW = timedelta(days=7)
MAX_COMPLAINTS = 60     # newest open complaints checked per run (keeps API use small)

_VECTORS: dict = {}     # text -> vector, so a complaint is embedded only once while the app runs


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _text(row: dict) -> str:
    return f"{hide_contact(row['complaint_text'])} Location: {row['locality']}"


def _vectors(texts: list, embedder) -> list:
    missing = [t for t in dict.fromkeys(texts) if t not in _VECTORS]
    for start in range(0, len(missing), 50):
        part = missing[start:start + 50]
        _VECTORS.update(zip(part, embedder(part, TASK)))
    return [_VECTORS[t] for t in texts]


def find_duplicates(rows: list, embedder=embed, threshold: float = SIMILARITY) -> list:
    """Groups of 2 or more possible duplicates: [{"ids", "similarity" (weakest link), "locality", "district"}].
    Returns [] if the embedding service fails, so the dashboard never breaks."""
    pool = [r for r in rows if r["status"] in OPEN and r.get("locality")]
    pool = sorted(pool, key=lambda r: r["created_at"], reverse=True)[:MAX_COMPLAINTS]
    if len(pool) < 2:
        return []
    try:
        vectors = _vectors([_text(r) for r in pool], embedder)
    except Exception:
        return []

    parent = list(range(len(pool)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    weakest = {}
    for i in range(len(pool)):
        for j in range(i + 1, len(pool)):
            a, b = pool[i], pool[j]
            if (a.get("district"), a["locality"].strip().lower()) != (b.get("district"), b["locality"].strip().lower()):
                continue
            if abs(_time(a["created_at"]) - _time(b["created_at"])) > WINDOW:
                continue
            similarity = sum(x * y for x, y in zip(vectors[i], vectors[j]))
            if similarity >= threshold:
                parent[root(i)] = root(j)
                weakest[(i, j)] = similarity

    groups = {}
    for i in range(len(pool)):
        groups.setdefault(root(i), []).append(i)
    found = []
    for members in groups.values():
        if len(members) < 2:
            continue
        links = [s for (i, j), s in weakest.items() if i in members and j in members]
        first = pool[members[0]]
        found.append({"ids": sorted(pool[i]["id"] for i in members), "similarity": min(links),
                      "locality": first["locality"], "district": first.get("district")})
    return found