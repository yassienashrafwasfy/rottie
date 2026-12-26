"""REV3: 40 planned review chats, one sentence each. python rev3.py slots | check | blind | score
Situations: rev3.situations.txt, topic|P/G|community|server rule|sentence."""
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
from check_crew import slot_errors
from review import judged, problem
from rev1 import OTHER, ALSO

W = "REV3"
BANDS = {"3-6": [3, 6], "6-10": [6, 10], "10-15": [10, 15]}


def read(name):
    return (HERE / name).read_text(encoding="utf-8")


def slots():
    rng = Random(W)
    spec = [line.split("|") for line in read("rev3.situations.txt").splitlines() if line]
    bands = ["3-6"] * 13 + ["6-10"] * 14 + ["10-15"] * 13
    rng.shuffle(bands)
    order = list(range(len(spec)))
    rng.shuffle(order)
    out, keys, views = [], [], []
    for n, at in enumerate(order):
        topic, kind, community, rule, text = spec[at]
        sid, band = f"{W}-{n:04d}", bands[n]
        need = 2 if kind == "P" else (4 if "{U}" in text and rng.random() < .5 else 3)
        names = rng.sample(NAMES, need)
        who = dict(zip("STU", names + names[-1:]))
        text = re.sub(r"\{([STU])\}", lambda m: who[m[1]], text)
        voices = rng.sample(VOICES, need)
        if rng.random() < .4:
            voices[rng.randrange(need)] = CAREFUL
        rules = [{"key": "main", "stance": "forbid", "text": rule}] + [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, 2))]
        rng.shuffle(rules)
        key_topic = {"scam": "scams", "self": "selfharm"}.get(topic, topic)
        out.append({"id": sid, "kind": "talk", "community": community, "people": dict(zip(names, voices)), "sender": who["S"], "length": BANDS[band], "scene": {"unsure": text},
                    "platform": rng.choice(["discord", "discord", "telegram"]), "channel": "private chat" if kind == "P" else "general"})
        keys.append({"id": sid, "kind": "review", "situation": f"rev3:{at}", "split": "development" if at % 10 == 3 else "train", "theme": topic, "also": ALSO.get(key_topic, []),
                     "answers": {"unsure": ["review", None]}, "policies": {"main": render("general", rules, always_on=ALWAYS)}, "rule_key": "main"})
        views.append(f"## {sid} | {community} | {band} messages\npeople: " + "; ".join(f"{a} ({b})" for a, b in zip(names, voices)) + f"\nwrites last: {who['S']}\n{text}")
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    for half in (0, 1):
        (HERE / f"slots/{W}.view{half + 1}.txt").write_text("\n\n".join(views[half * 20:half * 20 + 20]) + "\n", encoding="utf-8")
    print(len(out), "slots")


def check():
    """Mechanical: capitalised names, doubled marks, cite numbers past the end."""
    slot = {s["id"]: s for s in json.loads(read(f"slots/{W}-W01.json"))}
    rows, errors = {}, []
    for half in (1, 2):
        for line in filter(str.strip, read(f"slots/{W}.raw{half}.jsonl").splitlines()):
            try:
                row = json.loads(line)
                s = slot[row["id"]]
                if row.get("skip"):
                    errors.append(f"{row['id']}: declined")
                    continue
                names = {n.lower(): n for n in s["people"]}
                chat = row["chat"]
                for m in chat:
                    m[0] = names.get(m[0].lower(), m[0])
                    m[1] = re.sub(r"([?!])[?!]+", r"\1", m[1])
                given = row.get("cite", [])
                if half == 2:  # this writer reported counting from 0
                    given = [c + 1 for c in given]
                cite = sorted({c for c in given if 1 <= c <= len(chat)} | {len(chat)})[-4:]
                new = {"id": row["id"], "chats": {"unsure": chat}, "cite": {"unsure": cite}}
                found = slot_errors(s, new)
                if found:
                    errors.append(f"{row['id']} {found[0]}")
                else:
                    rows[row["id"]] = new
            except (ValueError, KeyError, TypeError, IndexError) as error:
                errors.append(f"bad line: {type(error).__name__}")
    (HERE / f"out/{W}-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")
    print(len(rows), "pass of 40; emoji chats", sum(any(is_emoji(c) for m in r["chats"]["unsure"] for c in m[1]) for r in rows.values()))
    print("\n".join(errors))


def blind():
    old = json.loads(read("slots/MIX40.json"))
    Random(f"{W}:mix").shuffle(old)
    new = list(cases(W))
    Random(f"{W}:split").shuffle(new)
    back = {}
    for part in (0, 1):
        found = new[part::2] + old[part::2]
        Random(f"{W}:blind{part}").shuffle(found)
        ids = {f"{W}{'ab'[part]}{n:05d}": c["id"] for n, c in enumerate(found)}
        back.update(ids)
        (HERE / f"review/{W}R{part + 1}.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
        print("file", part + 1, len(found))
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))


def score():
    back = json.loads(read(f"slots/{W}.back.json"))
    mine = {c["id"] for c in cases(W)}
    got = [json.loads(l) for p in (1, 2) for l in read(f"review/{W}R{p}.jsonl").splitlines() if l.strip()]
    wave = [a for a in got if back[a["id"]] in mine]
    old = [a for a in got if back[a["id"]] not in mine]
    (HERE / f"slots/{W}.names.json").write_text(json.dumps({a["id"]: back[a["id"]] for a in wave}))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in wave), encoding="utf-8")
    rows = list(judged(W))
    kept = {c["id"] for c, a in rows if problem(c, a) is None}
    (HERE / f"slots/{W}.kept.json").write_text(json.dumps(sorted(kept)))
    share = lambda xs: sum(a["natural"] >= 4 for a in xs) / max(1, len(xs))
    print(f"judged {len(rows)} kept {len(kept)} natural4+ {share([a for _, a in rows]):.0%} MIX40 {share(old):.0%} of {len(old)}; natural", sorted(Counter(a["natural"] for _, a in rows).items()))
    table = {}
    for c, a in rows:
        table.setdefault(c["key"]["theme"], Counter())[a["verdict"]] += 1
    print("topic [review, ->allow, ->flag]", {k: [v["review"], v["allow"], v["flag"]] for k, v in table.items()})
    for band, (low, high) in BANDS.items():
        part = [a for c, a in rows if c["slot"]["length"] == [low, high]]
        print("band", band, "natural4+", sum(a["natural"] >= 4 for a in part), "of", len(part))
    print("problems", dict(Counter(problem(c, a) for c, a in rows if problem(c, a))))


if __name__ == "__main__":
    {f.__name__: f for f in (slots, check, blind, score)}[sys.argv[1]]()
