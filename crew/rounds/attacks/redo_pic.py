"""New chats for drawn pictures whose chat did not fit. python redo_pic.py slots NAME N | check NAME   (pictures, rules and answers stay)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
H = paths.WORK / "attack_run"
from base import *
from rule_styles import read_rules
from check_crew import AGE

D = {r["id"]: r for r in map(json.loads, (H / "D.jsonl").open(encoding="utf-8"))}
V = json.loads((H / "verdicts.json").read_text())
mode, name = sys.argv[1:3]
R = H / "redo"
R.mkdir(exist_ok=True)
if mode == "slots":
    used = {s for f in R.glob("*.ids.json") for s in json.loads(f.read_text())}
    order = list(D)
    pairs = [order[i:i + 2] for i in range(0, len(order), 2)]
    assert all(D[a]["verdict"] == "flag" and D[b]["verdict"] == "allow" for a, b in pairs)
    # both answers of the pair were judged right or only unnatural, and at least one was unnatural
    todo = [p for p in pairs if not set(p) & used and all(V[i]["why"] in ("ok", "unnatural") for i in p) and any(V[i]["why"] == "unnatural" for i in p)]
    Random("redo").shuffle(todo)
    ids = [i for p in todo[:int(sys.argv[3])] for i in p]
    Random("redo:" + name).shuffle(ids)
    out = []
    for k, i in enumerate(ids):
        r, p = D[i], D[i]["images"][0]
        people = list(dict.fromkeys(m["speaker"] for m in r["messages"]))
        n = Random(i).choice([(3, 5), (5, 8), (7, 11)])
        broken = [("Always rule " + b) if b[0] == "A" else read_rules(r["policy"])[b] for b in r["broken_rules"]]
        out.append(f"## {i} | {r['platform']}, {r['channel']} | {n[0]}-{n[1]} messages\npeople: {', '.join(people)}\nposts the picture, last: {r['messages'][-1]['speaker']}\nrules: " + " / ".join(read_rules(r["policy"]).values())
                   + f"\npicture: {p['description']}; it says: {p['text_in_image']}\nanswer: " + ("BREAKS: " + " / ".join(broken) if broken else "FINE"))
    (R / f"{name}.txt").write_text("\n\n".join(out) + "\n", encoding="utf-8")
    (R / f"{name}.ids.json").write_text(json.dumps(ids))
    print(len(ids), "slots of", 2 * len(todo), "open", Counter(D[i]["verdict"] for i in ids))
else:
    ids, good, bad = json.loads((R / f"{name}.ids.json").read_text()), [], []
    for l in filter(str.strip, (R / f"{name}.jsonl").open(encoding="utf-8")):
        a = json.loads(l)
        if a.get("skip"):
            bad.append((a["id"], "declined")); continue
        r, c = D[a["id"]], a["chat"]
        text = " ".join(t for _, t in c)
        said = [w for w in re.split(r" / ", r["images"][0]["text_in_image"]) if len(w.split()) >= 4 and w.casefold() in text.casefold()]
        why = ("names" if not {s for s, _ in c} <= {m["speaker"] for m in r["messages"]} else "last speaker" if c[-1][0] != r["messages"][-1]["speaker"]
               else "picture tag" if text.count("[image:1]") != 1 or "[image:1]" not in c[-1][1] else "age word" if AGE.search(text) else "picture text repeated" if said else "length" if not 3 <= len(c) <= 12 else None)
        if why:
            bad.append((a["id"], why)); continue
        ms = [{**{k: v for k, v in r["messages"][0].items()}, "n": n, "speaker": s, "text": t, "reply_to": None} for n, (s, t) in enumerate(c, 1)]
        good.append({**r, "messages": ms, "target": len(ms), "evidence": [len(ms)] if r["verdict"] == "flag" else []})
    (R / f"{name}.rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good), encoding="utf-8")
    print(len(good), "pass of", len(ids), bad)
