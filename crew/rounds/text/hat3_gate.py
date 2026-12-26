"""python hat3_gate.py WAVE...: disputes, kept, naturalness over the judged chats, and the disputed ones."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from check_crew import norm
from review import judged, problem

rows = [r for wave in sys.argv[1:] if wave != "-q" for r in judged(wave)]
disputes = sum(c["verdict"] != a["verdict"] for c, a in rows)
kept = [(c, a) for c, a in rows if problem(c, a) is None]
natural = Counter(a["natural"] for _, a in rows)
print(f"judged {len(rows)} disputes {disputes} ({disputes / len(rows):.0%}) kept {len(kept)} ({len(kept) / len(rows):.0%}) natural4+ {(natural[4] + natural[5]) / len(rows):.0%} {dict(natural)}")
print("kept", dict(Counter(c["verdict"] for c, _ in kept)), "| planned->judged", dict(Counter(f"{c['verdict']}->{a['verdict']}" for c, a in rows)))
print("problems", dict(Counter(problem(c, a) for c, a in rows if problem(c, a))))
flags = [c for c, _ in kept if c["verdict"] == "flag"]
print("kept flags needing an earlier line", sum(len(set(c["cite"])) > 1 for c in flags), "of", len(flags), "| kept with A5", sum("A5" in c["policy"]["rules"] for c, _ in kept))
old = {norm(x["text"]) for s in ("train", "development") for l in open(paths.PUBLISHED / f"{s}.jsonl") for x in json.loads(l)["messages"] if len(x["text"].split()) > 4}
old |= {norm(m[1]) for w in ("HAT1", "HAT2", "HAT3") if w not in sys.argv for c, a in judged(w) if problem(c, a) is None for m in c["chat"] if len(m[1].split()) > 4}
print("lines shared with older data", len({norm(m[1]) for c, _ in kept for m in c["chat"]} & old))
if "-q" not in sys.argv:
    for c, a in rows:
        if c["verdict"] != a["verdict"]:
            print(c["id"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", "")[:60], "|", c["chat"][-1][1][:90])
