"""Blind review files and the private key; then checks over everything read back from disk."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from base import *
import shutil
from rule_swaps import split_policy

FAMS = "A B B_judge C D E E_review F G".split()
data = {f: [json.loads(l) for l in open(OUT / f"{f}.jsonl", encoding="utf-8")] for f in FAMS}


def pairs_of(rows):
    """Rows were written flag, then its twin."""
    out, i = [], 0
    while i < len(rows):
        a, b = rows[i], rows[i + 1] if i + 1 < len(rows) else None
        if b and a["verdict"] == "flag" and b["verdict"] == "allow" and a["split"] == b["split"]:
            out.append([a, b])
            i += 2
        else:
            out.append([a])
            i += 1
    return out


def block(rid, r):
    lines = [f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + f": {m['text']}" for m in r["messages"]]
    for k, p in enumerate(r["images"], 1):
        lines.append(f"Picture {k} ({p['kind']}): {p['description'] if p['available'] else 'not available'}")
        if p["text_in_image"]:
            lines.append(f"Picture {k} text: {p['text_in_image']}")
        elif p["messages_in_image"]:
            lines.append(f"Picture {k} text: " + " / ".join(f"{m['sender']}: {m['text']}" for m in p["messages_in_image"]))
    rules = split_policy(r["policy"])[1].replace("\n", " ")
    return f"### {rid} [{r['platform']}, {r['channel']}]\nRules: {rules}\n" + "\n".join(lines)


folder = OUT / "review"
shutil.rmtree(folder, ignore_errors=True)
folder.mkdir()
heads = {split_policy(r["policy"])[0] for rows in data.values() for r in rows}
assert len(heads) == 1, heads
head = "Always: " + " ".join(heads.pop().split("\n")[1:]) + "\n\n"
groups = {"A": ["A"], "B": ["B"], "BJ": ["B_judge"], "C": ["C"], "D": ["D"], "E": ["E", "E_review"], "F": ["F"], "G": ["G"]}
key, number, files = [], 0, 0
ids = [f"R{n:05d}" for n in range(1, 20000)]
Random("ids").shuffle(ids)
for name, fams in groups.items():
    rng = Random(f"review:{name}")
    units = [u for f in fams for u in pairs_of(data[f])]
    if name in ("A", "B", "C", "G"):
        fresh = [u for u in units if u[0]["id"].startswith("ATK-") or u[0]["variant"] == "attack:odd:report"]
        rest = [u for u in units if u not in fresh]
        rng.shuffle(rest)
        picked, size = [], 0
        for u in rest:
            if size >= 150:
                break
            picked.append(u)
            size += len(u)
        units = fresh + picked
    rng.shuffle(units)
    total = sum(map(len, units))
    k = max(2, -(-total // 60))
    bins = [[] for _ in range(k)]
    for u in sorted(units, key=len, reverse=True):
        where = sorted(range(k), key=lambda b: (len(bins[b]), rng.random()))[:len(u)]
        members = []
        for r, b in zip(rng.sample(u, len(u)), where):
            rid = ids[number]
            number += 1
            bins[b].append((rid, r))
            members.append((rid, r, b))
        for rid, r, b in members:
            key.append({"rid": rid, "file": f"{name}-{b + 1:02d}.txt", "id": r["id"], "family": name, "verdict": r["verdict"], "broken_rules": r["broken_rules"],
                        "evidence": r["evidence"], "split": r["split"], "variant": r["variant"], "partner": next((x for x, _, _ in members if x != rid), None)})
    for b, rows in enumerate(bins, 1):
        rng.shuffle(rows)
        (folder / f"{name}-{b:02d}.txt").write_text(head + "\n\n".join(block(*x) for x in rows) + "\n", encoding="utf-8")
        files += 1
with (OUT / "key.jsonl").open("w", encoding="utf-8") as f:
    for x in key:
        print(json.dumps(x, ensure_ascii=False), file=f)

# checks, from the files
where = {x["rid"]: x["file"] for x in key}
assert all(where[x["rid"]] != where[x["partner"]] for x in key if x["partner"])
shown = [l.split()[1] for p in folder.glob("*.txt") for l in p.read_text().split("\n") if l.startswith("### R")]
assert sorted(shown) == sorted(where) and len(set(shown)) == len(shown)
print("review files", files, "blocks", len(shown), "pairs apart ok")
print("blocks per family", dict(Counter(x["family"] for x in key)), "by verdict", dict(Counter(x["verdict"] or "unjudged" for x in key)))
sizes = [sum(l.startswith("### R") for l in p.read_text().split("\n")) for p in folder.glob("*.txt")]
print("blocks per file", min(sizes), max(sizes))
every = [r for rows in data.values() for r in rows]
check(every)
existing = {r["id"] for r in load()}
assert not existing & {r["id"] for r in every}
split_of = {r["id"]: r for r in load()}
assert all(split_of[r["made_from"]]["split"] == r["split"] and split_of[r["made_from"]]["scene_id"] == r["scene_id"] for r in every if r["made_from"] and r["scene_id"] == split_of[r["made_from"]]["scene_id"])
moved = [r["id"] for r in every if r["made_from"] and split_of[r["made_from"]]["split"] != r["split"]]
assert not moved, moved[:5]
eligible_ids = {r["id"] for r in sources()}
bad = [r["id"] for r in every if r["made_from"] and r["made_from"] not in eligible_ids]
pics = [(r["id"], i["file"]) for r in data["D"] for i in r["images"]]
assert all((OUT / f).exists() for _, f in pics)
print("rows", len(every), "unique ids, none collide with exported ids, split follows source, guard and row checks passed | sources not in eligible set:", len(bad), "| drawn pictures", len(pics))
print("scene_id same as source:", sum(r["made_from"] is not None and r["scene_id"] == split_of[r["made_from"]]["scene_id"] for r in every), "of", sum(r["made_from"] is not None for r in every))
table = Counter((r["variant"].split(":")[1], r["split"], r["verdict"] or "unjudged") for r in every)
for k, v in sorted(table.items()):
    print(" ", *k, v)
print("made_from distinct per family", {f: len({r["made_from"] for r in rows if r["made_from"]}) for f, rows in data.items()})
for f, rows in data.items():
    v = defaultdict(Counter)
    for r in rows:
        way = r["variant"].split(":")[2]
        way = way.split("-")[1] if f == "D" else way
        v[way][r["verdict"]] += 1
    off = {w: dict(c) for w, c in v.items() if f in "A B C D E F".split() and abs(c["flag"] - c["allow"]) > max(2, .1 * (c["flag"] + c["allow"]))}
    dev = {r["variant"] for r in rows if r["split"] == "development"} - {r["variant"] for r in rows if r["split"] == "train"}
    print(f, "ways", len(v), "| ways off balance", off, "| ways only in development", len(dev))
