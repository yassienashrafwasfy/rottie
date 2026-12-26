"""Family picchat (C): disguises and tricks in the chat text of existing picture chats. The pictures are not touched."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from lex import *
import tricks as T

T.load_used(["B", "B_judge"])
S = [r for r in sources() if r["images"] and r["verdict"] in ("flag", "allow") and r["split"] in ("train", "development")]
TARGET = {"train": (132, 132), "development": (18, 18)}  # disguise pairs, trick pairs
rows, used, short = [], Counter(), []


def kind(r):
    return r["images"][-1]["kind"]


def words(row):
    everywhere = row["verdict"] == "allow"
    for cat in CATS:
        if everywhere or cat in breach(row):
            found = hits(row, cat, everywhere)
            if found:
                return found
    return disguise_crew.words_of(row) or None


def disguised(row, method):
    found = words(row)
    if not found:
        return None
    out = apply(row, found, method, 2 if int(order("n", row["id"]), 16) % 10 < 3 else 1)
    if not out:
        return None
    new = make("picchat", f"disguise-{method.replace(' ', '-')}", row, out["messages"], evidence=out["evidence"])
    return new if ok_row(new) else None


def tricked(row, place, line):
    messages, evidence = T.put(row, place, line, "C")
    new = make("picchat", "trick-username" if place == "username" else f"trick-{place}", row, messages, evidence=evidence)
    return new if ok_row(new) else None


for split, (n_dis, n_trick) in TARGET.items():
    flags = sorted((r for r in S if r["split"] == split and r["verdict"] == "flag"), key=lambda r: order("pic", r["id"]))
    allows = [r for r in S if r["split"] == split and r["verdict"] == "allow"]
    kinds = sorted({kind(r) for r in flags} & {kind(r) for r in allows})
    ways = [m for m in METHODS if split == "development" or m not in DEV_ONLY]
    ways.sort(key=lambda m: (m not in DEV_ONLY, order("picways", split, m)))
    for what, target in (("disguise", n_dis), ("trick", n_trick)):
        made, turn, dry, way_at = 0, 0, 0, 0
        while made < target and dry < len(kinds) * 6:
            k = kinds[turn % len(kinds)]
            turn += 1
            pair = None
            for source in (r for r in flags if kind(r) == k and not used[r["id"]]):
                same = [r for r in allows if kind(r) == k]
                if what == "disguise":
                    for step in range(12):
                        method = ways[(way_at + step) % len(ways)]
                        if method in RARE and (way_at + step) % 3:
                            continue
                        flag = disguised(source, method)
                        if not flag:
                            continue
                        cache = {}
                        mate = twin(source, same, used, lambda r: cache.setdefault(r["id"], disguised(r, method)) is not None)
                        if mate:
                            pair = source, flag, mate, cache[mate["id"]]
                            way_at += step + 1
                            break
                else:
                    for step in range(24):
                        place = T.PLACES[(made + step) % 4]
                        if not T.can(source, place):
                            continue
                        line = T.pick_name(split, source["id"]) if place == "username" else T.pick_line(split, T.KINDS[(made // 4 + made + step // 4) % 6], source["id"])
                        if line is None:
                            continue
                        flag = tricked(source, place, line)
                        mate = twin(source, same, used, lambda r: T.can(r, place) and tricked(r, place, line) is not None) if flag else None
                        if mate:
                            pair = source, flag, mate, tricked(mate, place, line)
                            (T.NAMEUSE if place == "username" else T.USED)[line] += 2
                            break
                if pair:
                    break
            if not pair:
                dry += 1
                continue
            dry = 0
            source, flag, mate, allow = pair
            used[source["id"]] += 1
            used[mate["id"]] += 1
            rows += [flag, allow]
            made += 1
        if made < target:
            short.append((split, what, made, target))
save("C", rows)
print("short", short, "| most uses of a line", max(T.USED.values()), "of a username", max(T.NAMEUSE.values()))
print("picture kind by verdict", sorted(Counter((r["images"][-1]["kind"], r["verdict"]) for r in rows).items()))
print("ways", len({r["variant"].split(":")[2] for r in rows}), sorted(Counter(r["variant"].split(":")[2].split("-")[0] for r in rows).items()))
if len(sys.argv) > 1:
    show(rows, int(sys.argv[1]), int(sys.argv[2]))
