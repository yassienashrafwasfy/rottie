"""Would a real server have this rule? Rules only, no chat, mixed with 60 rules already in the data. python rule_real.py ask | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from random import Random
import rule_swaps as s
from rule_pairs import ASK

if sys.argv[1] == "ask":
    rows = {r["id"]: r for r in map(json.loads, (ASK / "rows.jsonl").open(encoding="utf-8"))}
    items = []
    for f in sorted(ASK.glob("ask-*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))):
            if not a.get("skip") and a["id"] in rows:
                items += [(a["id"], k, a[k].strip(), rows[a["id"]]["channel"]) for k in ("break", "near")]
    old = {t: r["channel"] for r in rows.values() for t, *_ in s.rules_of(r)}
    items += [("old", "old", t, c) for t, c in Random("real:old").sample(sorted(old.items()), 60)]
    Random("real").shuffle(items)
    key = {}
    half = (len(items) + 1) // 2
    for p in (1, 2):
        lines = []
        for n, (i, k, t, c) in enumerate(items[(p - 1) * half:p * half]):
            q = f"Q{p}{n:03d}"
            key[q] = [i, k, t]
            lines.append(f"{q} [{c}] {t}")
        (ASK / f"real-{p}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ASK / "real-key.json").write_text(json.dumps(key, ensure_ascii=False))
    print(len(items), "rules, per file", half)
else:
    key = json.loads((ASK / "real-key.json").read_text())
    got = {}
    for p in (1, 2):
        for a in map(json.loads, filter(str.strip, (ASK / f"real-{p}.jsonl").open(encoding="utf-8"))):
            got[a["q"]] = a["real"]
    print("answered", len(got), "of", len(key))
    for k in ("old", "break", "near"):
        print(k, dict(sorted(Counter(got[q] for q, v in key.items() if v[1] == k and q in got).items())))
    bad = sorted({key[q][0] for q, v in got.items() if v <= 2 and key[q][0] != "old"} | {v[0] for q, v in key.items() if q not in got and v[0] != "old"})
    (ASK / "unreal.json").write_text(json.dumps(bad))
    print("pairs marked unreal", len(bad))
    for q in Random(1).sample([q for q in got if got[q] <= 2], min(25, sum(v <= 2 for v in got.values()))):
        print(got[q], key[q][1], key[q][2])
