"""Haiku (HRM2) against Sonnet (HRM2S) on the same 30 situations. python hrm_compare.py setup | blind | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from random import Random
from statistics import mean
from sca1 import HERE, cases
from sca3 import HEAD, block

read = lambda n: (HERE / n).read_text(encoding="utf-8")
lines = lambda n: [json.loads(l) for l in read(n).splitlines() if l.strip()]


def setup():
    ids = {f"HRM2-{n:04d}" for n in range(30)}
    sw = lambda t: t.replace("HRM2-", "HRM2S-")
    slots = [s for s in json.loads(read("slots/HRM2-W01.json")) if s["id"] in ids]
    (HERE / "slots/HRM2S-W01.json").write_text(sw(json.dumps(slots, ensure_ascii=False)), encoding="utf-8")
    (HERE / "slots/HRM2S.key.jsonl").write_text("".join(sw(json.dumps(k, ensure_ascii=False)) + "\n" for k in lines("slots/HRM2.key.jsonl") if k["id"] in ids), encoding="utf-8")
    (HERE / "slots/HRM2S.view1.txt").write_text(sw(read("slots/HRM2.view1.txt")), encoding="utf-8")
    print(len(slots), "slots")


def blind():
    num = lambda c: c["id"].split("/")[0].split("-")[1]
    h = {num(c): c for c in cases("HRM2")}
    s = {num(c): c for c in cases("HRM2S")}
    both = sorted(h.keys() & s.keys())
    Random("cmp").shuffle(both)
    old = json.loads(read("slots/MIX40.json"))
    Random("cmp:old").shuffle(old)
    back = {}
    for f in (0, 1):
        found = [(h if (i + f) % 2 else s)[n] for i, n in enumerate(both)] + old[f * 6:f * 6 + 6]
        Random(f"cmp:{f}").shuffle(found)
        ids = {f"CMP{'ab'[f]}{i:04d}": c["id"] for i, c in enumerate(found)}
        back.update(ids)
        for judge in "xy":
            (HERE / f"review/HRMCMP{f + 1}{judge}.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
    (HERE / "slots/HRMCMP.back.json").write_text(json.dumps(back))
    print(len(both), "pairs,", len(back) // 2, "per file")


def score():
    back = json.loads(read("slots/HRMCMP.back.json"))
    got = {}
    for f in "12":
        for j in "xy":
            for a in lines(f"review/HRMCMP{f}{j}.jsonl"):
                got.setdefault(back[a["id"]], []).append(a)
    who = lambda i: "sonnet" if i.startswith("HRM2S-") else "haiku" if i.startswith("HRM2-") else "old"
    for w in ("haiku", "sonnet", "old"):
        g = [v for k, v in got.items() if who(k) == w]
        n = len(g)
        print(w, n, "mean", round(mean(a["natural"] for v in g for a in v), 2), "| both judges 4+:", sum(all(a["natural"] >= 4 for a in v) for v in g),
              "| single scores 4+:", sum(a["natural"] >= 4 for v in g for a in v), "of", sum(map(len, g)), "| not allow:", sum(any(a["verdict"] != "allow" for a in v) for v in g))
    print("judges agree on natural or not:", sum(len({a["natural"] >= 4 for a in v}) == 1 for v in got.values()), "of", len(got))
    avg = {k: mean(a["natural"] for a in v) for k, v in got.items()}
    win = [(avg[k.replace("HRM2-", "HRM2S-")], avg[k]) for k in avg if who(k) == "haiku" and k.replace("HRM2-", "HRM2S-") in avg]
    print("same situation: sonnet better", sum(s > h for s, h in win), "equal", sum(s == h for s, h in win), "haiku better", sum(s < h for s, h in win))


if __name__ == "__main__":
    {"setup": setup, "blind": blind, "score": score}[sys.argv[1]]()
