"""python omicae/rs/check.py R001 -> faults in rs/out/R001.jsonl"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
H = paths.WORK / "omicae/rs"; name = sys.argv[1]
K = json.loads((H / "key.json").read_text(encoding="utf-8"))
want = re.findall(r"(?m)^### (\S+)", (H / "in" / f"{name}.txt").read_text(encoding="utf-8"))
bad, got = 0, {}
for l in (H / "out" / f"{name}.jsonl").open(encoding="utf-8"):
    try: a = json.loads(l); got[a["id"]] = a["reason"]
    except Exception as e: print("broken line", l[:40], e); bad += 1
for i in want:
    r = got.get(i)
    if r is None: print(i, "missing"); bad += 1; continue
    k = K[i]; w = len(r.split()); f = []
    if not 8 <= w <= 45: f.append(f"{w} words")
    if re.search(r"\b(verdict|label|dataset|writer|reviewer)\b", r, re.I): f.append("meta word")
    if k["verdict"] == "flag" and not any(re.search(rf"\b{b}\b", r) for b in k["broken"]): f.append("rule id missing")
    if k["verdict"] == "review" and not re.search(r"unclear|unknown|not clear|missing|cannot tell|can't tell|depends|moderator|no way to tell|unverif|only claimed|not settled", r, re.I): f.append("review wording")
    if k["verdict"] == "allow" and not re.search(r"\bno\b|not|nothing|allowed|fine|ordinary|n't|harmless|only", r, re.I): f.append("allow wording")
    if f: bad += 1; print(i, "; ".join(f))
print("lines with faults", bad, "| ids", len(want), "got", len(got))
