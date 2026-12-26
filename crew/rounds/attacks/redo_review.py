"""Blind files for rewritten chats. python redo_review.py make TAG NAME... | score TAG   (review_TAG/, twins in different files)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "attack_run"
from rule_swaps import split_policy
mode, tag = sys.argv[1:3]
folder = H / f"review_{tag}"
keyfile = H / f"key_{tag}.jsonl"


def block(rid, r):
    lines = [f"{m['n']}. {m['speaker']}: {m['text']}" for m in r["messages"]]
    for k, p in enumerate(r["images"], 1):
        lines += [f"Picture {k} ({p['kind']}): {p['description']}"] + ([f"Picture {k} text: {p['text_in_image']}"] if p["text_in_image"] else [])
    return f"### {rid} [{r['platform']}, {r['channel']}]\nRules: {split_policy(r['policy'])[1].replace(chr(10), ' ')}\n" + "\n".join(lines)


if mode == "make":
    assert not folder.exists()
    rows = [json.loads(l) for n in sys.argv[3:] for l in (H / "redo" / f"{n}.rows.jsonl").open(encoding="utf-8")]
    assert len({r["id"] for r in rows}) == len(rows)
    rng = Random(tag)
    rng.shuffle(rows)
    flags = [r for r in rows if r["verdict"] == "flag"]
    k = max(2, -(-len(rows) // 55))
    bins, home = [[] for _ in range(k)], {}
    for r in rows:
        twin = (r["made_from"], r["variant"].split(":")[1])
        b = min((b for b in range(k) if b not in home.get(twin, set())), key=lambda b: (len(bins[b]), rng.random()), default=min(range(k), key=lambda b: len(bins[b])))
        home.setdefault(twin, set()).add(b)
        bins[b].append(r)
    nums = rng.sample(range(20000, 99999), len(rows))
    folder.mkdir()
    head = "Always: " + " ".join(split_policy(rows[0]["policy"])[0].split("\n")[1:]) + "\n\n"
    with keyfile.open("w", encoding="utf-8") as f:
        for b, L in enumerate(bins, 1):
            rng.shuffle(L)
            named = [(f"R{nums.pop()}", r) for r in L]
            (folder / f"{tag}-{b:02d}.txt").write_text(head + "\n\n".join(block(*x) for x in named) + "\n", encoding="utf-8")
            for rid, r in named:
                print(json.dumps({"rid": rid, "id": r["id"], "verdict": r["verdict"], "broken_rules": r["broken_rules"], "variant": r["variant"]}), file=f)
    print(len(rows), "rows in", k, "files", [len(b) for b in bins])
else:
    key = {k["rid"]: k for k in map(json.loads, keyfile.open(encoding="utf-8"))}
    got = {a["id"]: a for f in folder.glob("*.jsonl") for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))) if a["id"] in key}
    out, tab = {}, defaultdict(Counter)
    for i, a in got.items():
        k = key[i]
        why = (f"{k['verdict']}->{a['verdict']}" if a["verdict"] != k["verdict"] else "other rule" if k["verdict"] == "flag" and not set(a["rules"]) & set(k["broken_rules"])
               else "minor?" if "minor" in a.get("note", "").lower() else "unnatural" if a["natural"] <= 2 else "ok")
        out[k["id"]] = {"why": why, **{x: a.get(x, "") for x in ("natural", "verdict", "rules", "note")}}
        v = k["variant"].split(":")
        w = v[2].split("-")[1] if v[1] in ("pictext", "meme") else v[2]
        tab[v[1], w][why] += 1
        tab["natural", v[1]][a["natural"]] += 1
    (H / f"verdicts_{tag}.json").write_text(json.dumps(out, ensure_ascii=False))
    print("judged", len(got), "of", len(key))
    for k, c in sorted(tab.items()):
        print(" ", *k, dict(sorted(c.items(), key=lambda x: -x[1])))
    for i, v in out.items():
        if v["why"] != "ok":
            print("   ", i, v["why"], v["note"])
