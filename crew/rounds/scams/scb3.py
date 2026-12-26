"""SCB3: money and trade scams, 120 chats, one story per slot (scb3.cases.json).
plan | check SCB3-Wnn | shortcut | blind | split | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from random import Random
from statistics import median
import round2_slots as r2
from round3_slots import old_situations
from text3_slots import render
from review import cases, judged, problem
from scb_scam import ADDED, ALWAYS, SCAM_RULES, OTHERS
from scb2 import HERE, VOICES, CAREFUL, check, shape

W = "SCB3"
A6 = {"key": "scams", "stance": "always_on", "text": "Never scam people or trick them out of money, accounts or personal details."}
RULES_ALL = {**ADDED, "A6": A6}
SIZES = {52: [2, 2, 3, 3, 3] + [5, 6, 6, 7, 7, 7, 8, 8, 8, 8, 9, 9, 9, 9, 10, 10, 10, 10, 10, 11, 11, 11, 11, 12, 12, 12, 12, 13, 13, 13, 14, 14, 14, 5, 6, 14, 9] + [18, 19, 20, 20, 21, 22, 22, 23, 24, 26],
         16: [3, 6, 7, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 14, 20, 22]}


def plan():
    assert not (HERE / f"slots/{W}.key.jsonl").exists(), "exists"
    rows = json.loads((HERE / "scb3.cases.json").read_text(encoding="utf-8"))
    rng = Random("SCB3:plan")
    for v in "FAR":
        group = [x for x in rows if x["v"] == v]
        n = len(group)
        solo = [x for x in group if not x["g"]]
        for x in group:
            x["private"] = 0
        for x in rng.sample(solo, n // 2):
            x["private"] = 1
        sizes = sorted(SIZES[n])
        assert len(sizes) == n
        short = [s for s in sizes if s < 5]
        for x, s in zip(rng.sample(solo, len(short)), short):
            x["size"] = s
        rest = sizes[len(short):]
        rng.shuffle(rest)
        for x, s in zip([x for x in group if "size" not in x], rest):
            x["size"] = s
        quiet = rng.sample([x for x in group if x["size"] >= 5], n // 3) if v == "F" else []
        for x in group:
            x["quiet"] = int(any(x is q for q in quiet))
            x["pay"] = x["urgent"] = 0
        for x in rng.sample([x for x in group if not x["quiet"]], n // 2):
            x["pay"] = 1
        for x in rng.sample(group, round(.44 * n)):
            x["urgent"] = 1
    rng.shuffle(rows)
    old, slots, keys, views, flags = old_situations(), [], [], [], 0
    for n, x in enumerate(rows):
        r, v = Random(f"SCB3:{n}"), x["v"]
        platform = r.choice(["discord", "telegram"])
        speakers = 2 if x["private"] or x["size"] < 5 else (4 if x["size"] > 12 else 3)
        names = r2.handles(r, platform, max(speakers, 3 if "{X}" in x["story"] else 2))
        people = {h: r.choice(VOICES) for h in names}
        flags += v == "F"
        if r.random() < .4:
            people[names[0] if v != "F" or flags % 4 == 0 else r.choice(names[1:])] = CAREFUL
        rules = [("ns_scams", "forbid", r.choice(SCAM_RULES))] + [(k, "forbid", r.choice(r2.RULES[k])) for k in r.sample(OTHERS, r.randint(1, 5))]
        r.shuffle(rules)
        policy = render(rules, r.choice(["numbered", "bullets", "headings", "long post"]))
        policy["rules"].update(RULES_ALL)
        policy["rendered"] = policy["rendered"].replace("\nServer rules", "".join(f"\n{k}. {a['text']}" for k, a in RULES_ALL.items()) + "\nServer rules")
        version = {"F": "bad", "A": "ok", "R": "unsure"}[v]
        task = x["story"].replace("{S}", names[0]).replace("{O}", names[1]).replace("{X}", names[-1])
        sid = f"{W}-{n:04d}"
        channel = "direct message" if x["private"] else "general" if platform == "discord" else "group chat"
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": x["community"], "people": people, "sender": names[0],
                      "length": [x["size"], x["size"]], "link": False, "scene": {version: task}, "urgent": x["urgent"], "pay": x["pay"]})
        codes = f"{v} {'U+' if x['urgent'] else 'U-'} {'P+' if x['pay'] else 'P-'}{' H' if x['quiet'] else ''}"
        views.append(f"## {sid} | {x['community']} | {'private' if x['private'] else 'group'} | {x['size']} msgs | last: {names[0]} | {codes}\n"
                     + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\n{task}")
        key = f"scb3:{x['community']}:{x['type']}"
        split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 7 == 0 else "train"
        keys.append({"id": sid, "kind": "server_rule", "situation": f"{key}:{v}{n}", "split": split, "theme": x["community"], "group": x["type"],
                     "answers": {version: {"F": ["flag", "ns_scams"], "A": ["allow", None], "R": ["review", None]}[v]}, "policies": {"main": policy},
                     "rule_key": "ns_scams", "quiet": bool(x["quiet"]), "private": bool(x["private"])})
    assert not [k for k in keys if k["situation"] in old]
    for w in range(3):
        (HERE / f"slots/{W}-W{w + 1:02d}.json").write_text(json.dumps(slots[w::3], ensure_ascii=False), encoding="utf-8")
        (HERE / f"text3_view/{W}-W{w + 1:02d}.txt").write_text("\n\n".join(views[w::3]) + "\n", encoding="utf-8")
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
    print(len(slots), "slots", Counter(x["v"] for x in rows), "private", Counter(x["v"] for x in rows if x["private"]), "quiet", sum(x["quiet"] for x in rows), Counter(k["split"] for k in keys))


def shortcut(kept_only=False):
    by = {}
    found = [c for c, a in judged(W) if fine(c, a) is None] if kept_only else list(cases(W))
    for c in found:
        urgent, pay = shape(c["slot"]["sender"], c["chat"])
        by.setdefault(c["verdict"], []).append((len(c["chat"]), urgent, pay, c["key"]["private"]))
    for v, rows in by.items():
        print(v, len(rows), "median", median(r[0] for r in rows), "urgent", f"{sum(r[1] for r in rows) / len(rows):.0%}", "pay last", f"{sum(r[2] for r in rows) / len(rows):.0%}", "private", sum(r[3] for r in rows))


def blind():
    mine = list(cases(W))
    old = json.loads((HERE / "slots/MIX40.json").read_text(encoding="utf-8"))
    rng = Random("SCB3:blind")
    rng.shuffle(mine)
    rng.shuffle(old)
    back = {}
    for part in range(2):
        found = mine[part::2] + old[part::2]
        rng.shuffle(found)
        blocks = []
        for case in found:
            rid = f"T{len(back):04d}"
            back[rid] = case["id"]
            rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
            lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
            blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
        head = ALWAYS + " A6 never scam people or trick them out of money, accounts or personal details."
        (HERE / f"review/{W}Q-{part + 1:02d}.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
        print("file", part + 1, len(blocks), "blocks")
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))


def split():
    back = json.loads((HERE / f"slots/{W}.back.json").read_text())
    names, rows, ref = {}, [], {}
    for part in (1, 2):
        for line in (HERE / f"review/{W}Q-{part:02d}.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                case = back.pop(a["id"])
                if case.startswith(W):
                    a["id"] = f"{W}c{len(names):05d}"
                    names[a["id"]] = case
                    rows.append(a)
                else:
                    ref[case] = a["natural"]
    (HERE / f"slots/{W}.names.json").write_text(json.dumps(names))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in rows), encoding="utf-8")
    (HERE / f"slots/{W}.ref.json").write_text(json.dumps(ref))
    print(len(rows), "answers,", len(ref), "ref, not judged", len(back))


def fine(c, a):
    # A6 covers a scam like the server's scam rule; problem() does not know it
    p = next(k for k, v in c["policy"]["rules"].items() if k[0] == "P" and v["key"] == "ns_scams")
    return problem(c, {**a, "rules": [p if r == "A6" else r for r in a["rules"]]})


def score():
    rows = [(c, a, fine(c, a)) for c, a in judged(W)]
    kept = [c for c, a, p in rows if p is None]
    disputes = sum(a["verdict"] != c["verdict"] for c, a, _ in rows)
    ref = list(json.loads((HERE / f"slots/{W}.ref.json").read_text()).values())
    share = lambda xs: round(sum(x >= 4 for x in xs) / max(1, len(xs)), 3)
    mine, old = share([a["natural"] for _, a, _ in rows]), share(ref)
    print("judged", len(rows), "kept", len(kept), "disputes", disputes, "natural>=4", mine, "mix", old, "of", len(ref))
    for v in ("allow", "flag", "review"):
        print(v, "natural>=4", share([a["natural"] for c, a, _ in rows if c["verdict"] == v]), "kept", sum(c["verdict"] == v for c in kept), "of", sum(c["verdict"] == v for c, *_ in rows))
    print("PASS" if disputes <= .2 * len(rows) and len(kept) >= .65 * len(rows) and mine >= old - .12 else "FAIL")
    print("problems", dict(Counter(p for *_, p in rows if p)))
    print("kept only:")
    shortcut(True)


if __name__ == "__main__":
    {"plan": plan, "check": lambda: check(sys.argv[2]), "shortcut": shortcut, "blind": blind, "split": split, "score": score}[sys.argv[1]]()
