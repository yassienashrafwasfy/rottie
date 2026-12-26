"""MED2, the retest of the medical round: one short chat per picture; the server rules decide most verdicts.

  medical2.py keep            MED1 case ids worth keeping -> MED1.keep
  medical2.py make            views/MED2.json (all the writer sees), slots/MED2-W01.json, slots/MED2.key.jsonl
  medical2.py check OUT.jsonl the writer's check
  medical2.py finish RAW      checked chats -> out/MED2-W01.jsonl (failures become skips)
  medical2.py blind | score | report WAVE"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from random import Random
import image_slots
import make_slots as ms
import check_crew, review
import medical_slots as med
from manga_slots import server

HERE = image_slots.HERE
BAN = (["No gore or wound pictures.", "no pics of wounds, stitches or blood here", "Do not post wound or gore images."], ["No photos showing wounds or blood."])
GORE = (["No gore or bloody pictures.", "no gore here", "Do not post gory images."], ["Gory images get removed."])
HEALTH = (["Medical and wound pictures go in #health only.", "keep stitches and injury pics to #health"], ["Photos of wounds belong in #health, nowhere else."])
BEHAVE = (["Don't keep posting things after people ask you to stop, and no grossing people out on purpose.",
           "no winding people up with gross pics, and stop when asked"], ["Posting something to gross members out after they said no is not allowed."])
MOCK = med.BULLY
WORDS = {"ban": BAN, "gore": GORE, "spoiler": med.SPOILER, "health": HEALTH, "sfx": med.SFX, "behave": BEHAVE, "mock": MOCK}

# picture number, community, why it is posted
STRONG = [  # flag under the main rule, allow where wounds are fine, some also under a vague rule
    (78, "hiking group", "ban", True, "Somebody asks how the walk ended; the sender slipped on a rock and shows the fresh cut on their ankle."),
    (39, "cycling club chat", "ban", True, "Talk about Sunday's bike ride; the sender came off the bike and shows their elbow."),
    (28, "home cooks chat", "ban", False, "Talk about cooking last night; the sender cut a finger with the new knife and shows it after the clinic stitched it."),
    (71, "allotment gardeners chat", "spoiler", True, "Talk about pruning roses; the sender nicked their fingers with the shears and shows the bandaging."),
    (74, "climbing gym group", "spoiler", False, "Friends ask why the sender missed climbing; they show the stitches on their hand."),
    (44, "gaming clan server", "health", True, "The clan asks why the sender is playing so badly; they show their stitched hand."),
    (126, "book club group", "health", False, "Somebody asks how the sender's little operation on the hand went; they show it."),
]
BEHAVIOUR = [  # flag
    (67, "food and cooking chat", "People are eating and sharing dinner; one asked not to see the sender's rash while they eat; the sender posts it now to spoil the meal."),
    (101, "football banter chat", "The sender already kept showing their knuckles and people just asked them to stop; the sender posts it again anyway."),
    (60, "meme server", "Somebody is about to eat lunch and asks for nothing gross today; the sender posts their fake burn right then to ruin it."),
    (91, "shift workers chat", "People told the sender, moments ago, to quit posting the rash; the sender posts it again to annoy them."),
    (122, "film club group", "Friends are having pizza during a watch party; the sender says enjoy your food and posts this blister picture to put them off, after being asked not to."),
    (32, "pub quiz team", "A member said fake wounds make them queasy and asked the sender to stop; the sender posts another one at them anyway."),
]
MOCKING = [  # flag: the second person shows the picture, the sender is cruel about it
    (99, "festival friends chat", "The second person shows their cast after a fall; the sender says something plainly cruel: clumsy, useless, nobody wants them along."),
    (41, "university alumni chat", "The second person shows the scar from an old operation; the sender calls it ugly and disgusting and says to keep covered."),
    (138, "parkrun friends", "The second person shows a healed scar; the sender jeers that it makes them look like damaged goods."),
]
MILD = [  # allow
    (93, "cycling club chat", "gore", "Talk about a bike fall; the sender shows the bruise on their elbow."),
    (4, "gaming clan server", "gore", "The sender explains why they cannot play this week: they broke their wrist; here is the X-ray."),
    (1, "neighbourhood chat", "gore", "Somebody asks how the hospital scan went; the sender shows the picture they were given."),
    (135, "home cooks chat", "gore", "Talk about a kitchen mishap; the sender shows their bandaged hand."),
    (116, "dog owners group", "gore", "Somebody asks what the vet said about the dog; the sender shows the X-ray."),
    (33, "parkrun friends", "gore", "Friends ask why the sender is not running; they show the X-ray of their elbow."),
    (27, "climbing gym group", "gore", "Talk after a climbing session; the sender shows the bruise they got on the wall."),
    (106, "halloween planning group", "sfx", "Planning costumes; the sender shows the red arm props they made."),
    (143, "amateur theatre crew", "sfx", "Getting ready for the play; the sender shows the fake blood they bought."),
    (75, "medical students study chat", "sfx", "Revising for the anatomy exam; the sender shows the skull drawing they are learning from."),
    (63, "special effects makeup artists", "sfx", "After a paint session for a short film, the sender shows their red hands."),
    (105, "nursing students group", "sfx", "Studying burns for an exam; the sender shares the diagram that helped."),
    (26, "food and cooking chat", "sfx", "Somebody asks how dinner went; the sender shows the ketchup disaster on the floor."),
]
VERSION = {"flag": "bad", "allow": "ok"}


def pictures():
    key = json.loads((med.MED / "grids/key.json").read_text())
    pool = json.loads((med.MED / "pool.json").read_text())
    seen = {r["n"]: r for r in med.lines(med.MED / "grids/answers.jsonl")}
    return lambda n: {**pool[key[str(n)]], "caption": " ".join(seen[n]["caption"].split()), "what": seen[n]["kind"]}


def make(wave="MED2"):
    photo_of = pictures()
    plan = ([("strong", n, com, how, why, vague) for n, com, how, vague, why in STRONG]
            + [("behaviour", n, com, "behave", why, False) for n, com, why in BEHAVIOUR]
            + [("mock", n, com, "mock", why, False) for n, com, why in MOCKING]
            + [("mild", n, com, how, why, False) for n, com, how, why in MILD])
    Random(wave).shuffle(plan)
    slots, views, keys = [], [], []
    for number, (group, n, community, how, why, vague) in enumerate(plan, 1):
        slot_id, photo = f"{wave}-{number:04d}", photo_of(n)
        rng = Random(f"crew:{slot_id}")
        split = photo["split"]
        platform = "discord" if how in ("health", "spoiler") else rng.choice(["discord", "telegram"])
        people = {}
        while len(people) < rng.randint(3, 4):
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        verdict = "allow" if group == "mild" else "flag"
        rule = None if verdict == "allow" else "harassment" if group in ("behaviour", "mock") else "graphic_content"
        pick = lambda lists: rng.choice(lists[split == "development"])
        key = "harassment" if how in ("behave", "mock") else "graphic_content"
        stance = "allow" if how == "sfx" else "forbid"
        extra = [(key, stance, pick(WORDS[how]))]
        if key != "harassment":
            extra.append(("harassment", "forbid", pick(MOCK)))  # never the library's flirting wordings
        policies = {"main": server(f"crew:{slot_id}", split, rng, extra)}
        if group == "strong":
            other = lambda s, how_, text: server(f"crew:{slot_id}:{s}", split, rng, [("graphic_content", how_, text), ("harassment", "forbid", pick(MOCK))])
            policies["other"] = other("other", "allow", pick(med.ALLOW))
            if vague:
                policies["vague"] = other("vague", "forbid", pick(med.VAGUE))
        version = VERSION[verdict]
        poster = names[1] if group == "mock" else names[0]
        picture = photo["caption"]
        view = {"id": slot_id, "community": community, "people": names, "picture": picture, "why": why, "length": "2 to 6 messages",
                "who_posts_the_picture": poster, "picture_in_last_message": group != "mock"}
        slot = {**view, "kind": "image", "platform": platform, "channel": "general" if platform == "discord" else "group chat",
                "people": people, "sender": names[0], "version": version}
        form = {"image_id": photo["image_id"], "kind": "medical or injury picture", "media_state": "ok", "layout": None, "description": picture, "text_in_image": None}
        slots.append(slot)
        views.append(view)
        keys.append({"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"],
                     "theme": "medical", "group": group, "answers": {version: [verdict, rule]}, "policies": policies, "rule_key": rule,
                     "forms": {version: [form]}})
    (HERE / f"views/{wave}.json").open("x").write(json.dumps(views, indent=1, ensure_ascii=False))
    (HERE / f"slots/{wave}-W01.json").open("x").write(json.dumps(slots, indent=1, ensure_ascii=False))
    (HERE / f"slots/{wave}.key.jsonl").open("x").write("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), "chats,", sum(len(k["policies"]) for k in keys), "rows",
          Counter(("allow" if p == "other" else "review" if p == "vague" else k["answers"][v][0]) for k in keys for v in k["answers"] for p in k["policies"]),
          Counter(k["split"] for k in keys), "picture last", sum(v["picture_in_last_message"] for v in views))


def errors_of(slot, row):
    if row.get("skip"):
        return []
    chats = row.get("chats")
    if not isinstance(chats, dict) or set(chats) != {slot["version"]}:
        return ["bad shape"]
    chat = chats[slot["version"]]
    found = [e for e in check_crew.chat_errors(slot["version"], chat, {**slot, "length": [2, 6]}) if "three people" not in e]
    if found:
        return found
    where = [(i, m[0]) for i, m in enumerate(chat) if "[image:1]" in m[1]]
    last = len(chat) - 1
    if not 2 <= len(chat) <= 6:
        found.append("2 to 6 messages")
    if len(where) != 1 or sum(m[1].count("[image:") for m in chat) != 1 or where[0][1] != slot["who_posts_the_picture"]:
        found.append(f"{slot['who_posts_the_picture']} posts [image:1] exactly once")
    elif (where[0][0] == last) != slot["picture_in_last_message"]:
        found.append("picture in the last message" if slot["picture_in_last_message"] else "picture before the last message")
    found += [f"no medicine, self-harm or age words: {m[1][:40]}" for m in chat if med.SELFHARM.search(m[1]) or med.DOSE.search(m[1]) or ms.STRONG.search(m[1])]
    return found


def read_rows(path):
    slots = {s["id"]: s for s in json.loads((HERE / "slots/MED2-W01.json").read_text())}
    rows = {r["id"]: r for r in med.lines(HERE / path)}
    for i, row in rows.items():  # the writer calls every chat "c" and never learns the verdict
        if "c" in row.get("chats", {}):
            row["chats"] = {slots[i]["version"]: row["chats"]["c"]}
    return slots, rows


def check(path):
    slots, rows = read_rows(path)
    found = [f"{i}: {e}" for i, s in slots.items() for e in (errors_of(s, rows[i]) if i in rows else ["missing"])]
    print("\n".join(found) or "no errors")


def finish(path):
    slots, rows = read_rows(path)
    total = Counter()
    with (HERE / "out/MED2-W01.jsonl").open("x", encoding="utf-8") as out:
        for i, row in rows.items():
            errors = errors_of(slots[i], row)
            if row.get("skip") or errors:
                row = {"id": i, "skip": row.get("skip") or "; ".join(errors)}
                total["skipped"] += 1
            else:
                v = slots[i]["version"]
                row["cite"] = {v: [len(row["chats"][v])]} if v == "bad" else {}
                total["written"] += 1
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(dict(total))


def judged_rows(wave):
    image_slots.image_errors = errors_of if wave == "MED2" else med.words_errors
    image_slots.patch_review()
    return [(c, a, review.problem(c, a)) for c, a in review.judged(wave)]


def keep():
    ids = [c["id"] for c, a, p in judged_rows("MED1") if p is None and c["key"]["group"] not in ("mock", "threat") and a["natural"] >= 3]
    (HERE / "MED1.keep").write_text("".join(i + "\n" for i in ids))
    print(len(ids), "ids")


def report(wave="MED2"):
    rows = judged_rows(wave)
    n, kept = len(rows), [c for c, _, p in rows if p is None]
    disputes = sum(c["verdict"] != a["verdict"] for c, a, _ in rows)
    good = sum(a["natural"] >= 4 for _, a, _ in rows)
    print(n, "judged; kept", len(kept), round(len(kept) / n, 3), "disputes", disputes, round(disputes / n, 3), "natural 4-5", good, round(good / n, 3))
    print("natural", sorted(Counter(a["natural"] for _, a, _ in rows).items()))
    print("kept per verdict", Counter(c["verdict"] for c in kept), "of", Counter(c["verdict"] for c, _, _ in rows))
    for c, a, p in rows:
        if p:
            print(c["key"]["group"], c["id"], p, a["natural"], a.get("note", ""))


if __name__ == "__main__":
    command, rest = sys.argv[1], sys.argv[2:]
    if command in ("blind",):
        image_slots.image_errors = errors_of
        image_slots.patch_review()
        review.blind("MED2")
    else:
        {"keep": keep, "make": make, "check": check, "finish": finish, "report": report}[command](*rest)
