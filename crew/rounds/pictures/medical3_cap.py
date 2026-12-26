"""At most 4 rows per picture, counting the kept MED1 and MED2 rows."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
import medical2 as two
import medical_slots as med

number = {v: int(k) for k, v in json.loads((med.MED / "grids/key.json").read_text()).items()}
rows = Counter()
keep1 = set((two.HERE / "MED1.keep").read_text().split())
for wave in ("MED1", "MED2"):
    for case, _, problem in two.judged_rows(wave):
        if case["id"] in keep1 if wave == "MED1" else problem is None:
            rows[number[case["key"]["situation"]]] += 1
for wave in ("MED3A", "MED3B"):
    for k in med.lines(two.HERE / f"slots/{wave}.key.jsonl"):
        rows[number[k["situation"]]] += len(k["policies"])
print("over 4:", {n: c for n, c in rows.items() if c > 4})
