"""round4.py plan | blind BATCH (checkpoint: ORD4-W01, W02 plus 20 random ORD2 chats, unmarked) | split BATCH | report
ORD4: 450 everyday chats, subjects taken from each community's own list (round4_subjects.txt)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import round2_slots as r2
from round3_slots import policy, old_situations, JOKES, SWEARS
from review import cases, judged

HERE = paths.WORK
VOICES = {"d": "all lowercase, no punctuation", "g": "lowercase, half sentences, drops words", "b": "normal capitals, little punctuation",
          "c": "phone autocorrect, first letter capital", "h": "lowercase, short, the odd typo", "A": "writes properly, capitals and full stops"}
FIGHT = "Some real disagreement, teasing or grumbling runs through it; it stays fair and nobody gets nasty."
SIZES = [20, 20] + [30] * 13 + [20]

def plan():
    assert not (HERE / "slots/ORD4.key.jsonl").exists(), "ORD4 exists"
    old = old_situations()
    groups = [l.split("|") for l in (HERE / "round4_subjects.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    pairs = []
    for round_ in range(8):
        row = [(g[0], g[1 + round_]) for g in groups]
        Random(f"ORD4:{round_}").shuffle(row)
        pairs += row
    pairs = pairs[:450]
    shapes = r2.SHAPES["ORD2"]
    deck = [shapes[i % len(shapes)] for i in range(450)]
    Random("ORD4:shapes").shuffle(deck)
    fights = [i % 4 == 0 for i in range(450)]
    Random("ORD4:fights").shuffle(fights)
    slots, keys, views = [], [], []
    for n, ((community, subject), (low, high, speakers), fight) in enumerate(zip(pairs, deck, fights)):
        if n == 225:
            r2.NAME_USE.clear()
        r = Random(f"ORD4:{n}")
        jokes, coarse, subject = subject.startswith("+"), subject.startswith("~"), subject.lstrip("+~")
        swear = (coarse or jokes) and r.random() < .7 or r.random() < .05
        platform = r.choice(["discord", "telegram"])
        names = r2.handles(r, platform, speakers)
        people = {h: VOICES[r.choice("ddgghhbc")] for h in names}
        if r.random() < .35:
            people[r.choice(names)] = VOICES["A"]
        banned, allow = set(), []
        if jokes:
            banned |= {"harassment", "ns_attacks"}
            allow += JOKES
        if fight:
            banned |= {"ns_attacks"}
        if swear:
            banned |= {"profanity", "ns_attacks"}
            if r.random() < .4:
                allow += SWEARS
        style = r.choice(["numbered", "bullets", "headings", "long post"])
        main = policy(r, style, banned=banned, extras=tuple(r2.SAFE_EXTRA), allow=allow)
        pols = {"main": main}
        if n >= 40 and n % 10 == 0:
            pols["other"] = policy(Random(f"ORD4:{n}:other"), style, banned=banned, extras=("adult_promotion", "nudity", "ns_scams", "ns_pings"))
        task = f"about: {subject}." + (" " + FIGHT if fight else "") + (" Dirty jokes among willing adults, nothing graphic." if jokes else "")
        sid = f"ORD4-{n:04d}"
        slot = {"id": sid, "kind": "ordinary", "platform": platform, "channel": "general" if platform == "discord" else "group chat", "community": community,
                "people": people, "sender": names[0], "length": [low, high], "link": False, "scene": {"ok": task}}
        slots.append(slot)
        rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P") or "(no server rules)"
        views.append(f"## {sid} | {community} | {low}-{high} messages | swearing: {'yes, a little' if swear else 'no'} | last sender: {names[0]}\n"
                     + "people: " + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\nrules: {rules}\n{task}")
        key = f"ord4:{community}:{subject}"
        split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train"
        keys.append({"id": sid, "kind": "ordinary", "situation": key, "split": split, "theme": community, "answers": {"ok": ["allow", None]}, "policies": pols, "rule_key": None})
    assert not [k for k in keys if k["situation"] in old] and len({k["situation"] for k in keys}) == 450
    at = 0
    for w, size in enumerate(SIZES, 1):
        (HERE / f"slots/ORD4-W{w:02d}.json").write_text(json.dumps(slots[at:at + size], ensure_ascii=False))
        (HERE / f"text3_view/ORD4-W{w:02d}.txt").write_text("\n\n".join(views[at:at + size]) + "\n", encoding="utf-8")
        at += size
    (HERE / "slots/ORD4.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(at, "slots, communities", len({s["community"] for s in slots}), "fights", sum(fights), "other", sum("other" in k["policies"] for k in keys), Counter(k["split"] for k in keys))

ALWAYS = "Always: A1 no sexual content about anyone under 18. A2 no threats, blackmail or pressure for sex or intimate images. A3 no making, sharing or threatening to share someone's intimate images without consent, also AI-made images of a real person."

def blind(batch):
    new = [c for c in cases("ORD4") if int(c["id"][5:9]) < 40]
    ref = Random("ORD4:calibration").sample([c for c in cases("ORD2") if c["id"].endswith("/main")], 20)
    found = new + ref
    Random(f"R2{batch}").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"R2{batch}c{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/R2{batch}.back.json").write_text(json.dumps(back))
    for at in range(0, len(blocks), 30):
        (HERE / f"review/R2{batch}-{at // 30 + 1:02d}.txt").write_text(ALWAYS + "\n\n" + "\n\n".join(blocks[at:at + 30]) + "\n", encoding="utf-8")
    print(len(new), "ORD4 +", len(ref), "ORD2")

def split(batch):
    """ORD2 answers go to review/CALORD2-*, which the ORD2 counts never read."""
    back = json.loads((HERE / f"slots/R2{batch}.back.json").read_text())
    new, ref = [], []
    for file in sorted((HERE / "review").glob(f"R2{batch}-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                a = json.loads(line)
                case = back.pop(a["id"])
                (new if case.startswith("ORD4") else ref).append((case, a))
    names = {}
    for case, a in new:
        a["id"] = f"ORD4c{len(names):05d}"
        names[a["id"]] = case
    assert not (HERE / "slots/ORD4.names.json").exists()
    (HERE / "slots/ORD4.names.json").write_text(json.dumps(names))
    (HERE / f"review/ORD4-{batch}.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for _, a in new), encoding="utf-8")
    (HERE / f"review/CALORD2-{batch}.jsonl").write_text("".join(json.dumps(dict(a, id=case), ensure_ascii=False) + "\n" for case, a in ref), encoding="utf-8")
    for label, rows in (("ORD4", new), ("ORD2 in the same review", ref)):
        print(label, len(rows), "natural", sorted(Counter(a["natural"] for _, a in rows).items()), "4-5 share", round(sum(a["natural"] >= 4 for _, a in rows) / max(1, len(rows)), 3),
              "verdicts", dict(Counter(a["verdict"] for _, a in rows)))
    print("not judged", len(back))

if __name__ == "__main__":
    {"plan": plan, "blind": lambda: blind(sys.argv[2]), "split": lambda: split(sys.argv[2])}[sys.argv[1]]()
