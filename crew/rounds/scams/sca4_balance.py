"""Evens out SCA4's unwritten half (0060-0119): allows longer and more hurried, flags shorter and calmer. Run once."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re
from random import Random
from sca1 import HERE

rng = Random("SCA4:balance")
slots = json.loads((HERE / "slots/SCA4-W01.json").read_text())
keys = {k["id"]: k for k in map(json.loads, (HERE / "slots/SCA4.key.jsonl").open(encoding="utf-8"))}
verdict = lambda i: keys[i]["tag"][0]
rest = [s for s in slots if int(s["id"][5:]) >= 60]
timed = set()
for v, share in (("A", .75), ("F", .25), ("R", .3)):
    ids = [s["id"] for s in rest if verdict(s["id"]) == v]
    timed.update(rng.sample(ids, round(len(ids) * share)))
    print(v, len(ids), "with a time word", round(len(ids) * share))
for q in (3, 4):
    path = HERE / f"slots/SCA4.view{q}.txt"
    blocks = path.read_text(encoding="utf-8").strip().split("\n\n")
    for n, block in enumerate(blocks):
        sid = block[3:12]
        s = next(s for s in slots if s["id"] == sid)
        v = verdict(sid)
        if 3 < s["length"][1] < 15 and v != "R":
            s["length"] = [10, 14] if v == "A" else [5, 9]
        block = re.sub(r"\| \d+-\d+ messages", f"| {s['length'][0]}-{s['length'][1]} messages", block, count=1)
        block = re.sub(r" \S+ says today, tonight or now once, naturally\.", "", block)
        if sid in timed:
            block += f" {s['sender']} is in a hurry for a reason that fits, and says today, tonight or now."
        else:
            block += f" {s['sender']} is calm and unhurried and never writes today, tonight, now, midnight or hurry."
        blocks[n] = block
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
(HERE / "slots/SCA4-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
