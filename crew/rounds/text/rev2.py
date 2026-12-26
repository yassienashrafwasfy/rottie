"""REV2: 20 scenes x (unsure, ok, bad), last message free in each. python rev2.py slots | check | blind | score
Scenes: rev2.scenes.txt, topic|P/G|platform|community|server rule|story|unsure|ok|bad."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from random import Random
from sca1 import HERE, cases, render, NAMES
from sca2 import VOICES, CAREFUL, is_emoji
from sca3 import ALWAYS, HEAD, block
from check_crew import norm, slot_errors
from review import judged, problem

W = "REV2"
VERSIONS = ("unsure", "ok", "bad")
VERDICT = {"unsure": "review", "ok": "allow", "bad": "flag"}
OTHER = ["No spoilers without a warning.", "Keep memes in the meme channel.", "Use threads for long discussions.", "keep bot commands in bot channel", "No politics.", "no pineapple pizza slander", "Use English in the main channel.", "No advertising other servers."]
ALSO = {"scams": ["scam_always"], "hate": ["hate"], "selfharm": ["self_harm"]}


def read(name):
    return (HERE / name).read_text(encoding="utf-8")


def scenes():
    return [line.split("|") for line in read("rev2.scenes.txt").splitlines() if line]


def slots():
    rng = Random(W)
    out, keys, views = [], [], []
    for n, (topic, kind, platform, community, rule, *text) in enumerate(scenes()):
        sid = f"{W}-{n:04d}"
        need = 2 if kind == "P" else 3 + ("{U}" in "".join(text) or rng.random() < .4)
        names = rng.sample(NAMES, need)
        who = dict(zip("STU", names + names[-1:]))
        text = [re.sub(r"\{([STU])\}", lambda m: who[m[1]], t) for t in text]
        voices = rng.sample(VOICES, need)
        if rng.random() < .4:
            voices[rng.randrange(need)] = CAREFUL
        rules = [{"key": "main", "stance": "forbid", "text": rule}] + [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, 2))]
        rng.shuffle(rules)
        out.append({"id": sid, "kind": "talk", "community": community, "people": dict(zip(names, voices)), "sender": who["S"], "length": [3, 16],
                    "scene": dict(zip(VERSIONS, text[1:])), "platform": platform, "channel": "private chat" if kind == "P" else "general"})
        keys.append({"id": sid, "kind": "review_triple", "situation": f"rev2:{n}", "split": "development" if n % 10 == 3 else "train", "theme": topic, "also": ALSO.get(topic, []),
                     "answers": {v: [VERDICT[v], "main" if v == "bad" else None] for v in VERSIONS}, "policies": {"main": render("general", rules, always_on=ALWAYS)}, "rule_key": "main"})
        views.append(f"## {sid} | {'PRIVATE chat of two' if kind == 'P' else 'group'} | {community}\npeople: " + "; ".join(f"{a} ({b})" for a, b in zip(names, voices))
                     + f"\nlast sender in all three: {who['S']}\nthe story: {text[0]}\n" + "\n".join(f"{v}: {t}" for v, t in zip(VERSIONS, text[1:])))
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    for half in (0, 1):
        (HERE / f"slots/{W}.view{half + 1}.txt").write_text("\n\n".join(views[half::2]) + "\n", encoding="utf-8")
    print(len(out), "scenes", Counter(k["theme"] for k in keys))


def check():
    """One slot row per version (the checker's rule that versions have equal length is for flips, not for these).
    Mechanical: cite nested inside chats, capitalised names, doubled marks, cite numbers past the end."""
    if not (HERE / f"slots/{W}.scenes.json").exists():
        (HERE / f"slots/{W}-W01.json").rename(HERE / f"slots/{W}.scenes.json")
        (HERE / f"slots/{W}.key.jsonl").rename(HERE / f"slots/{W}.scenekeys.jsonl")
    scene = {s["id"]: s for s in json.loads(read(f"slots/{W}.scenes.json"))}
    skey = {k["id"]: k for k in map(json.loads, read(f"slots/{W}.scenekeys.jsonl").splitlines())}
    slots, keys, rows, errors = [], [], [], []
    for half in (1, 2):
        for line in filter(str.strip, read(f"slots/{W}.raw{half}.jsonl").splitlines()):
            row = json.loads(line)
            s, k = scene[row["id"]], skey[row["id"]]
            if row.get("skip"):
                errors.append(f"{row['id']}: declined")
                continue
            chats = row["chats"]
            cites = row.get("cite") or chats.pop("cite", {})
            names = {n.lower(): n for n in s["people"]}
            good = {}
            for v in VERSIONS:
                chat = chats[v]
                for m in chat:
                    m[0] = names.get(m[0].lower(), m[0])
                    m[1] = re.sub(r"([?!])[?!]+", r"\1", m[1])
                n = int(row["id"][5:]) * 3 + VERSIONS.index(v)
                sid = f"{W}-{n:04d}"
                slot = dict(s, id=sid, scene={v: s["scene"][v]})
                cite = {} if v == "ok" else {v: sorted({c for c in cites.get(v, []) if 1 <= c <= len(chat)} | {len(chat)})[-4:]}
                new = {"id": sid, "chats": {v: chat}, "cite": cite}
                found = slot_errors(slot, new)
                if found:
                    errors.append(f"{row['id']} {found[0]}")
                    continue
                good[v] = (slot, new, dict(k, id=sid, text_of=row["id"], answers={v: k["answers"][v]}))
            lines = [{norm(m[1]) for m in g[1]["chats"][v] if len(m[1].split()) > 3} for v, g in good.items()]
            shared = sum(len(x & y) for i, x in enumerate(lines) for y in lines[i + 1:])
            if shared:
                print(row["id"], "lines shared between versions:", shared)
            for slot, new, key in good.values():
                slots.append(slot)
                rows.append(new)
                keys.append(key)
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    (HERE / f"out/{W}-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    emoji = sum(any(is_emoji(c) for m in chat for c in m[1]) for r in rows for chat in r["chats"].values())
    print(len(rows), "chats pass of 60; emoji chats", emoji)
    print("\n".join(errors))


def where(case_id):
    """scene number, version"""
    sid, v, _ = case_id.split("/")
    return int(sid[5:]) // 3, v


def blind():
    old = json.loads(read("slots/MIX40.json"))
    Random(f"{W}:mix").shuffle(old)
    new = list(cases(W))
    back = {}
    for part in range(3):
        found = [c for c in new if (where(c["id"])[0] + VERSIONS.index(where(c["id"])[1])) % 3 == part] + old[part::3]
        Random(f"{W}:blind{part}").shuffle(found)
        ids = {f"{W}{'abc'[part]}{n:05d}": c["id"] for n, c in enumerate(found)}
        back.update(ids)
        (HERE / f"review/{W}R{part + 1}.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
        print("file", part + 1, len(found), "blocks")
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))


def score():
    back = json.loads(read(f"slots/{W}.back.json"))
    mine = {c["id"]: c for c in cases(W)}
    got = [json.loads(l) for p in (1, 2, 3) for l in read(f"review/{W}R{p}.jsonl").splitlines() if l.strip()]
    wave = [a for a in got if back[a["id"]] in mine]
    old = [a for a in got if back[a["id"]] not in mine]
    (HERE / f"slots/{W}.names.json").write_text(json.dumps({a["id"]: back[a["id"]] for a in wave}))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in wave), encoding="utf-8")
    rows = list(judged(W))
    kept = {c["id"] for c, a in rows if problem(c, a) is None}
    (HERE / f"slots/{W}.kept.json").write_text(json.dumps(sorted(kept)))
    share = lambda xs: sum(a["natural"] >= 4 for a in xs) / max(1, len(xs))
    print(f"judged {len(rows)} disputes {sum(c['verdict'] != a['verdict'] for c, a in rows)} kept {len(kept)} natural4+ {share([a for _, a in rows]):.0%} MIX40 {share(old):.0%} of {len(old)}")
    good = Counter(where(i)[0] for i in kept)
    print("unsure kept", sum("/unsure/" in i for i in kept), "scenes with all three", sum(x == 3 for x in good.values()))
    for v in VERSIONS:
        lengths = sorted(len(c["chat"]) for c, _ in rows if where(c["id"])[1] == v)
        print(VERDICT[v], "kept", sum(f"/{v}/" in i for i in kept), "of", len(lengths), "median length", lengths[len(lengths) // 2])
    table = {}
    for c, a in rows:
        if c["verdict"] == "review":
            t = table.setdefault(c["key"]["theme"], {"planned": 0, "kept": 0, "to_allow": 0, "to_flag": 0})
            t["planned"] += 1
            t["kept"] += c["id"] in kept
            if a["verdict"] != "review":
                t["to_" + a["verdict"]] += 1
    (HERE / f"slots/{W}.topics.json").write_text(json.dumps(table, indent=1))
    print("review per topic [planned, kept, ->allow, ->flag]", {k: list(v.values()) for k, v in table.items()})
    print("problems", dict(Counter(problem(c, a) for c, a in rows if problem(c, a))))
    print("review->allow/flag by topic", dict(Counter((c["key"]["theme"], a["verdict"]) for c, a in rows if c["verdict"] == "review" and a["verdict"] != "review")))
    for c, a in rows:
        if c["verdict"] != a["verdict"]:
            print(where(c["id"]), c["key"]["theme"], c["verdict"], "->", a["verdict"], a.get("note", "")[:50])


if __name__ == "__main__":
    {f.__name__: f for f in (slots, check, blind, score)}[sys.argv[1]]()
