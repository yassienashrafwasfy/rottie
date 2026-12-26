"""Second opinion on the new rules marked odd, mixed with 60 that passed. python rule_real2.py ask | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from random import Random
from rule_pairs import ASK

key = json.loads((ASK / "real-key.json").read_text())
read = lambda name: {a["q"]: a["real"] for a in map(json.loads, filter(str.strip, (ASK / name).open(encoding="utf-8")))}
first = {**read("real-1.jsonl"), **read("real-2.jsonl")}
text = {l.split(" ", 1)[0]: l.split(" ", 1)[1] for p in (1, 2) for l in (ASK / f"real-{p}.txt").read_text(encoding="utf-8").splitlines()}
odd = [q for q in first if first[q] <= 2 and key[q][1] != "old"]
if sys.argv[1] == "ask":
    qs = odd + Random("real2").sample([q for q in first if first[q] >= 3 and key[q][1] != "old"], min(60, len(odd) + 10))
    Random("real2:mix").shuffle(qs)
    (ASK / "real-3.txt").write_text("".join(f"Q3{n:03d} {text[q]}\n" for n, q in enumerate(qs)), encoding="utf-8")
    (ASK / "real-3-key.json").write_text(json.dumps({f"Q3{n:03d}": q for n, q in enumerate(qs)}))
    print(len(odd), "odd +", len(qs) - len(odd), "passed")
else:
    k3, second = json.loads((ASK / "real-3-key.json").read_text()), read("real-3.jsonl")
    again = {k3[q]: v for q, v in second.items()}
    print("answered", len(again), "of", len(k3), "| marked odd again", sum(again.get(q, 0) <= 2 for q in odd), "of", len(odd),
          "| passed ones now odd", sum(v <= 2 for q, v in again.items() if q not in odd))
    both = [q for q in odd if again.get(q, 0) <= 2]
    bad = sorted({key[q][0] for q in both})
    (ASK / "unreal.json").write_text(json.dumps(bad))
    print("pairs left out", len(bad), Counter(key[q][1] for q in both))
    for q in Random(2).sample(both, min(25, len(both))):
        print(key[q][1], "|", key[q][2])
