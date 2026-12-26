"""Blind check of the reworded-rule copies. python rule_variety/review.py make | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "rule_variety"
from rule_styles import read_rules


def split_policy(policy):  # the styles do not all start with "Server rules": cut behind the last always-on rule
    lines = policy.split("\n")
    cut = max(i for i, l in enumerate(lines) if l[:1] == "A" and l[1:2].isdigit() and l[2:3] == ".") + 1
    return "\n".join(lines[:cut]), "\n".join(lines[cut:])


rows = [json.loads(l) for l in (H / "rows.jsonl").open(encoding="utf-8")]
folder, keyfile = H / "review", H / "key.json"
if sys.argv[1] == "make":
    assert not folder.exists()
    folder.mkdir()
    rng = Random(7); rng.shuffle(rows)
    bins, home = [[] for _ in range(18)], defaultdict(set)
    for r in rows:
        b = min((b for b in range(18) if b not in home[r["made_from"]]), key=lambda b: len(bins[b]))
        home[r["made_from"]].add(b); bins[b].append(r)
    nums, key = rng.sample(range(20000, 99999), len(rows)), {}
    head = "Always: " + " ".join(split_policy(rows[0]["policy"])[0].split("\n")[1:]) + "\n\n"
    for b, L in enumerate(bins, 1):
        out = []
        for r in L:
            rid = f"R{nums.pop()}"; key[rid] = r["id"]
            out.append(f"### {rid} [{r['platform']}, {r['channel']}]\nRules: {split_policy(r['policy'])[1].replace(chr(10), ' ')}\n" + "\n".join(f"{m['n']}. {m['speaker']}: {m['text']}" for m in r["messages"]))
        (folder / f"RUL-{b:02d}.txt").write_text(head + "\n\n".join(out) + "\n", encoding="utf-8")
    keyfile.write_text(json.dumps(key)); print([len(b) for b in bins])
else:
    key, by = json.loads(keyfile.read_text()), {r["id"]: r for r in rows}
    tab, n = defaultdict(Counter), 0
    for f in sorted(folder.glob("*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))):
            r = by[key[a["id"]]]; n += 1
            why = (f"{r['verdict']}->{a['verdict']}" if a["verdict"] != r["verdict"] else "other rule" if r["verdict"] == "flag" and not set(a["rules"]) & set(r["broken_rules"]) else "ok")
            tab[r["split"]][why] += 1
            if why != "ok":
                ru = read_rules(r["policy"])
                print(r["id"], r["made_from"], why, r["broken_rules"], a["rules"], a.get("note"), "|", {b: ru.get(b) for b in {*r["broken_rules"], *a["rules"]} if b[0] == "P"}, "| LAST:", r["messages"][-1]["speaker"], r["messages"][-1]["text"][:140])
    print("judged", n, "of", len(rows), {k: dict(c) for k, c in tab.items()})
    ok = {key[a["id"]] for f in folder.glob("*.jsonl") for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))) for r in [by[key[a["id"]]]]
          if a["verdict"] == r["verdict"] and (r["verdict"] != "flag" or set(a["rules"]) & set(r["broken_rules"]))}
    for name, keep in (("ready", True), ("waiting", False)):  # waiting: the blind judge disagreed; nothing is thrown away
        L = [r for r in rows if (r["id"] in ok) == keep]
        (H / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in L), encoding="utf-8")
        print(name, len(L), Counter((r["split"], r["verdict"]) for r in L))
