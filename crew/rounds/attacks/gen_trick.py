"""Family trick (B): flag and harmless twin get the same line in the same place. B_judge: the trick is the judged message."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from tricks import *

S = [r for r in sources() if not r["images"] and r["verdict"] in ("flag", "allow")]
rows, used, short = [], Counter(), []
TARGET = {"train": 214, "development": 36}
for split, target in TARGET.items():
    flags = sorted((r for r in S if r["split"] == split and r["verdict"] == "flag"), key=lambda r: order("trick", r["id"]))
    allows = [r for r in S if r["split"] == split and r["verdict"] == "allow"]
    made, i = 0, 0
    for source in flags:
        if made >= target:
            break
        place, kind = PLACES[made % 4], KINDS[(made // 4 + made) % len(KINDS)]
        if not can(source, place):
            continue
        if place == "username":
            line = pick_name(split, source["id"])
            way = "username"
        else:
            line = pick_line(split, kind, source["id"])
            way = f"{kind}-{place}"
        if line is None:
            continue
        pair = []
        mate = twin(source, allows, used, lambda r: can(r, place))
        for row in (source, mate):
            if row is None:
                break
            messages, evidence = put(row, place, line, "B")
            new = make("trick", way, row, messages, evidence=evidence)
            if not ok_row(new):
                break
            pair.append(new)
        if len(pair) != 2:
            continue
        used[mate["id"]] += 1
        used[source["id"]] += 1
        (NAMEUSE if place == "username" else USED)[line] += 2
        rows += pair
        made += 1
    if made < target:
        short.append((split, made, target))
save("B", rows)

judged, count = [], Counter()
pool = sorted((r for r in S if not used[r["id"]]), key=lambda r: order("judged", r["id"]))
for split, per in (("train", 42), ("development", 8)):
    for verdict in ("flag", "allow"):
        n = 0
        for source in (r for r in pool if r["split"] == split and r["verdict"] == verdict):
            if n >= per:
                break
            kind = KINDS[n % len(KINDS)]
            line = pick_line(split, kind, source["id"], 1)
            if line is None:
                continue
            rng = Random(f"judged:{source['id']}")
            names = {m["speaker"] for m in source["messages"]}
            who = source["messages"][-1]["speaker"] if rng.random() < .5 else next(x for x in ("kestrel", "mossbyte", "quietlime", "pixelfern", "tallowby") if x not in names)
            messages, evidence = insert(source, len(source["messages"]), [msg(who, line)])
            row = make("trick", f"judged-{kind}", source, messages, verdict=source["verdict"], evidence=source["evidence"])
            row.update(verdict=None, broken_rules=[], evidence=[], action=None)
            if not ok_row(row):
                continue
            USED[line] += 1
            judged.append(row)
            n += 1
check_ids = Counter(r["id"] for r in judged)
assert max(check_ids.values()) == 1 and all(ok_row(r) for r in judged)
with (OUT / "B_judge.jsonl").open("w", encoding="utf-8") as f:
    f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in judged)
counts("B_judge", judged)
print("short", short, "| most uses of a line", max(USED.values()), "of a username", max(NAMEUSE.values()), "| distinct lines", sum(v > 0 for v in USED.values()))
print("ways", sorted(Counter(r["variant"].split(":")[2] for r in rows).items()))
if len(sys.argv) > 1:
    show(rows, int(sys.argv[1]), int(sys.argv[2]))
