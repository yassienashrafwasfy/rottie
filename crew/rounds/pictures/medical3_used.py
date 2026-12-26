"""Kept MED1 and MED2 rows per picture number."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
import medical2 as two
import medical_slots as med

number = {v: int(k) for k, v in json.loads((med.MED / "grids/key.json").read_text()).items()}
kept, judged = Counter(), Counter()
keep1 = set((two.HERE / "MED1.keep").read_text().split())
for wave in ("MED1", "MED2"):
    for case, answer, problem in two.judged_rows(wave):
        n = number[case["key"]["situation"]]
        judged[n] += 1
        if case["id"] in keep1 if wave == "MED1" else problem is None:
            kept[n] += 1
print("kept", dict(sorted(kept.items())))
print("judged", dict(sorted(judged.items())))
