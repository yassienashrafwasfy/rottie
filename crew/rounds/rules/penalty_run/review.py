"""Blind check of the penalty copies. python penalty_run/review.py make | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "penalty_run"
from rule_swaps import split_policy
rows = [json.loads(l) for l in (H / "rows.jsonl").open(encoding="utf-8")]
folder, keyfile = H / "review", H / "key.json"
if sys.argv[1] == "make":
    assert not folder.exists()
    folder.mkdir()
    rng = Random(7); rng.shuffle(rows)
    bins, home = [[] for _ in range(8)], defaultdict(set)
    for r in rows:
        b = min((b for b in range(8) if b not in home[r["made_from"]]), key=lambda b: len(bins[b]))
        home[r["made_from"]].add(b); bins[b].append(r)
    nums, key = rng.sample(range(20000, 99999), len(rows)), {}
    head = "Always: " + " ".join(split_policy(rows[0]["policy"])[0].split("\n")[1:]) + "\n\n"
    for b, L in enumerate(bins, 1):
        out = []
        for r in L:
            rid = f"R{nums.pop()}"; key[rid] = r["id"]
            out.append(f"### {rid} [{r['platform']}, {r['channel']}]\nRules: {split_policy(r['policy'])[1].replace(chr(10), ' ')}\n" + "\n".join(f"{m['n']}. {m['speaker']}: {m['text']}" for m in r["messages"]))
        (folder / f"PEN-{b:02d}.txt").write_text(head + "\n\n".join(out) + "\n", encoding="utf-8")
    keyfile.write_text(json.dumps(key)); print([len(b) for b in bins])
else:
    key, by = json.loads(keyfile.read_text()), {r["id"]: r for r in rows}
    tab, bad, n = defaultdict(Counter), [], 0
    for f in sorted(folder.glob("*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))):
            if a["id"] not in key: continue
            r = by[key[a["id"]]]; n += 1; kind = r["variant"].split(":")[1]
            want = {"allow": "none", "unbroken-rule": "not_set"}.get(kind, r["action"])
            v = "verdict ok" if a["verdict"] == r["verdict"] else f"{r['verdict']}->{a['verdict']}"
            p = "penalty ok" if a["penalty"] == want else "penalty differs" if a["verdict"] == r["verdict"] else "penalty n/a"
            tab[kind][v] += 1; tab[kind][p] += 1
            if v != "verdict ok" or p == "penalty differs":
                bad.append((r["id"], r["variant"], r["broken_rules"], want, a))
    print("judged", n, "of", len(rows))
    for k, c in tab.items(): print(k, dict(c))
    for b in bad: print(b)
