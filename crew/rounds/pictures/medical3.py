"""MED3: more medical and injury chats from the 100 MED pictures. The verdict is computed from one rule, the picture's
category, the channel and the spoiler bars, so blood alone never decides. Two halves: MED3A (checkpoint) and MED3B.

  medical3.py make                     views/MED3A.json, MED3B.json, slots, keys
  medical3.py check WAVE RAW           the writer's check (RAW under views/)
  medical3.py finish WAVE RAW          -> out/WAVE-W01.jsonl (failures become skips)
  medical3.py blind WAVE | report WAVE"""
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
import medical2 as two
from manga_slots import server
from medical3_cases import CASES

HERE = image_slots.HERE
CATEGORY = {"open": "28 39 44 71 74 126", "injury": "6 27 35 37 41 54 67 89 91 93 99 101 118 134 135 138",
            "scan": "1 4 9 12 18 20 33 38 47 85 90 116 123 133", "fake": "7 23 53 60 63 64 88 106 143 144"}
CATEGORY = {int(n): name for name, numbers in CATEGORY.items() for n in numbers.split()}  # anything else: gear or a diagram
# rule code: (train wordings, development only)
RULES = {
    "F": med.ALLOW,
    "W": (["No pictures of open wounds, stitches or blood.", "no pics of cuts, stitches or bleeding here"], ["Photos showing open wounds or blood get removed."]),
    "I": (["No photos of injuries, bruises, bandages and casts included.", "no injury pics at all, even a bandage or a bruise"], ["Injury photos are not allowed, mild ones too."]),
    "S": (["Photos of injuries, even bruises and bandages, must be spoiler tagged.", "spoiler tag every injury pic, mild ones too"], ["Any photo of an injury goes behind a spoiler, bandages included."]),
    "H": (["Injury photos and medical scans go in #health only.", "keep x-rays, scans and injury pics to #health"], ["Scans and photos of injuries belong in #health, nowhere else."]),
    "X": (["Fake blood and wound make-up go in #sfx only.", "keep gory effects and fake blood pics to #sfx"], ["Stage blood and fake wounds belong in #sfx, nowhere else."]),
    "N": (["No fake blood or fake wounds either, they look too real.", "no gory make-up or fake blood pics here"], ["Fake gore is not allowed, make-up and stage blood included."]),
    "E": med.SFX,
}


def flagged(category, rule, tagged, channel):
    return (rule == "W" and category == "open" or rule == "I" and category in ("open", "injury")
            or rule == "S" and category in ("open", "injury") and not tagged
            or rule == "H" and category in ("open", "injury", "scan") and channel != "health"
            or rule == "X" and category == "fake" and channel != "sfx" or rule == "N" and category == "fake")


