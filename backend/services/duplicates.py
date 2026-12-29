"""Possible duplicates by MEANING + place + time.

Two open complaints are possible duplicates when they are in the same locality and district, were filed within
7 days of each other and their texts mean nearly the same thing (embedding similarity).
Sensitive / identity-hiding complaints are excluded so confidential text is never sent to external embeddings.
Uses direct pairwise checks (cliques) instead of transitive chaining so unrelated reports never merge across 14 days.
"""
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

import numpy as np

from backend.services.grouping import normalize_locality
from backend.services.memory import embed, hide_contact

OPEN = ("Submitted", "In Progress")
SIMILARITY = 0.92
TASK = "SEMANTIC_SIMILARITY"
WINDOW = timedelta(days=7)
MAX_COMPLAINTS = 60
MAX_CACHE = 500

_VECTORS: OrderedDict[str, list[float]] = OrderedDict()


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _text(row: dict) -> str:
    return f"{hide_contact(row['complaint_text'])} Location: {row['locality']}, {row.get('district') or ''}"


def _vectors(texts: list, embedder) -> np.ndarray:
    missing = [t for t in dict.fromkeys(texts) if t not in _VECTORS]
    for start in range(0, len(missing), 50):
        part = missing[start:start + 50]
        for text, vec in zip(part, embedder(part, TASK)):
            _VECTORS[text] = vec
            _VECTORS.move_to_end(text)
        while len(_VECTORS) > MAX_CACHE:
            _VECTORS.popitem(last=False)
    for t in texts:
        if t in _VECTORS:
            _VECTORS.move_to_end(t)
    return np.array([_VECTORS[t] for t in texts], dtype=float)


def _is_protected(row: dict, categories: dict | None) -> bool:
    if not categories:
        return False
    cat = categories.get(row.get("category_id")) or {}
    return bool(cat.get("sensitive") or cat.get("identity_hiding"))


def find_duplicates(rows: list, embedder=embed, threshold: float = SIMILARITY,
                    categories: dict | None = None) -> list:
    """Groups of 2+ direct-match possible duplicates: [{"ids", "similarity", "locality", "district"}].
    Returns [] if the embedding service fails, so the dashboard never breaks."""
    pool = [
        r for r in rows
        if r.get("status") in OPEN and r.get("locality") and not _is_protected(r, categories)
    ]
    pool = sorted(pool, key=lambda r: r["created_at"], reverse=True)[:MAX_COMPLAINTS]
    if len(pool) < 2:
        return []
    try:
        mat = _vectors([_text(r) for r in pool], embedder)
    except Exception:
        return []

    sims = mat @ mat.T
    times = [_time(r["created_at"]) for r in pool]
    places = [((r.get("district") or "").strip().lower(), normalize_locality(r["locality"])) for r in pool]

    # Build adjacency graph only for valid direct pairs (same place, <=7d, >=threshold)
    adj: dict[int, set[int]] = {i: set() for i in range(len(pool))}
    edge_sim: dict[tuple[int, int], float] = {}
    for i in range(len(pool)):
        if not places[i][0]:
            continue
        for j in range(i + 1, len(pool)):
            if places[i] != places[j]:
                continue
            if abs(times[i] - times[j]) > WINDOW:
                continue
            s = float(sims[i, j])
            if s >= threshold:
                adj[i].add(j)
                adj[j].add(i)
                edge_sim[(i, j)] = s

    # Form complete cliques greedily so every pair inside a group satisfies place, window, and threshold
    visited: set[int] = set()
    found = []
    for i in range(len(pool)):
        if i in visited or not adj[i]:
            continue
        group = [i]
        candidates = sorted(adj[i], key=lambda j: edge_sim.get((min(i, j), max(i, j)), 0.0), reverse=True)
        for cand in candidates:
            if cand in visited:
                continue
            if all(cand in adj[m] for m in group):
                group.append(cand)
        if len(group) < 2:
            continue
        for m in group:
            visited.add(m)
        pair_sims = [
            edge_sim[(min(a, b), max(a, b))]
            for idx, a in enumerate(group)
            for b in group[idx + 1:]
        ]
        first = pool[group[0]]
        found.append({
            "ids": sorted(pool[m]["id"] for m in group),
            "similarity": min(pair_sims),
            "locality": first["locality"],
            "district": first.get("district"),
        })
    return found
