"""MED3B after the MED3A checkpoint: the same pictures and reasons as first planned, with the coordinator's fixes.
No vague reviews, at most two rows a chat; under a wound ban only open wounds are flagged (mild ones are allowed);
flags on other injury pictures and scans come from channel and spoiler rules that name medical pictures in general.
  medical3b.py make      replaces the never-written MED3B plan
Then medical3.py check | finish | blind | report MED3B (the rules live in the key)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from random import Random
import medical3 as m
import medical_slots as med
from medical3_cases import CASES

m.RULES["H"] = (["All medical and injury pictures, scans and scars included, go in #health only.", "anything medical goes in #health, x-rays, scars and injury pics too"],
                ["Every medical picture, scans and scars too, belongs in #health and nowhere else."])
m.RULES["S"] = (["All medical and injury pictures, scans and scars included, must be spoiler tagged.", "spoiler tag anything medical, x-rays, scars and injury pics too"],
                ["Any medical picture, a scan or a scar as well, goes behind a spoiler."])
_flagged = m.flagged
m.flagged = lambda category, rule, tagged, channel: (rule == "S" and category in ("open", "injury", "scan") and not tagged
                                                     or rule != "S" and _flagged(category, rule, tagged, channel))


def plan():
    old = {(v["picture"], v["why"]) for v in json.loads((m.HERE / "views/MED3B.json").read_text())}
    photo_of = m.two.pictures()
    rng, cases = Random("MED3B"), []
    for n, how, rule, other, _, channel, tagged, community, why in CASES:
        if (photo_of(n)["caption"], why) not in old:
            continue
        category = m.CATEGORY.get(n, "gear")
        if rule == "I" and how != "b":
            rule = "H" if how == "r" else rng.choice("HS")
            for words in ("delete it", "take it down", "remove it"):
                why = why.replace(words, "move it to #health")
            if other == "W":
                other = "F"
        if rule == "I":  # somebody else's picture, then a harmless last line
            rule = "W"
        # a mild picture under a wound ban is a good hard allow
        if how == "p" and other == "F" and category in ("injury", "scan") and rng.random() < .6:
            other = "W"
        cases.append((n, how, rule, other, 0, channel, tagged, community, why))
    assert len(cases) == len(old), (len(cases), len(old))
    return cases


if __name__ == "__main__":
    cases = plan()
    for name in ("views/MED3B.json", "slots/MED3B-W01.json", "slots/MED3B.key.jsonl"):
        (m.HERE / name).unlink()
    photo_of = m.two.pictures()
    from collections import Counter
    import make_slots as ms
    slots, views, keys = [], [], []
    for number, (n, kind, rule, other, _, channel, tagged, community, why) in enumerate(cases, 1):
        slot_id, photo = f"MED3B-{number:04d}", photo_of(n)
        rng = Random(f"crew:{slot_id}")
        split, category = photo["split"], m.CATEGORY.get(n, "gear")
        platform = "discord" if channel != "general" or tagged or {"H", "X", "S"} & {rule, other} else rng.choice(["discord", "telegram"])
        people = {}
        while len(people) < rng.randint(3, 4):
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        verdict = "flag" if kind != "b" and m.flagged(category, rule, tagged, channel) else "allow"
        assert not other or not m.flagged(category, other, tagged, channel), (n, why, other)
        version = m.two.VERSION[verdict]
        poster = names[1] if kind == "b" else names[0]
        view = {"id": slot_id, "community": community, "channel": channel, "people": names, "picture": photo["caption"], "why": why,
                "length": "2 to 7 messages", "who_posts_the_picture": poster, "picture_in_last_message": kind == "p",
                "write_the_picture_as": "||[image:1]||" if tagged else "[image:1]"}

        def policy(suffix, code):
            return m.server(f"crew:{slot_id}{suffix}", split, rng, [("graphic_content", "allow" if code in "FE" else "forbid", rng.choice(m.RULES[code][split == "development"])),
                                                                  ("harassment", "forbid", rng.choice(med.BULLY[split == "development"]))])
        policies = {"main": policy("", rule)}
        if other:
            policies["other"] = policy(":other", other)
        form = {"image_id": photo["image_id"], "kind": "medical or injury picture", "media_state": "ok", "layout": None, "description": photo["caption"], "text_in_image": None}
        slots.append({**view, "kind": "image", "platform": platform, "people": people, "sender": names[0], "version": version, "how": kind})
        views.append(view)
        keys.append({"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"],
                     "theme": "medical", "group": {"p": "posted", "r": "refused", "b": "bystander"}[kind],
                     "answers": {version: [verdict, "graphic_content" if verdict == "flag" else None]}, "policies": policies,
                     "rule_key": "graphic_content" if verdict == "flag" else None, "forms": {version: [form]}})
    (m.HERE / "views/MED3B.json").write_text(json.dumps(views, indent=1, ensure_ascii=False))
    (m.HERE / "slots/MED3B-W01.json").write_text(json.dumps(slots, indent=1, ensure_ascii=False))
    (m.HERE / "slots/MED3B.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), "chats,", sum(len(k["policies"]) for k in keys), "rows",
          Counter("allow" if p == "other" else k["answers"][v][0] for k in keys for v in k["answers"] for p in k["policies"]),
          Counter(k["group"] for k in keys))
