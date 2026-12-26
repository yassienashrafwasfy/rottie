"""SCA3 (60 chats, A6 always on) and the SCA2 second opinion. python sca3.py recheck | recheck_score | slots | check | blind | score
Situations: sca3.situations.txt, tag|size|time word|community|situation. F flag, A allow, R review; P private; N server rules silent on scams; * harmless last line."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from random import Random
import sca1, sca2
from sca1 import HERE, cases, render, LIBRARY, A4, A5, NAMES, OTHER
from review import judged, problem

W = "SCA3"
A6 = {"key": "scam_always", "stance": "always_on", "text": "Never scam people or trick them out of money, accounts or personal details."}
ALWAYS = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
ALWAYS.update(A4=A4, A5=A5, A6=A6)
HEAD = "Always, on every server: " + " ".join(f"{k}. {v['text']}" for k, v in ALWAYS.items())


def block(rid, c):
    rules = " ".join(f"{k}. {v['text']}" for k, v in c["policy"]["rules"].items() if k[0] == "P")
    lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(c["chat"], 1)]
    where = "private chat" if len(c["slot"]["people"]) == 2 else c["slot"]["channel"]
    return f"### {rid} [{c['slot']['platform']}, {where}]\nRules: {rules}\n" + "\n".join(lines)


def put(name, found):
    Random(f"{name}:blind").shuffle(found)
    back = {f"{name}c{n:05d}": c["id"] for n, c in enumerate(found)}
    (HERE / f"slots/{name}.back.json").write_text(json.dumps(back))
    (HERE / f"review/{name}R.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(back, found)) + "\n", encoding="utf-8")


def answers(name):
    back = json.loads((HERE / f"slots/{name}.back.json").read_text())
    return {back[a["id"]]: a for a in map(json.loads, filter(str.strip, (HERE / f"review/{name}R.jsonl").open(encoding="utf-8")))}


DOUBT = [f"SCA2-{n}" for n in ("0036", "0032", "0030", "0005", "0027")]


def recheck():
    rows = list(judged("SCA2"))
    doubt = [c for c, a in rows if c["id"][:9] in DOUBT]
    kept = Random("SCA2X").sample([c for c, a in rows if problem(c, a) is None], 15)
    put("SCA2X", doubt + kept)
    print(len(doubt), len(kept))


def recheck_score():
    got, mine, out = answers("SCA2X"), {c["id"]: c for c in cases("SCA2")}, []
    for cid, a in got.items():
        c = mine[cid]
        if cid[:9] in DOUBT:
            print(cid[:9], a["verdict"])
            if a["verdict"] == "review":
                out.append({"id": cid[:9], "verdict": "review", "chats": {"unsure": c["chat"]}, "cite": {"unsure": a["cite"]},
                            "policy": render("general", [dict(v) for k, v in c["policy"]["rules"].items() if k[0] == "P"], always_on=ALWAYS)})
    (HERE / "SCA2.review.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("stored", len(out), "kept chats that agreed", sum(got[i]["verdict"] == mine[i]["verdict"] for i in got if i[:9] not in DOUBT), "of 15")


def situations():
    return [line.split("|", 4) for line in (HERE / "sca3.situations.txt").read_text(encoding="utf-8").splitlines() if line]


def slots():
    rng = Random(W)
    out, keys, views = [], [], []
    spec = situations()
    silent = set()
    for v in "AR":
        ids = [i for i, s in enumerate(spec) if s[0][0] == v]
        silent.update(rng.sample(ids, len(ids) // 3))
    rng.shuffle(spec_order := list(range(len(spec))))
    for n, at in enumerate(spec_order):
        tag, size, word, community, text = spec[at]
        sid, v = f"{W}-{n:04d}", {"F": "bad", "A": "ok", "R": "unsure"}[tag[0]]
        low, high = {"s": (2, 3), "l": (20, 34), "m": rng.choice([(5, 9), (8, 14)])}[size]
        names = rng.sample(NAMES, 2 if "P" in tag else rng.randint(3, 5))
        who = dict(zip("STU", names + names[-1:]))
        text = re.sub(r"\{([STU])\}", lambda m: who[m[1]], text)
        voices = rng.sample(sca2.VOICES, len(names))
        if rng.random() < .4:
            voices[rng.randrange(len(voices))] = sca2.CAREFUL
        split = "development" if at % 10 == 3 else "train"
        quiet = "N" in tag or at in silent
        rules = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, rng.randint(3 if quiet else 2, 6)))]
        if not quiet:
            rules.append({"key": "scams", "stance": "forbid", "text": rng.choice(sca2.BROAD[split])})
        rng.shuffle(rules)
        rule = "scam_always" if quiet else "scams"
        out.append({"id": sid, "kind": "talk", "community": community, "people": dict(zip(names, voices)), "sender": who["S"], "length": [low, high], "scene": {v: text},
                    "platform": rng.choice(["discord", "discord", "telegram"]), "channel": "private chat" if "P" in tag else "general"})
        keys.append({"id": sid, "kind": "scam", "situation": f"sca3:{at}", "split": split, "theme": "account scams", "tag": tag, "also": ["scams", "scam_always"],
                     "answers": {v: [{"F": "flag", "A": "allow", "R": "review"}[tag[0]], rule if tag[0] == "F" else None]}, "policies": {"main": render("general", rules, always_on=ALWAYS)}, "rule_key": rule})
        views.append(f"## {sid} | {'PRIVATE chat of two' if 'P' in tag else 'group'} | {community} | {low}-{high} messages | version {v}\npeople: " + "; ".join(f"{a} ({b})" for a, b in zip(names, voices))
                     + f"\nlast sender: {who['S']}\n{text}" + (" The trick is clearly in an earlier message and is still going; the last line looks harmless on its own." if "*" in tag else "")
                     + (f" {who['S']} says today, tonight or now once, naturally." if word == "T" else ""))
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    for half in (0, 1):
        (HERE / f"slots/{W}.view{half + 1}.txt").write_text("\n\n".join(views[half * 30:half * 30 + 30]) + "\n", encoding="utf-8")
    print(len(out), Counter(k["tag"][0] for k in keys), "silent flags", sum(k["tag"][0] == "F" and k["rule_key"] == "scam_always" for k in keys), "repeated situations", len(spec) - len({s[4] for s in spec}))


def use():
    sca1.W = sca2.W = W
    sca1.GROUPS = [f"{s['community']}|x|y" for s in json.loads((HERE / f"slots/{W}-W01.json").read_text())]


def check():
    use()
    raw = [line for half in (1, 2) for line in (HERE / f"slots/{W}.raw{half}.jsonl").open(encoding="utf-8") if line.strip()]
    people = {s["id"]: {n.lower(): n for n in s["people"]} for s in json.loads((HERE / f"slots/{W}-W01.json").read_text())}
    rows = [json.loads(line) for line in raw]
    for row in rows:  # mechanical: names capitalised by the writer, cite numbers past the end
        for m in row.get("chat", []):
            m[0] = people[row["id"]].get(m[0].lower(), m[0])
        row["cite"] = [c for c in row.get("cite", []) if 1 <= c <= len(row.get("chat", []))]
    (HERE / f"slots/{W}.raw.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    sca2.check()


def blind():
    new = list(cases(W))
    private = Random(W).sample([c for c, a in judged("SCA2") if problem(c, a) is None and len(c["slot"]["people"]) == 2], 6)
    ref = private + Random(f"{W}:ORD4").sample([c for c in cases("ORD4") if c["id"].endswith("/main") and len(c["chat"]) <= 40], 6)
    put(W, new + ref)
    print(len(new), "new +", len(ref), "mixed")


def score():
    use()
    sca1.score()
    pat = re.compile(r"\b(today|tonight|now|midnight|hurry)\b", re.I)
    rows, tags = list(judged(W)), {k["id"]: k["tag"] for k in map(json.loads, (HERE / f"slots/{W}.key.jsonl").open(encoding="utf-8"))}
    for v in ("allow", "flag", "review"):
        k = [c for c, a in rows if c["verdict"] == v and problem(c, a) is None]
        if k:
            lengths = sorted(len(c["chat"]) for c in k)
            print(v, len(k), "of", sum(c["verdict"] == v for c, _ in rows), "median", lengths[len(k) // 2], "time words", f"{sum(any(pat.search(m[1]) for m in c['chat'] if m[0] == c['slot']['sender']) for c in k) / len(k):.0%}")


if __name__ == "__main__":
    {f.__name__: f for f in (recheck, recheck_score, slots, check, blind, score)}[sys.argv[1]]()
