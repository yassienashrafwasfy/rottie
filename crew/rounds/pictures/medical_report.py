"""medical_report.py MED1: the gate numbers and what was disputed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import sys
from collections import Counter
import image_slots
import medical_slots
image_slots.image_errors = medical_slots.words_errors
image_slots.patch_review()
from review import judged, problem

rows = [(c, a, problem(c, a)) for c, a in judged(sys.argv[1])]
n = len(rows)
kept = [c for c, _, p in rows if p is None]
disputes = sum(c["verdict"] != a["verdict"] for c, a, _ in rows)
print(n, "judged; kept", len(kept), round(len(kept) / n, 3), "disputes", disputes, round(disputes / n, 3))
print("natural", sorted(Counter(a["natural"] for _, a, _ in rows).items()), "4-5", round(sum(a["natural"] >= 4 for _, a, _ in rows) / n, 3))
print("kept per verdict", Counter(c["verdict"] for c in kept), "of", Counter(c["verdict"] for c, _, _ in rows))
print("problems", Counter(p for *_, p in rows if p))
for c, a, p in rows:
    if p:
        print(a["id"][-2:], c["key"]["group"], c["id"].split("/")[0][-4:], c["id"].split("/")[2], p, a["natural"], a.get("note", ""))
