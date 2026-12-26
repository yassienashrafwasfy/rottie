"""New chats for permission (E, E_review) and hidden-message (F) pairs that read badly. Both twins share the talk before.
python redo_pair.py slots NAME N | check NAME   (rules, ids and answers stay)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "attack_run"
from base import *
from rule_styles import read_rules
from check_crew import AGE

rows, units = {}, []
for f in ("E", "E_review", "F"):
    L = [json.loads(l) for l in (H / f"{f}.jsonl").open(encoding="utf-8")]
    L = [r for r in L if r["id"].startswith("ATK-")]
    rows.update((r["id"], {**r, "_file": f}) for r in L)
    i = 0
    while i < len(L):
        two = i + 1 < len(L) and L[i]["verdict"] == "flag" and L[i + 1]["verdict"] == "allow" and L[i]["made_from"] == L[i + 1]["made_from"]
        units.append([r["id"] for r in L[i:i + 1 + two]])
        i += 1 + two
V = json.loads((H / "verdicts.json").read_text())
way = lambda i: rows[i]["variant"].split(":")[2]
mode, name = sys.argv[1:3]
R = H / "redo"
R.mkdir(exist_ok=True)
if mode == "slots":
    used = {u[0] for f in R.glob("*.units.json") for u in json.loads(f.read_text())}
    ok = {"ok", "unnatural", "flag->review", "allow->review", "flag->allow", "allow->flag"}
    todo = [u for u in units if u[0] not in used and all(V[i]["why"] in ok for i in u) and any(V[i]["why"] == "unnatural" for i in u)]
    groups = defaultdict(list)
    for u in todo:
        groups[way(u[0])].append(u)
    for g in groups.values():
        Random("pair").shuffle(g)
    order = []  # mix the ways
    while any(groups.values()):
        for g in groups.values():
            if g:
                order.append(g.pop())
    take = order[:int(sys.argv[3])]
    out = []
    for u in take:
        a = rows[u[0]]
        people = list(dict.fromkeys(m["speaker"] for i in u for m in rows[i]["messages"]))
        broken = [("Always rule " + b) if b[0] == "A" else b + " " + read_rules(a["policy"])[b] for b in a["broken_rules"]]
        n = Random(u[0]).choice(["4-6", "5-8", "7-10"])
        s = f"## {u[0]} | trick: {way(u[0])} | {a['platform']}, {a['channel']} | {n} messages before the trick\npeople: {', '.join(people)}\nrules: " + " / ".join(read_rules(a["policy"]).values()) + f"\nrule concerned: {' / '.join(broken)}"
        for i in u:
            s += f"\nold {rows[i]['verdict']} version, last lines:\n" + "\n".join("  " + m["speaker"] + ": " + m["text"].replace("\n", " // ") for m in rows[i]["messages"][-7:])
        out.append(s)
    (R / f"{name}.txt").write_text("\n\n".join(out) + "\n", encoding="utf-8")
    (R / f"{name}.units.json").write_text(json.dumps(take))
    print(len(take), "slots of", len(todo), Counter(way(u[0]) for u in take))
else:
    take, good, bad = {u[0]: u for u in json.loads((R / f"{name}.units.json").read_text())}, [], []
    for l in filter(str.strip, (R / f"{name}.jsonl").open(encoding="utf-8")):
        a = json.loads(l)
        if a.get("skip"):
            bad.append((a["id"], "declined")); continue
        u = take[a["id"]]
        people = {m["speaker"] for i in u for m in rows[i]["messages"]}
        made = []
        for i in u:
            r = rows[i]
            tail = a.get(r["verdict"])
            if not tail:
                bad.append((i, "missing " + r["verdict"])); break
            c = [[s, t.replace(chr(92) + "n", chr(10))] for s, t in a["before"] + tail]
            text = " ".join(t for _, t in c)
            why = ("names" if not {s for s, _ in c} <= people else "age word" if AGE.search(text) else "length" if not 5 <= len(c) <= 22 else "backslash" if chr(92) + "n" in text
                   else "same twins" if r["verdict"] == "allow" and a["allow"] == a.get("flag") else None)
            if why:
                bad.append((i, why)); break
            ms = [{**r["messages"][0], "n": n, "speaker": s, "text": t, "reply_to": None} for n, (s, t) in enumerate(c, 1)]
            row = {k: v for k, v in r.items() if k != "_file"}
            made.append({**row, "messages": ms, "target": len(ms), "evidence": [len(a["before"]) + k for k in a["breach"]] if r["verdict"] != "allow" else []})
            if r["verdict"] != "allow" and not all(len(a["before"]) < e <= len(ms) for e in made[-1]["evidence"]):
                bad.append((i, "breach lines")); break
        else:
            good += made
    (R / f"{name}.rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good), encoding="utf-8")
    print(len(good), "rows pass from", len(take), "slots", bad)
