"""Test the policy agent alone:  python -m tests.test_policy"""
from backend.agents.policy import apply, decide


def category(**changes):
    return {"sensitive": False, "identity_hiding": False, "auto_resolution_allowed": True, **changes}


def run(cat, urgency="MEDIUM", confidence=0.95, category_id="X"):
    draft = {"category_id": category_id, "urgency": urgency, "confidence": confidence, "department": "Test"}
    return decide(draft, {"X": cat})


cases = [
    ("routine case", run(category()), "AUTO_RESOLVE"),
    ("sensitive", run(category(sensitive=True)), "HUMAN_REVIEW"),
    ("identity hiding", run(category(identity_hiding=True)), "HUMAN_REVIEW"),
    ("sensitive, low urgency, fully sure", run(category(sensitive=True), "LOW", 1.0), "HUMAN_REVIEW"),
    ("sheet says no", run(category(auto_resolution_allowed=False)), "HUMAN_REVIEW"),
    ("high urgency", run(category(), "HIGH"), "HUMAN_REVIEW"),
    ("critical", run(category(), "CRITICAL"), "HUMAN_REVIEW"),
    ("low confidence", run(category(), confidence=0.5), "HUMAN_REVIEW"),
    ("no confidence", run(category(), confidence=None), "HUMAN_REVIEW"),
    ("unknown category", run(category(), category_id="?"), "HUMAN_REVIEW"),
]

passed = 0
for name, verdict, expected in cases:
    ok = verdict["decision"] == expected
    passed += ok
    print("PASS" if ok else "FAIL", name, "->", verdict["decision"])

closed = apply({"department": "Test"}, run(category()))["status"] not in ("Resolved", "Closed")
passed += closed
print("PASS" if closed else "FAIL", "AI never closes a case")
print(f"\n{passed}/{len(cases) + 1} passed")