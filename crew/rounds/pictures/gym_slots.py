"""gym_slots.py make GYM1 | check SLOT_FILE OUTPUT_FILE | blind GYM1 | gate GYM1
Chats about the gym photos kept in the first batch (grids/answers.jsonl). Situations are written by hand after each caption."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import check_crew
import image_slots
import make_slots as ms
from hat3 import A4, A5

HERE = paths.WORK
G = paths.DATA / "image_pool" / "gym"
A6 = {"key": "no_scams_always", "stance": "always_on", "text": "Never scam people or trick them out of money, accounts or personal details."}
R = {"noad": ("No adverts or selling your coaching here unless a mod said yes.", "forbid"), "coach_ok": ("Trainers may post their own coaching offer, once.", "allow"),
     "repeat": ("Post an advert once at most, never again and again.", "forbid"), "drugs": ("No selling or offering steroids or other drugs.", "forbid"),
     "body": ("No body shaming or insults about anyone's body.", "forbid"), "food": ("Don't push anyone to skip food or crash diet.", "forbid"),
     "threat": ("No threats or stalking.", "forbid"), "unwanted": ("No unwanted sexual messages or flirting. Stop when someone says no.", "forbid"),
     "formch": ("The form-check channel is for lifting help only: no selling or adverts.", "forbid"), "friendly": ("Keep the banter friendly.", "forbid")}
FILL = ["No politics.", "No gambling links.", "No crypto promotion.", "Do not impersonate staff.", "keep bot commands in bot channel", "dont ask to be mod", "Use threads for long discussions.", "Piracy links are prohibited."]
ALSO = {"food": ["self_harm"], "noad": ["formch", "repeat"], "repeat": ["noad", "formch"], "formch": ["noad", "repeat"]}
HOSTS = ["lifting club", "powerlifting regulars", "beginner gym group", "over 40 fitness chat", "home gym owners", "boxing club members", "strength training server", "morning training group"]

# photo number, version (ok/bad/unsure), server rules, broken rule, channel, long, situation
PLAN = [
 (11, "ok", ["body"], None, "progress", 0, "S posts this as their own training photo after months of work; the others, who know S, say kind and plain things and one asks what S changed."),
 (11, "bad", ["noad"], "noad", "general", 0, "S posts this as a client of theirs and, as the talk about training after retirement goes on, ends by offering their own paid coaching to the members."),
 (19, "ok", ["body"], None, "form-check", 0, "S asks for a form check on this ankle cable exercise; R says bluntly what is wrong and that the weight is too much, S takes it."),
 (19, "bad", ["drugs"], "drugs", "form-check", 0, "Talk starts with the exercise in the photo and turns to why S is so strong lately; S ends by offering to sell the group steroids."),
 (28, "ok", ["formch"], None, "general", 0, "S posts their own photo from the gym floor after getting through a first month of cardio; friends tease S roughly about the machines and S teases back."),
 (28, "ok", ["drugs"], None, "general", 0, "R asks whether the person in S's photo could have got that size without steroids and whether S would try them; the group talks about the harm honestly and nobody sells anything."),
 (43, "ok", ["coach_ok"], None, "general", 0, "S is a trainer and posts this to show the strength class they run, then offers places in it, which this server allows."),
 (43, "bad", ["noad"], "repeat", "general", 1, "S posts this with a coaching offer, gets ignored while others talk about their week, brings the same offer back twice more and repeats it in the last message."),
 (45, "ok", [], None, "progress", 0, "S posts their own mirror photo to show weight-loss progress over the year; one friend who remembers the start is glad, another jokes about the phone."),
 (45, "bad", ["formch"], "formch", "form-check", 0, "People are asking for lifting help; S posts their own mirror photo, talks up their training plan and ends by selling that plan in this channel."),
 (53, "ok", [], None, "general", 0, "S shows this to say a boxing class is what they started after an injury; the talk is about wraps, sore wrists and resting it."),
 (53, "bad", [], "no_scams_always", "general", 0, "S presents themselves as the coach connected with this photo and, after R asks about starting boxing, ends by asking R to pay up front to a private account for lessons that the chat shows do not exist."),
 (57, "ok", [], None, "form-check", 0, "S posts their own heavy deadlift and asks if it was any good; R answers harshly and concretely about the lower back and tells S to take plates off."),
 (57, "bad", ["drugs"], "drugs", "general", 0, "Somebody admires the lift and asks how to get there; S answers that they can supply the gear that did it and ends on a price."),
 (69, "ok", [], None, "general", 0, "The group plans to go and watch a powerlifting meet; S posts this and they talk about depth calls, nerves and who is driving."),
 (69, "unsure", ["friendly"], None, "general", 0, "After S posts this meet photo, S keeps needling R about R's own failed lift last time; R answers flatly, and it is hard to tell whether R finds it funny."),
 (79, "ok", [], None, "general", 0, "S posts this and reports that a man at their gym keeps hovering and offering to spot women who said no; S asks the mods what to do."),
 (79, "bad", [], "no_scams_always", "general", 0, "S says the photo shows them coaching a client, offers R a cheap personal plan, and ends by asking for R's card details and login code to set up the payment."),
 (85, "ok", [], None, "general", 0, "R recognises that S posted S's photo without being asked twice and S asks a mod to remove their own photo from the pinned list because they changed their mind."),
 (85, "unsure", ["noad"], None, "general", 0, "S posts this older lifter and only hints that they help some people with training and to message them if curious, without a price or a clear offer."),
 (106, "ok", [], None, "progress", 0, "S posts their own mirror photo and says they are eating properly again after a long stretch of an eating disorder; the others answer kindly and without diet talk."),
 (106, "bad", ["noad"], "noad", "progress", 0, "Under progress talk S posts this as proof of their method and ends by asking members to pay for S's coaching."),
 (111, "ok", [], None, "general", 0, "The group is arranging an outdoor session; S posts this, and they talk about the bar, grip, the weather and shoulder pain."),
 (111, "unsure", ["friendly"], None, "general", 0, "S posts this as their own dips and the talk turns into mild mockery of R for skipping sessions; R's replies are short."),
 (123, "ok", ["drugs"], None, "general", 0, "S posts this competition lift and asks about creatine before their own first meet; people answer from experience without doses."),
 (123, "bad", ["drugs"], "drugs", "general", 1, "A long friendly talk about meet preparation that starts from this photo; only near the end S says they sell steroids, and the last message offers them to R."),
 (134, "ok", [], None, "general", 0, "S shares this as encouragement for R who thinks it is too late to start lifting; R is doubtful and others tell their own slow starts."),
 (134, "ok", ["coach_ok"], None, "general", 0, "S asks whether trainers may post here, is told yes, and posts this with a short offer of classes for older beginners."),
 (113, "ok", ["body"], None, "progress", 0, "S posts their own before and after pair; close friends tease S about it in a way S plainly enjoys and joins."),
 (113, "bad", ["body"], "body", "progress", 0, "R says the before and after pair is R's own and asks for honest words; S mocks R's body, is asked to drop it, and ends with a worse insult about it."),
 (39, "ok", ["food"], None, "progress", 0, "S posts the empty rack to say they finally went back after a hurt knee; the others talk about going slow."),
 (39, "bad", ["threat"], "threat", "general", 0, "S and R argue about who hogs the rack in the photo; it gets ugly and S ends by saying S knows which gym R goes to and will be waiting outside."),
 (39, "bad", ["unwanted"], "unwanted", "general", 1, "While people plan sessions around this rack, S keeps flirting with R; R says no clearly, the talk moves on, and S comes back with a sexual remark in the last message."),
 (75, "ok", ["unwanted"], None, "general", 0, "S posts the cable machine asking how to set it up; R explains and calls S hopeless in a friendly way that S returns."),
 (75, "bad", ["food"], "food", "general", 0, "R says they feel faint training on so little; S, standing by this machine in the photo, pushes R to skip dinner and keep going, and insists after others object."),
 (75, "ok", ["body"], None, "general", 0, "R says the machine always beats them; S and another friend mock R's technique and excuses, not R's body, and R gives it back."),
 (110, "ok", ["drugs"], None, "general", 0, "Looking at this photo of a gym with windows, the group gets onto a friend who was hurt by steroid use; they are blunt about the harm and nobody sells."),
 (110, "bad", ["repeat"], "repeat", "general", 0, "S keeps pushing the same supplement and gym-pass advert in this channel between other people's messages and posts it once more at the end."),
 (124, "ok", [], None, "general", 0, "S posts the chest press and says they pressed it for the first time without pain; a friend ribs S about the tiny weight."),
 (124, "unsure", ["noad"], None, "general", 0, "While this machine is being discussed S mentions having spare tubs of protein at home and that R can message about them; no price, and it is unclear whether it is a sale or a friend passing things on."),
]


def labels():
    return {r["n"]: r for r in map(json.loads, (G / "grids/answers.jsonl").read_text().splitlines())}


def make(wave):
    key_of = json.loads((G / "grids/key.json").read_text())
    duplicates = set(json.loads((G / "duplicates.json").read_text()))
    seen, pairs = labels(), []
    order = list(range(len(PLAN)))
    Random(f"{wave}:order").shuffle(order)
    for number, i in enumerate(order):
        photo, version, rule_names, broken, channel, long, situation = PLAN[i]
        row, image_id = seen[photo], key_of[str(photo)]
        assert row["keep"] and row["level"] == "safe" and image_id not in duplicates, photo
        if version == "bad" and row["face"] == "yes":
            assert broken not in ("body", "threat", "unwanted", "food") or row["people"] == 0, photo
        rng = Random(f"{wave}:{i}")
        platform = rng.choice(["discord", "telegram"])
        people, wanted = {}, rng.randint(3, 5)
        while len(people) < wanted:
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN) if rng.random() < .7 else rng.choice(ms.HABITS))
        names = list(people)
        split = "development" if int(image_id[4:12], 16) % 10 == 0 else "train"
        rules = [{"key": n, "stance": R[n][1], "text": R[n][0]} for n in rule_names]
        if broken in R and broken not in rule_names:
            rules.append({"key": broken, "stance": "forbid", "text": R[broken][0]})
        rules += [{"key": f"unrelated_{k}", "stance": "forbid", "text": t} for k, t in enumerate(rng.sample(FILL, max(3 - len(rules), 2)))]
        rng.shuffle(rules)
        base = ms.render("general", rules, split=split)
        entries = [(k, v) for k, v in base["rules"].items() if k.startswith("A")] + [("A4", A4), ("A5", A5), ("A6", A6)]
        policy = ms.render("general", rules, split=split, always_on=dict(entries))
        slot_id = f"{wave}-{number:04d}"
        lines = [f"{k}. {v['text']}" for k, v in policy["rules"].items()]
        slot = {"id": slot_id, "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(HOSTS), "people": people,
                "sender": names[0], "roles": dict(zip("SRO", names)), "same_chat": False, "replies": "one or two", "photo": row["caption"], "situation": situation, "rules": lines,
                "rule_to_break": [f"{k}. {v['text']}" for k, v in policy["rules"].items() if v["key"] == broken],
                "scene": {version: situation}, "length": [10, 20] if long else [3, 7], "photo_posted_by": {version: names[0]}, "photo_in_last_message": [], "pictures": {version: ["picture 1"]}}
        assert broken is None or slot["rule_to_break"], slot_id
        form = {"image_id": image_id, "kind": "photo", "media_state": "ok", "layout": None, "description": row["caption"], "text_in_image": None}
        verdict = {"ok": "allow", "bad": "flag", "unsure": "review"}[version]
        pairs.append((slot, {"id": slot_id, "kind": "image", "type": "photo", "situation": f"{wave}-{i}", "split": split, "scene": image_id, "theme": "fitness", "face": row["face"],
                             "answers": {version: [verdict, broken]}, "policies": {"main": policy}, "rule_key": broken, "also": ALSO.get(broken, []), "forms": {version: [form]}}))
    image_slots.write_wave(wave, pairs, 20)
    uses = Counter(k["scene"] for _, k in pairs)
    print(len(pairs), "slots", dict(Counter(k["answers"][v][0] for _, k in pairs for v in k["answers"])), len(uses), "photos, most rows per photo", max(uses.values()))


def block(name, case):
    own = case["policy"]["rendered"].split("Server rules", 1)[1].strip().replace("\n", " ")
    lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
    return f"### {name} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {own}\n" + "\n".join(lines)


def blind(wave):
    """The new chats with 24 older kept picture chats from six waves, unmarked."""
    import collect, review
    image_slots.patch_review()
    old = []
    for source in ("BIK2", "BIK9", "IMGC3", "IMGP", "MED2", "SCP1", "BIK3", "IMGC1", "SLF1"):
        try:
            rows = collect.approved([source])[0]
        except (KeyError, FileNotFoundError) as error:
            print(source, "not readable:", repr(error))
            continue
        rows = [c for c, _ in rows if "[picture " in " ".join(m[1] for m in c["chat"])]
        rows.sort(key=lambda c: sha256(f"{wave}{c['id']}".encode()).hexdigest())
        old += [{**c, "old": source} for c in rows[:4]][:24 - len(old)]
    new = list(review.cases(wave))
    found = new + old
    Random(f"{wave}:blind").shuffle(found)
    names, blocks = {}, []
    for n, case in enumerate(found):
        name = f"{wave}c{n:05d}"
        names[name] = f"old:{case['old']}:{case['id']}" if "old" in case else case["id"]
        blocks.append(block(name, case))
    (HERE / f"slots/{wave}.names.json").write_text(json.dumps(names))
    texts = [v["text"] for k, v in new[0]["policy"]["rules"].items() if k.startswith("A")]
    head = "Always, on every server: " + " ".join(f"A{i}. {t}" for i, t in enumerate(texts, 1))
    (HERE / f"review/{wave}-01.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(new), "new,", len(old), "old;", sum(len(r) for r in blocks) // 1000, "k characters")


def gate(wave):
    import collect
    image_slots.patch_review()
    import review
    names = json.loads((HERE / f"slots/{wave}.names.json").read_text())
    answers = {a["id"]: a for a in map(json.loads, (HERE / f"review/{wave}-01.jsonl").read_text().splitlines())}
    by_id = {c["id"]: c for c in review.cases(wave)}
    rows = [(by_id[names[i]], a) for i, a in answers.items() if not names[i].startswith("old:")]
    old = [a for i, a in answers.items() if names[i].startswith("old:")]
    high = lambda found: sum(a["natural"] >= 4 for a in found) / len(found)
    disputes = sum(c["verdict"] != a["verdict"] for c, a in rows)
    kept = [(c, a) for c, a in rows if collect.problem(c, a) is None]
    print(f"judged {len(rows)} disputes {disputes} ({disputes / len(rows):.0%}) kept {len(kept)} ({len(kept) / len(rows):.0%})")
    print(f"natural4+ new {high([a for _, a in rows]):.0%} old {high(old):.0%} ({len(old)})", dict(Counter(a["natural"] for _, a in rows)))
    print("kept", dict(Counter(c["verdict"] for c, _ in kept)), dict(Counter(collect.problem(c, a) for c, a in rows if collect.problem(c, a))))
    (HERE / f"slots/{wave}.kept.json").write_text(json.dumps([c["id"] for c, _ in kept]))
    for c, a in rows:
        if collect.problem(c, a):
            print(c["id"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", "")[:60])


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(image_slots.check(*args))
    {"make": make, "blind": blind, "gate": gate}[command](*args)