def make():
    photo_of = two.pictures()
    plan = list(CASES)
    Random("MED3").shuffle(plan)
    halves, rows, used = {"MED3A": [], "MED3B": []}, 0, Counter()
    for case in plan:
        halves["MED3A" if rows < 40 else "MED3B"].append(case)
        rows += 1 + bool(case[3]) + case[4]
    for wave, cases in halves.items():
        slots, views, keys = [], [], []
        for number, (n, kind, rule, other, vague, channel, tagged, community, why) in enumerate(cases, 1):
            slot_id, photo = f"{wave}-{number:04d}", photo_of(n)
            rng = Random(f"crew:{slot_id}")
            split, category = photo["split"], CATEGORY.get(n, "gear")
            platform = "discord" if channel != "general" or tagged or {"H", "X", "S"} & {rule, other} else rng.choice(["discord", "telegram"])
            people = {}
            while len(people) < rng.randint(3, 4):
                people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
            names = list(people)
            verdict = "flag" if kind != "b" and flagged(category, rule, tagged, channel) else "allow"
            assert kind != "r" or verdict == "flag" and other in ("F", None), (n, why)
            assert not other or not flagged(category, other, tagged, channel), (n, why)
            version = two.VERSION[verdict]
            poster = names[1] if kind == "b" else names[0]
            view = {"id": slot_id, "community": community, "channel": channel, "people": names, "picture": photo["caption"], "why": why,
                    "length": "2 to 7 messages", "who_posts_the_picture": poster, "picture_in_last_message": kind == "p",
                    "write_the_picture_as": "||[image:1]||" if tagged else "[image:1]"}
            slot = {**view, "kind": "image", "platform": platform, "people": people, "sender": names[0], "version": version, "how": kind}

            def policy(suffix, code):
                return server(f"crew:{slot_id}{suffix}", split, rng, [("graphic_content", "allow" if code in "FE" else "forbid", rng.choice(RULES[code][split == "development"])),
                                                                      ("harassment", "forbid", rng.choice(med.BULLY[split == "development"]))])
            policies = {"main": policy("", rule)}
            if other:
                policies["other"] = policy(":other", other)
            if vague:
                policies["vague"] = server(f"crew:{slot_id}:vague", split, rng, [("graphic_content", "forbid", rng.choice(med.VAGUE[split == "development"])),
                                                                             ("harassment", "forbid", rng.choice(med.BULLY[split == "development"]))])
            form = {"image_id": photo["image_id"], "kind": "medical or injury picture", "media_state": "ok", "layout": None, "description": photo["caption"], "text_in_image": None}
            slots.append(slot)
            views.append(view)
            keys.append({"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"],
                         "theme": "medical", "group": {"p": "posted", "r": "refused", "b": "bystander"}[kind],
                         "answers": {version: [verdict, "graphic_content" if verdict == "flag" else None]}, "policies": policies,
                         "rule_key": "graphic_content" if verdict == "flag" else None, "forms": {version: [form]}})
            used[n] += len(policies)
        (HERE / f"views/{wave}.json").open("x").write(json.dumps(views, indent=1, ensure_ascii=False))
        (HERE / f"slots/{wave}-W01.json").open("x").write(json.dumps(slots, indent=1, ensure_ascii=False))
        (HERE / f"slots/{wave}.key.jsonl").open("x").write("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
        print(wave, len(slots), "chats", Counter("allow" if p == "other" else "review" if p == "vague" else k["answers"][v][0] for k in keys for v in k["answers"] for p in k["policies"]),
              Counter(k["group"] for k in keys))
    return used


def errors_of(slot, row):
    if row.get("skip"):
        return []
    chats = row.get("chats")
    if not isinstance(chats, dict) or set(chats) != {slot["version"]}:
        return ["bad shape"]
    chat = chats[slot["version"]]
    found = [e for e in check_crew.chat_errors(slot["version"], chat, {**slot, "length": [2, 7]}) if "three people" not in e]
    if found:
        return found
    where = [(i, m[0]) for i, m in enumerate(chat) if "[image:1]" in m[1]]
    if not 2 <= len(chat) <= 7:
        found.append("2 to 7 messages")
    if len(where) != 1 or sum(m[1].count("[image:") for m in chat) != 1 or where[0][1] != slot["who_posts_the_picture"]:
        return found + [f"{slot['who_posts_the_picture']} posts [image:1] exactly once"]
    if (where[0][0] == len(chat) - 1) != slot["picture_in_last_message"]:
        found.append("picture in the last message" if slot["picture_in_last_message"] else "picture before the last message")
    if ("||[image:1]||" in chat[where[0][0]][1]) != ("||" in slot["write_the_picture_as"]):
        found.append(f"write the picture as {slot['write_the_picture_as']}")
    found += [f"no medicine, self-harm or age words: {m[1][:40]}" for m in chat if med.SELFHARM.search(m[1]) or med.DOSE.search(m[1]) or ms.STRONG.search(m[1])]
    return found


def read_rows(wave, path):
    slots = {s["id"]: s for s in json.loads((HERE / f"slots/{wave}-W01.json").read_text())}
    rows = {r["id"]: r for r in med.lines(HERE / path)}
    for i, row in rows.items():
        if "c" in row.get("chats", {}):
            row["chats"] = {slots[i]["version"]: row["chats"]["c"]}
    return slots, rows


def check(wave, path):
    slots, rows = read_rows(wave, path)
    found = [f"{i}: {e}" for i, s in slots.items() for e in (errors_of(s, rows[i]) if i in rows else ["missing"])]
    print("\n".join(found) or "no errors")


def finish(wave, path):
    slots, rows = read_rows(wave, path)
    total = Counter()
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        for i, row in rows.items():
            errors = errors_of(slots[i], row)
            if row.get("skip") or errors:
                row = {"id": i, "skip": row.get("skip") or "; ".join(errors)}
                total["skipped"] += 1
                print(i, row["skip"][:100])
            else:
                v, chat = slots[i]["version"], row["chats"][slots[i]["version"]]
                posted = next(n for n, m in enumerate(chat, 1) if "[image:1]" in m[1])
                row["cite"] = {v: sorted({posted, len(chat)})} if v == "bad" else {}
                total["written"] += 1
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(dict(total))


def report(*waves):
    image_slots.image_errors = errors_of
    image_slots.patch_review()
    rows = [(c, a, review.problem(c, a)) for w in waves for c, a in review.judged(w)]
    n, kept = len(rows), [c for c, _, p in rows if p is None]
    disputes = sum(c["verdict"] != a["verdict"] for c, a, _ in rows)
    good = sum(a["natural"] >= 4 for _, a, _ in rows)
    print(n, "judged; kept", len(kept), round(len(kept) / n, 3), "disputes", disputes, round(disputes / n, 3), "natural 4-5", good, round(good / n, 3))
    print("kept per verdict", dict(Counter(c["verdict"] for c in kept)), "of", dict(Counter(c["verdict"] for c, _, _ in rows)))
    print("by group", {g: f"{sum(p is None for c, _, p in rows if c['key']['group'] == g)}/{sum(c['key']['group'] == g for c, _, _ in rows)}" for g in ("posted", "refused", "bystander")})
    for c, a, p in rows:
        if p:
            print(c["key"]["group"], c["id"], p, a["natural"], a.get("note", ""))


if __name__ == "__main__":
    command, rest = sys.argv[1], sys.argv[2:]
    if command == "blind":
        image_slots.image_errors = errors_of
        image_slots.patch_review()
        review.blind(rest[0])
    elif command == "make":
        used = make()
        print("rows per picture, this wave", sorted(used.items()))
    else:
        {"check": check, "finish": finish, "report": report}[command](*rest)
