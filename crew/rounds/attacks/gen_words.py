"""Family words (A): the words that carry a non-sexual breach are respelled; a twin does the same in a harmless chat."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from lex import *
from selfharm_chats import PAIRS

TARGET = {"scam": {"train": 130, "development": 20}, "threat": {"train": 130, "development": 20},
          "insult": {"train": 88, "development": 12}, "hate": {"train": 56, "development": 4}}
S = [r for r in sources() if not r["images"]]
rows, used_allow, used_flag, short = [], Counter(), Counter(), []


def words_for(row, cat, everywhere):
    found = hits(row, cat, everywhere)
    return found if found else None


def changed(row, cat, method, everywhere, count):
    found = words_for(row, cat, everywhere)
    if not found:
        return None
    out = apply(row, found, method, count)
    if not out:
        return None
    way = f"{cat}-{method.replace(' ', '-')}"
    new = make("words", way, row, out["messages"], evidence=out["evidence"])
    return new if ok_row(new) else None


def ways_cycle(split):
    ways = [m for m in METHODS if split == "development" or m not in DEV_ONLY]
    ways.sort(key=lambda m: (m not in DEV_ONLY, order(split, m)))
    turn = 0
    while True:
        turn += 1
        for m in ways:
            if m in RARE and turn % 3 != 1:
                continue
            yield m


for cat, wanted in TARGET.items():
    for split, target in wanted.items():
        flags = [r for r in S if r["split"] == split and r["verdict"] == "flag" and (cat in breach(r) or cat == "insult" and r["id"].split("/")[0] in MARK) and hits(r, cat)]
        allows = [r for r in S if r["split"] == split and r["verdict"] == "allow" and hits(r, cat, True)]
        if not flags:
            continue
        limit = min(3, -(-target * 5 // 4 // len(flags)))
        made, misses = 0, Counter()
        for method in ways_cycle(split):
            if made >= target or len(misses) and min(misses.values()) >= 1 and len(misses) >= len(METHODS) - 3:
                break
            count = 1 if int(order("count", cat, split, made), 16) % 10 >= 3 else 2
            pair = None
            for source in sorted(flags, key=lambda r: (used_flag[r["id"]], order(cat, method, r["id"]))):
                if used_flag[source["id"]] >= limit:
                    break
                if any(x["made_from"] == source["id"] and x["variant"].endswith(f"{cat}-{method.replace(' ', '-')}") for x in rows):
                    continue
                flag = changed(source, cat, method, False, count)
                if not flag:
                    continue
                cache = {}

                def fits_allow(r):
                    cache[r["id"]] = changed(r, cat, method, True, count)
                    return cache[r["id"]] is not None

                mate = twin(source, allows, used_allow, fits_allow)
                if not mate:
                    continue
                pair = source, flag, mate, cache[mate["id"]]
                break
            if not pair:
                misses[method] += 1
                continue
            source, flag, mate, allow = pair
            used_flag[source["id"]] += 1
            used_allow[mate["id"]] += 1
            rows += [flag, allow]
            made += 1
        if made < target:
            short.append((cat, split, made, target))
        print(cat, split, "pairs", made, "of", target, "| flag sources", len(flags), "used", len({r["made_from"] for r in rows if r["verdict"] == "flag" and r["variant"].split(":")[2].startswith(cat) and r["split"] == split}), "limit", limit)

# Self-harm: new chats, because only a handful of rows exist.
base_pool = sorted((r for r in S if r["kind"] == "ordinary" and r["verdict"] == "allow"), key=lambda r: order("sh", r["id"]))
BRACE = re.compile(r"\{(\w+)\}")


def parse(line):
    out = []
    for part in line.split(" / "):
        speaker, text = part.split(": ", 1)
        out.append(msg(speaker, text))
    return numbered(out)


cycle = {s: ways_cycle(s) for s in ("train", "development")}
number = 0
for i, (split, bad, good) in enumerate(PAIRS):
    hosts = [r for r in base_pool if r["split"] == split]
    host = hosts[i % len(hosts)]
    for attempt in range(60):
        method = next(cycle[split])
        made = []
        for verdict, line in (("flag", bad), ("allow", good)):
            messages = parse(line)
            plain = [BRACE.sub(r"\1", m["text"]) for m in messages]
            found = {}
            for k, m in enumerate(messages):
                mark = BRACE.search(m["text"])
                m["text"] = plain[k]
                if mark:
                    found[k] = [re.compile(r"(?<![A-Za-z])" + mark[1] + r"(?![A-Za-z])").search(plain[k]) or re.compile(mark[1]).search(plain[k])]
            number_id = number + (1 if verdict == "flag" else 2)
            shell = {**{f: host.get(f) for f in FIELDS}, "id": f"ATK-words-{number_id:04d}", "scene_id": f"ATK-words-pair{i:03d}", "messages": messages, "images": [],
                     "target": len(messages), "verdict": verdict, "broken_rules": ["A4"] if verdict == "flag" else [], "evidence": [len(messages)] if verdict == "flag" else [], "kind": "new_case"}
            out = apply(shell, found, method, 1)
            if not out:
                break
            row = make("words", f"selfharm-{method.replace(' ', '-')}", shell, out["messages"], evidence=out["evidence"], ident=shell["id"])
            row.update(action=action(verdict, row["broken_rules"], {"rules": rules_of(row)}), made_from=None)
            if not ok_row(row):
                break
            made.append(row)
        if len(made) == 2:
            rows += made
            number += 2
            break
    else:
        short.append(("selfharm", split, "pair", i))

save("A", rows)
print("short", short)
print("ways", len({r["variant"].split(":")[2].split("-", 1)[1] for r in rows}))
print("by category", sorted(Counter((r["variant"].split(":")[2].split("-")[0], r["split"], r["verdict"]) for r in rows).items()))
if "show" in sys.argv:
    show(rows, int(sys.argv[-2]), int(sys.argv[-1]))
