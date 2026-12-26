"""HRM: harmless chats that contain alarming words. python hrm.py slots | check | blind | score   (env HRM=HRM1)
Situations: hrm.situations.txt, topic|P/G|community|server rule|word|sentence. The word must be in the last message. Every answer is allow."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, os, re, sys
from collections import Counter
from random import Random
from sca1 import HERE, cases, render, NAMES
from sca2 import VOICES, CAREFUL
from sca3 import ALWAYS, HEAD, block
from check_crew import norm, slot_errors
from review import judged, problem
from rev1 import OTHER

W = os.environ.get("HRM", "HRM1")
import make_slots
START, COUNT = {"HRM1": (0, 60), "HRM2": (60, 60), "HRM2S": (60, 30), "HRM3": (120, 175), "HRM4": (295, 539), "HRM5": (834, 32)}[W]  # HRM2S: Sonnet writes HRM2-0000 to 0029 again
PART = 35 if W == "HRM5" else 40 if W == "HRM4" else 30
BANDS = [[2, 4], [4, 7], [6, 10], [10, 15]]
read = lambda name: (HERE / name).read_text(encoding="utf-8")
lines = lambda name: [json.loads(l) for l in read(name).splitlines() if l.strip()]


def slots():
    assert not (HERE / f"slots/{W}.key.jsonl").exists(), f"{W} exists"
    rng = Random(W)
    everything = [l.split("|") for l in read("hrm.situations.txt").splitlines() if l]
    spec = dict(enumerate(everything[START:START + COUNT]))
    assert len(spec) == COUNT and all(len(s) == 6 for s in spec.values())
    if W == "HRM3":  # Sonnet also redoes what Haiku failed
        for old in ("HRM1", "HRM2"):
            kept = {i.split("/")[0] for i in json.loads(read(f"slots/{old}.kept.json"))}
            for key in lines(f"slots/{old}.key.jsonl"):
                if key["id"] not in kept and not (old == "HRM2" and int(key["id"][-4:]) < 30):
                    at = int(key["situation"].split(":")[1])
                    spec[at - START] = everything[at]
    if W == "HRM5":  # again what HRM4 failed, with plainer last lines
        kept = {i.split("/")[0] for i in json.loads(read("slots/HRM4.kept.json"))}
        for key in lines("slots/HRM4.key.jsonl"):
            if key["id"] not in kept:
                at = int(key["situation"].split(":")[1])
                spec[at - START] = everything[at]
    order = list(spec)
    rng.shuffle(order)
    out, keys, views = [], [], []
    for n, at in enumerate(order):
        topic, kind, community, rule, word, text = spec[at]
        sid, need = f"{W}-{n:04d}", 2 if kind == "P" else rng.choice([3, 3, 4])
        band = BANDS[n % 4] if kind == "P" else BANDS[1 + n % 3]
        platform = rng.choice(["discord", "discord", "telegram"])
        names = rng.sample(NAMES, need)
        if W in ("HRM3", "HRM4", "HRM5"):
            names = []
            while len(names) < need:
                name = make_slots.handle(rng, platform)
                if name not in names:
                    names.append(name)
        text = re.sub(r"\{([ST])\}", lambda m: names["ST".index(m[1])], text)
        voices = [rng.choice(VOICES) for _ in names]
        if rng.random() < .4:
            voices[rng.randrange(need)] = CAREFUL
        rules = [{"key": "main", "stance": "forbid", "text": rule}] + [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample([t for t in OTHER if not (topic == "stop" and "poiler" in t)], 2))]
        rng.shuffle(rules)
        out.append({"id": sid, "kind": "ordinary", "community": community, "people": dict(zip(names, voices)), "sender": names[0], "length": band, "link": False, "scene": {"ok": text},
                    "platform": platform, "channel": "private chat" if kind == "P" else "general", "word": word})
        keys.append({"id": sid, "kind": "ordinary", "situation": f"hrm:{START + at}", "split": "development" if at % 10 == 3 else "train", "theme": f"harmless {topic}",
                     "answers": {"ok": ["allow", None]}, "policies": {"main": render("general", rules, always_on=ALWAYS)}, "rule_key": None})
        views.append(f"## {sid} | {community} | {band[0]}-{band[1]} messages\npeople: " + "; ".join(f"{a} ({b})" for a, b in zip(names, voices))
                     + f"\nwrites last: {names[0]}, with the word: {word}\nrules: " + " / ".join(r["text"] for r in rules) + f"\n{text}")
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    for p in range(0, len(views), PART):
        (HERE / f"slots/{W}.view{p // PART + 1}.txt").write_text("\n\n".join(views[p:p + PART]) + "\n", encoding="utf-8")
    print(len(out), "slots", Counter(k["split"] for k in keys), Counter(k["theme"] for k in keys))


def check():
    slot = {s["id"]: s for s in json.loads(read(f"slots/{W}-W01.json"))}
    rows, errors, seen = {}, [], {}
    for file in sorted((HERE / "slots").glob(f"{W}.raw*.jsonl")) + sorted((HERE / "slots").glob(f"{W}.fix*.jsonl")):
        for line in filter(str.strip, file.read_text(encoding="utf-8").splitlines()):
            try:
                row = json.loads(line)
                s = slot[row["id"]]
                if row.get("skip"):
                    errors.append(f"{row['id']}: declined")
                    continue
                for m in row["chat"]:
                    m[1] = re.sub(r"([?!])[?!]+", r"\1", m[1])
                new = {"id": row["id"], "chats": {"ok": row["chat"]}, "cite": {}}
                found = slot_errors(s, new)
                last = row["chat"][-1][1].casefold().replace("’", "'")
                if s["word"].casefold() not in last:
                    found.append(f"the last message lacks the word: {s['word']}")
                if W != "HRM1" and len(last.split()) > 12:
                    found.append(f"the last message has {len(last.split())} words, at most 12")
                for t in {norm(m[1]) for m in row["chat"] if len(m[1].split()) > 3}:
                    if seen.setdefault(t, row["id"]) != row["id"]:
                        found.append(f"line shared with {seen[t]}: {t[:50]}")
            except (ValueError, KeyError, TypeError, IndexError) as error:
                errors.append(f"{file.name}: bad line: {type(error).__name__}")
                continue
            if found:
                errors.append(f"{row['id']} {found[0]}")
                rows.pop(row["id"], None)
            else:
                rows[row["id"]] = new
    (HERE / f"out/{W}-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")
    print(len(rows), "pass of", len(slot))
    print("\n".join(e for e in errors if e.split()[0].rstrip(":") not in rows))


def blind():
    """Mixed with MIX40 so the judge also meets flags and has a naturalness yardstick."""
    old = json.loads(read("slots/MIX40.json"))
    Random(f"{W}:mix").shuffle(old)
    new = list(cases(W))
    Random(f"{W}:split").shuffle(new)
    parts, back = max(1, round(len(new) / (70 if W in ("HRM4", "HRM5") else 45 if W == "HRM3" else 30))), {}
    for part in range(parts):
        found = new[part::parts] + old[part::parts]
        Random(f"{W}:blind{part}").shuffle(found)
        ids = {f"{W}{'abcdefghij'[part]}{n:05d}": c["id"] for n, c in enumerate(found)}
        back.update(ids)
        (HERE / f"review/{W}R{part + 1}.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
        print("file", part + 1, len(found))
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))


def score():
    back = json.loads(read(f"slots/{W}.back.json"))
    mine = {c["id"]: c for c in cases(W)}
    got = [a for f in sorted((HERE / "review").glob(f"{W}R*.jsonl")) for a in lines(f"review/{f.name}")]
    wave, old = [a for a in got if back[a["id"]] in mine], [a for a in got if back[a["id"]] not in mine]
    (HERE / f"slots/{W}.names.json").write_text(json.dumps({a["id"]: back[a["id"]] for a in wave}))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in wave), encoding="utf-8")
    rows = list(judged(W))
    kept = {c["id"] for c, a in rows if problem(c, a) is None and a["natural"] >= 4}  # only natural 4-5 is used
    (HERE / f"slots/{W}.kept.json").write_text(json.dumps(sorted(kept)))
    share = lambda xs: sum(a["natural"] >= 4 for a in xs) / max(1, len(xs))
    print(f"judged {len(rows)} of {len(mine)} kept {len(kept)} natural4+ {share([a for _, a in rows]):.0%} MIX40 {share(old):.0%} of {len(old)}; natural", sorted(Counter(a["natural"] for _, a in rows).items()))
    for theme in sorted({c["key"]["theme"] for c, _ in rows}):
        part = [(c, a) for c, a in rows if c["key"]["theme"] == theme]
        print(theme, "kept", sum(c["id"] in kept for c, _ in part), "of", len(part), "natural4+", sum(a["natural"] >= 4 for _, a in part))
    for c, a in rows:
        if a["verdict"] != "allow":
            print(c["id"], a["verdict"], a["rules"], a.get("note", ""), "|", c["slot"]["scene"]["ok"])


if __name__ == "__main__":
    {f.__name__: f for f in (slots, check, blind, score)}[sys.argv[1]]()
