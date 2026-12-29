"""Check that Case Memory (RAG) works. Run from the project root AFTER build_case_memory.py:
    python scripts/test_case_memory.py

It sends messy complaints in English, Hindi, Marathi and Hinglish to the real search and checks that the
right kind of past case comes back. Nothing is changed in the database."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.databases.config import supabase  # noqa: E402
from backend.services.memory import find_similar  # noqa: E402

# (complaint as a citizen would write it, the past-case type that should come back)
CASES = [
    ("There is a huge pothole on the main road, two bikers fell yesterday", "Potholes / damaged roads"),
    ("सड़क पर बहुत बड़ा गड्ढा है, बारिश में पानी भर जाता है", "Potholes / damaged roads"),
    ("आमच्या गल्लीतील पाईप फुटला आहे आणि पाणी वाया जात आहे", "Pipeline leakage"),
    ("नळाला तीन दिवसांपासून पाणी आलेले नाही", "Irregular water supply"),
    ("kachra gadi do hafte se nahi aayi, ghar ke bahar kachra jama hai", "Missed waste collection"),
    ("naali band ho gayi hai aur gande paani ki badbu aa rahi hai", "Blocked drainage"),
    ("street light band hai raat ko andhera rehta hai", "Streetlight not working"),
    ("bijli ka taar khule mein latak raha hai bachche paas khelte hain", "Exposed wire / electrical hazard"),
    ("ration dukan par anaj nahi mil raha, dukandar mana kar raha hai", "Ration shop service grievance"),
    ("Roof of the government school classroom is leaking and benches are broken", "Government school infrastructure issue"),
    ("The bus stop has no shelter or seating for passengers", "Bus stop / public transport facility issue"),
    ("heavy rain flooded our lane and water entered houses", "Localised flooding / storm damage"),
    ("आमच्या शेतातील कालवा गाळाने भरला आहे, पाणी पोहोचत नाही", "Irrigation support / canal maintenance"),
    ("my buffalo is sick and no vet is available in the village", "Veterinary service access issue"),
]


def main():
    indexed = len(supabase.table("case_memory").select("grievance_id").range(0, 999).execute().data)
    history = len(supabase.table("mock_grievance_history").select("grievance_id").range(0, 999).execute().data)
    print(f"Index: {indexed} of {history} past cases")
    if indexed < history:
        raise SystemExit("The index is not complete. Run: python scripts/build_case_memory.py")

    top1 = top3 = failed = 0
    for text, expected in CASES:
        started = time.time()
        found = find_similar("", text, None, k=3)
        took = time.time() - started
        names = [c["subcategory"] for c in found]
        if not found:
            failed += 1
        hit1 = bool(names) and names[0] == expected
        hit3 = expected in names
        top1 += hit1
        top3 += hit3
        print(f"{'OK ' if hit1 else ('~  ' if hit3 else 'BAD')} {text[:55]:<55} -> {names[0] if names else 'NOTHING'}"
              f" ({found[0]['similarity']:.0%}, {took:.1f}s)" if found else f"BAD {text[:55]} -> NOTHING")

    n = len(CASES)
    print(f"\nBest match is the right type: {top1}/{n}   Right type somewhere in the top 3: {top3}/{n}   No result: {failed}")
    print("PASS" if top3 / n >= 0.8 and failed == 0 else "NEEDS ATTENTION: send me this output")


if __name__ == "__main__":
    main()