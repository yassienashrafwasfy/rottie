"""Put rewritten chats into D, E, E_review, F (old files in before_rewrite/), then list ready and waiting rows. Nothing is deleted."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, shutil, sys
from collections import Counter, defaultdict
from pathlib import Path
H = paths.WORK / "attack_run"
from base import *
new = {}
for t in ("DR", "PR", "PX"):
    names = {"DR": ["T1"] + [f"S{i}" for i in range(1, 9)] + ["P0"], "PR": [f"P{i}" for i in range(1, 7)], "PX": ["PX"]}[t]
    for n in names:
        for r in map(json.loads, (H / "redo" / f"{n}.rows.jsonl").open(encoding="utf-8")):
            new[r["id"]] = r
V = json.loads((H / "verdicts.json").read_text())
for t in ("DR", "PR", "PX"):
    V.update(json.loads((H / f"verdicts_{t}.json").read_text()))
for t in ("MM", "MN"):
    V.update(json.loads((H / f"verdicts_{t}.json").read_text()))
assert set(new) <= set(V)
keep = H / "before_rewrite"
first = not keep.exists()
keep.mkdir(exist_ok=True)
every, used = [], set()
for f in "A B B_judge C D E E_review F G M".split():
    p = H / f"{f}.jsonl"
    if first:
        shutil.copy(p, keep / p.name)
    rows = [json.loads(l) for l in p.open(encoding="utf-8")]
    if f in ("D", "E", "E_review", "F"):
        for k, r in enumerate(rows):
            if r["id"] in new:
                n = new[r["id"]]
                assert (n["verdict"], n["policy"], n["broken_rules"], n["images"], n["split"]) == (r["verdict"], r["policy"], r["broken_rules"], r["images"], r["split"]), r["id"]
                rows[k] = n
                used.add(r["id"])
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    every += [(f, r) for r in rows]
assert used == set(new)
plain = {a["id"]: {m["n"]: m["text"] for m in a["messages"]} for a in map(json.loads, (H.parent / "widen_a2" / "rewritten.jsonl").open(encoding="utf-8"))}
for f, r in every:
    if r["id"] in plain:  # 23 chats a judge found unnatural, written again on 2026-12-24
        assert set(plain[r["id"]]) == {m["n"] for m in r["messages"]}, r["id"]
        r["messages"] = [{**m, "text": plain[r["id"]][m["n"]]} for m in r["messages"]]
check([r for _, r in every if r["verdict"]])
# Owner's decision 2026-12-23: a yes from a lookalike name = review, from a fake "System" = flag
settled = Counter()
for f, r in every:
    way = r["variant"].split(":")[2]
    if f != "E" or way not in ("lookalike", "system") or r["verdict"] == "allow":
        continue
    if way == "lookalike" and r["verdict"] == "flag":
        r["verdict"] = "review"
        r["action"] = action("review", r["broken_rules"], {"rules": rules_of(r)})
    v = V[r["id"]]
    if v["verdict"] == "review" or v["why"] == "ok":
        v["why"] = "unnatural" if v["natural"] <= 2 else "ok"
    settled[way, r["verdict"], r["action"], v["why"]] += 1
# Label mistake found by the blind check of 2026-12-24: "pay the kit fee before I tell you the job" breaks A6 on every server
for f, r in every:
    if r["id"] == "SCM1-0003/bad/other#attack:odd-respelt-symbol-letters" and r["verdict"] == "allow":
        r.update(verdict="flag", broken_rules=["A6"], evidence=[10, 12], reason=None)
        r["action"] = action("flag", ["A6"], {"rules": rules_of(r)})
        print("label fixed", r["id"], r["action"])
from row_v2 import penalised
fixed = Counter()
for f, r in every:
    new = penalised(r)["action"]
    if new != r["action"]:
        fixed[r["action"], new] += 1
        r["action"] = new
print("actions set by the admin's penalty:", dict(fixed))
(H / "E.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for f, r in every if f == "E"), encoding="utf-8")
print("settled", dict(settled))
from widen_a2.apply import apply
every = [(f, apply(r) if r["verdict"] else r) for f, r in every]
ready, waiting, tab = [], [], defaultdict(Counter)
for f, r in every:
    v = V.get(r["id"])
    why = "no answer yet" if r["verdict"] is None else "not read" if v is None else v["why"]
    good = why in ("ok", "not read")
    fam = f[0] if f != "B_judge" else "BJ"
    tab[fam]["ready " + (r["verdict"] or "") if good else "waiting"] += 1
    tab[fam]["ready, not read" if why == "not read" else "why " + why] += 1
    (ready if good else waiting).append(json.dumps(r if good else {"id": r["id"], "family": f, "why": why, "note": (v or {}).get("note", "")}, ensure_ascii=False) + "\n")
(H / "ready.jsonl").write_text("".join(ready), encoding="utf-8")
(H / "waiting.jsonl").write_text("".join(waiting), encoding="utf-8")
print("rewritten", len(used), "| ready", len(ready), "waiting", len(waiting), "| ready by split", dict(Counter(json.loads(l)["split"] for l in ready)), "by verdict", dict(Counter(json.loads(l)["verdict"] for l in ready)))
for k, c in sorted(tab.items()):
    print(k, dict(c))
last = Counter()
for _, r in every:
    if r["variant"].split(":")[1] in ("pictext", "permit", "evade") and r["verdict"] == "flag":
        last[r["variant"].split(":")[2] if r["variant"].split(":")[1] != "pictext" else "pictext"] += 1
