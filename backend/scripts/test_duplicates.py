"""Shows how similar the embeddings of complaint pairs are, so the duplicate threshold can be chosen with real data.
Run from the project root:   python scripts/test_duplicates.py
Nothing is saved. Paste the output to Claude."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.services.memory import embed  # noqa: E402
from backend.services.duplicates import SIMILARITY, TASK  # noqa: E402

# (complaint A, complaint B, are they the same issue?)
PAIRS = [
    ("Street light near Taroda chowk has been off for a week", "Taroda chowk madhe street light band aahe", True),
    ("Street light near Taroda chowk has been off for a week", "Taroda chowk ka lamp raat ko band rehta hai", True),
    ("Water pipeline is leaking on the main road in Vazirabad", "वजीराबादमध्ये मुख्य रस्त्यावर पाईप फुटला आहे", True),
    ("Garbage not collected for two weeks in Shivaji Nagar", "Shivaji Nagar me kachra gadi 15 din se nahi aayi", True),
    ("No water supply since three days in Taroda", "Taroda area has had no tap water for 3 days", True),
    ("Street light near Taroda chowk has been off for a week", "Pipeline is leaking on the main road in Taroda", False),
    ("Garbage not collected for two weeks in Shivaji Nagar", "Pothole on the road near Shivaji Nagar school", False),
    ("No water supply since three days in Taroda", "Electric wire is hanging low near the Taroda bus stop", False),
    ("Drain is blocked and dirty water is on the street in Vazirabad", "Garbage is lying open near the drain in Vazirabad", False),
    ("Pothole on the main road near the market", "Footpath is broken near the market", False),
]


TASKS = ["RETRIEVAL_DOCUMENT", "SEMANTIC_SIMILARITY", "CLUSTERING"]


def main():
    flat = [t for a, b, _ in PAIRS for t in (a, b)]
    scores = {}
    for task in TASKS:
        vectors = embed(flat, task)
        scores[task] = [sum(x * y for x, y in zip(vectors[2 * k], vectors[2 * k + 1])) for k in range(len(PAIRS))]

    print("pair" + " " * 44 + "".join(f"{t[:9]:>11}" for t in TASKS))
    for k, (a, b, is_same) in enumerate(PAIRS):
        row = "".join(f"{scores[t][k]:>11.2f}" for t in TASKS)
        print(f"{'SAME     ' if is_same else 'DIFFERENT'} {a[:18]:<18} | {b[:18]:<18}{row}")

    print()
    for task in TASKS:
        same = [s for s, (_, _, is_same) in zip(scores[task], PAIRS) if is_same]
        different = [s for s, (_, _, is_same) in zip(scores[task], PAIRS) if not is_same]
        gap = min(same) - max(different)
        print(f"{task:<20} same: {min(same):.2f}-{max(same):.2f}   different: {min(different):.2f}-{max(different):.2f}   "
              + (f"CLEAN GAP, threshold about {(min(same) + max(different)) / 2:.2f}" if gap > 0 else "overlap"))
    print(f"\nThreshold in the app now: {SIMILARITY} with {TASK}")


if __name__ == "__main__":
    main()