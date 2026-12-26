"""scr_gate.py SCR1: the gate numbers of a test wave."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from collect import approved
from review import judged, problem
import image_slots
image_slots.patch_review()
wave = sys.argv[1]
rows = [(c, a, problem(c, a)) for c, a in judged(wave)]
kept = approved([wave])[0]
print("judged", len(rows), "kept", len(kept), Counter(c["verdict"] for c, _ in kept))
print("verdict disputes", sum(c["verdict"] != a["verdict"] for c, a, _ in rows), Counter(f"{c['verdict']}->{a['verdict']}" for c, a, _ in rows if c["verdict"] != a["verdict"]))
print("natural", sorted(Counter(a["natural"] for _, a, _ in rows).items()), "problems", Counter(p for *_, p in rows if p).most_common())
print("by use", {u: f"{sum(p is None for c, _, p in rows if c['key']['use'] == u)}/{sum(c['key']['use'] == u for c, _, _ in rows)}" for u in sorted({c['key']['use'] for c, _, _ in rows})})
for c, a, p in rows:
    if c["verdict"] != a["verdict"] or a["natural"] == 1:
        print(c["id"], c["key"]["use"], c["verdict"], a["verdict"], a["natural"], a["note"])
